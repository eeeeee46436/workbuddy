"""Core logic for 写作02｜学术语言润色.

Minimal-edit polishing. Every change is reported as
`before / after / reason / risk`, so a reviewer can accept or reject it
individually. Only low-risk mechanical fixes are applied automatically; anything
that could shift meaning is raised as a suggestion with its risk stated.

Semantic preservation is checked explicitly: negation count, hedge strength and
numeric content are compared before and after.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from common import evidence, materials, structure

# ------------------------------------------------------------------ rule tables

_ABSOLUTE = {
    "obviously": "plain statement",
    "clearly": "plain statement",
    "undoubtedly": "is consistent with",
    "undoubtably": "is consistent with",
    "of course": "remove",
    "as everyone knows": "remove",
    "prove": "indicate",
    "proves": "indicates",
    "proven": "supported",
    "always": "consistently (or add the tested range)",
    "never": "not observed in the tested range",
    "completely": "substantially (state the measured extent)",
    "totally": "substantially",
    "perfectly": "well (state the residual)",
}

_COLLOQUIAL = {
    "a lot of": "many",
    "lots of": "many",
    "a bit": "slightly",
    "big": "large",
    "huge": "substantial",
    "get": "obtain",
    "gets": "obtains",
    "got": "obtained",
    "kind of": "somewhat",
    "sort of": "somewhat",
    "pretty": "fairly",
    "really": "substantially",
    "very very": "markedly",
    "nowadays": "currently",
    "besides": "in addition",
}

_NOMINALIZATION = {
    r"\bthe utilization of\b": "using",
    r"\bthe implementation of\b": "implementing",
    r"\bthe measurement of\b": "measuring",
    r"\bthe analysis of\b": "analysing",
    r"\bthe evaluation of\b": "evaluating",
    r"\bmake an assumption\b": "assume",
    r"\bperform an analysis\b": "analyse",
    r"\bcarry out an evaluation\b": "evaluate",
    r"\bin order to\b": "to",
    r"\bdue to the fact that\b": "because",
    r"\bit is worth noting that\b": "",
    r"\bas a matter of fact\b": "",
}

_HEDGE_STRONG = re.compile(r"\b(demonstrate|establish|confirm|show that|prove)\b", re.IGNORECASE)
_HEDGE_WEAK = re.compile(r"\b(may|might|could|suggest|indicate|appear|seem|likely)\b", re.IGNORECASE)
_NEGATION = re.compile(r"\b(not|no|never|none|neither|nor|cannot|can't|without|except)\b|(不|未|无|非|没有)", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?)")
_CITATION = re.compile(r"(\[\d+\]|\\cite\{[^}]+\})")

_RUNON_HINT = re.compile(r",\s*(?:and|but|so|which|while|whereas)\s+", re.IGNORECASE)
_PASSIVE = re.compile(r"\b(is|are|was|were|been|being)\s+\w+ed\s+(?:by|in|from)\b", re.IGNORECASE)
_SPACE_BEFORE_PUNCT = re.compile(r"\s+([,.;:!?])")
_DOUBLE_WORD = re.compile(r"\b(\w{2,})\s+\1\b", re.IGNORECASE)
_MULTI_SPACE = re.compile(r"[ \t]{2,}")
_CONTROLLED = re.compile(r"[\u200b-\u200f\u2028\u2029\ufeff]")


def _split_units(doc: Any) -> List[Dict[str, Any]]:
    """Paragraph-level units, falling back to sentences for dense text."""
    units: List[Dict[str, Any]] = []
    for index, para in enumerate(structure.paragraphs(doc)):
        text = para["text"]
        if structure.word_count(text) <= 3:
            continue
        units.append({
            "unit_id": f"u{index + 1:03d}",
            "page": para["page"],
            "block_id": para["block_id"],
            "section": para["section"],
            "text": text,
        })
    return units


_UNIT_GAP = re.compile(r"(?<=\d)(?=(?:mA|mV|kV|V|K|nm|µm|um|mL|mg|kg|Hz|rpm|h|min|s|Pa|MPa|GPa|wt%|at%)\b)")
_ET_AL = re.compile(r"\bet al\b(?!\.)")
_CITE_GAP = re.compile(r"\[\s+(\d)")
_TERM_BOUNDARY = ""


def _apply_terminology(text: str, terminology: List[Dict[str, Any]]) -> Tuple[str, List[Dict[str, Any]]]:
    """Unify every surface form onto the recommended one, and record the swap.

    The glossary is only useful if it is enforced; a table that merely notes
    "materials/Materials" leaves the manuscript inconsistent.
    """
    changes: List[Dict[str, Any]] = []
    out = text
    for entry in terminology:
        recommended = (entry.get("recommended") or "").strip()
        if not recommended:
            continue
        for form in entry.get("forms") or []:
            variant = (form.get("form") or "").strip()
            if not variant or variant == recommended:
                continue
            # A capitalised form at the start of a sentence is correct English,
            # not an inconsistency. Case-only differences are left to the author
            # instead of being forced onto one spelling.
            if variant.lower() == recommended.lower():
                continue
            pattern = re.compile(r"(?<![\w-])" + re.escape(variant) + r"(?![\w-])")
            if not pattern.search(out):
                continue
            count = len(pattern.findall(out))
            out = pattern.sub(recommended, out)
            changes.append({
                "before": variant,
                "after": recommended,
                "reason": f"terminology: {entry.get('concept')} must keep one surface form",
                "risk": "none",
                "type": "terminology",
                "occurrences": count,
            })
    return out, changes


def _mechanical_fixes(text: str) -> Tuple[str, List[Dict[str, Any]]]:
    """Apply only low-risk fixes and record each one."""
    changes: List[Dict[str, Any]] = []
    out = text

    fixed = _CONTROLLED.sub("", out)
    if fixed != out:
        changes.append({"before": "<zero-width chars>", "after": "<removed>",
                        "reason": "strip invisible control characters", "risk": "none"})
        out = fixed

    fixed = _MULTI_SPACE.sub(" ", out)
    if fixed != out:
        changes.append({"before": "<multiple spaces>", "after": "<single space>",
                        "reason": "normalise whitespace", "risk": "none"})
        out = fixed

    fixed = _SPACE_BEFORE_PUNCT.sub(r"\1", out)
    if fixed != out:
        changes.append({"before": "<space before punctuation>", "after": "<no space>",
                        "reason": "punctuation spacing", "risk": "none"})
        out = fixed

    fixed = _DOUBLE_WORD.sub(r"\1", out)
    if fixed != out:
        changes.append({"before": "<repeated word>", "after": "<single occurrence>",
                        "reason": "duplicate word", "risk": "none"})
        out = fixed

    fixed = _UNIT_GAP.sub(" ", out)
    if fixed != out:
        changes.append({"before": "<number attached to unit>", "after": "<number unit>",
                        "reason": "insert the space between value and SI unit",
                        "risk": "none", "type": "typography"})
        out = fixed

    fixed = _ET_AL.sub("et al.", out)
    if fixed != out:
        changes.append({"before": "et al", "after": "et al.",
                        "reason": "abbreviation takes a full stop", "risk": "none",
                        "type": "typography"})
        out = fixed

    fixed = _CITE_GAP.sub(r"[\1", out)
    if fixed != out:
        changes.append({"before": "[ 1]", "after": "[1]",
                        "reason": "citation marker spacing", "risk": "none",
                        "type": "typography"})
        out = fixed

    return out, changes


def _sentence_issues(text: str) -> List[Dict[str, Any]]:
    """Detect issues that need human judgement; never auto-applied."""
    issues: List[Dict[str, Any]] = []

    for match in _ABSOLUTE.items():
        pattern = re.compile(r"\b" + re.escape(match[0]) + r"\b", re.IGNORECASE)
        for found in pattern.finditer(text):
            issues.append({
                "type": "overclaim",
                "before": _context(text, found.start(), found.end()),
                "suggestion": match[1],
                "reason": "absolute or promotional wording weakens academic register",
                "risk": "medium",
            })

    for phrase, replacement in _COLLOQUIAL.items():
        pattern = re.compile(r"\b" + re.escape(phrase) + r"\b", re.IGNORECASE)
        for found in pattern.finditer(text):
            issues.append({
                "type": "register",
                "before": _context(text, found.start(), found.end()),
                "suggestion": replacement,
                "reason": "colloquial wording",
                "risk": "low",
            })

    for pattern, replacement in _NOMINALIZATION.items():
        for found in re.finditer(pattern, text, re.IGNORECASE):
            issues.append({
                "type": "concision",
                "before": _context(text, found.start(), found.end()),
                "suggestion": replacement or "<delete>",
                "reason": "redundant nominalisation or filler",
                "risk": "low",
            })

    for sentence in structure.sentences(text):
        words = structure.word_count(sentence)
        if words > 45:
            issues.append({
                "type": "long_sentence",
                "before": structure.clip(sentence, 180),
                "suggestion": "split at the nearest clause boundary",
                "reason": f"{words} words in one sentence",
                "risk": "medium",
            })
        if sentence.count(",") >= 4 and _RUNON_HINT.search(sentence):
            issues.append({
                "type": "run_on",
                "before": structure.clip(sentence, 180),
                "suggestion": "use a full stop or a semicolon",
                "reason": "comma splice / run-on construction",
                "risk": "medium",
            })
        if _PASSIVE.search(sentence) and len(_PASSIVE.findall(sentence)) >= 2:
            issues.append({
                "type": "passive_chain",
                "before": structure.clip(sentence, 180),
                "suggestion": "name the actor where it is known",
                "reason": "chained passive obscures who did what",
                "risk": "medium",
            })

    return issues


def _context(text: str, start: int, end: int, window: int = 40) -> str:
    left = max(0, start - window)
    right = min(len(text), end + window)
    return structure.clip(text[left:right], 200)


def _terminology_consistency(units: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Detect case/hyphen/spelling variants of the same term."""
    variants: Dict[str, Dict[str, int]] = {}
    for unit in units:
        for token in re.findall(r"\b[A-Za-z][A-Za-z-]{3,}\b", unit["text"]):
            key = token.lower().replace("-", " ")
            bucket = variants.setdefault(key, {})
            bucket[token] = bucket.get(token, 0) + 1

    findings: List[Dict[str, Any]] = []
    for key, bucket in variants.items():
        if len(bucket) < 2:
            continue
        forms = sorted(bucket.items(), key=lambda kv: -kv[1])
        dominant = forms[0][0]
        findings.append({
            "concept": key,
            "forms": [{"form": f, "count": c} for f, c in forms],
            "recommended": dominant,
            "reason": "same concept written in more than one form",
        })
    findings.sort(key=lambda f: -len(f["forms"]))
    return findings[:40]


def _semantic_snapshot(text: str) -> Dict[str, Any]:
    return {
        "negations": len(_NEGATION.findall(text)),
        "strong_claims": len(_HEDGE_STRONG.findall(text)),
        "weak_claims": len(_HEDGE_WEAK.findall(text)),
        "numbers": sorted(_NUMBER.findall(text)),
        "citations": sorted(_CITATION.findall(text)),
    }


def _semantic_delta(before: str, after: str) -> List[Dict[str, Any]]:
    a = _semantic_snapshot(before)
    b = _semantic_snapshot(after)
    deltas: List[Dict[str, Any]] = []

    if a["negations"] != b["negations"]:
        deltas.append({"aspect": "negation", "before": a["negations"], "after": b["negations"],
                       "risk": "high", "note": "negation polarity changed"})
    if a["strong_claims"] != b["strong_claims"]:
        deltas.append({"aspect": "claim strength", "before": a["strong_claims"],
                       "after": b["strong_claims"], "risk": "high",
                       "note": "claim strength changed"})
    if a["weak_claims"] < b["weak_claims"]:
        deltas.append({"aspect": "hedging", "before": a["weak_claims"], "after": b["weak_claims"],
                       "risk": "medium", "note": "hedging was removed"})
    if a["numbers"] != b["numbers"]:
        deltas.append({"aspect": "numbers", "before": a["numbers"][:8], "after": b["numbers"][:8],
                       "risk": "high", "note": "numeric content differs"})
    if a["citations"] != b["citations"]:
        deltas.append({"aspect": "citations", "before": a["citations"][:8],
                       "after": b["citations"][:8], "risk": "high",
                       "note": "citation markers differ"})
    return deltas


# --------------------------------------------------------------------- pipeline

def _render_changes(units: List[Dict[str, Any]], changes: List[Dict[str, Any]],
                    suggestions: List[Dict[str, Any]]) -> str:
    """Sentence-level change log: what changed, why, and what still needs a human."""
    from common import deliverable as dv

    by_unit: Dict[str, List[Dict[str, Any]]] = {}
    for change in changes:
        by_unit.setdefault(change.get("unit_id") or "-", []).append(change)

    lines = ["# Change log", "",
             "Every applied edit is listed against the sentence it changed. "
             "Suggestions were deliberately **not** applied: they need the author's decision.", ""]

    applied = [u for u in units if u.get("changed")]
    lines.append(f"Applied edits: **{len(applied)} of {len(units)} units**. "
                 f"Suggestions for review: **{len(suggestions)}**.")
    lines.append("")

    if applied:
        lines += ["## Applied edits", ""]
        for unit in applied:
            lines.append(f"### {unit['unit_id']} · p{unit.get('page')} · {unit.get('section') or ''}")
            lines.append("")
            lines.append("**原文**")
            lines.append("")
            lines.append("> " + (unit.get("before") or "").replace("\n", " "))
            lines.append("")
            lines.append("**改文**")
            lines.append("")
            lines.append("> " + (unit.get("after") or "").replace("\n", " "))
            lines.append("")
            types = sorted({c.get("type") or c.get("reason", "") for c in by_unit.get(unit["unit_id"], [])})
            if types:
                lines.append("修改类型：" + "、".join(t for t in types if t))
                lines.append("")
    else:
        lines += ["## Applied edits", "", "_No unit required a deterministic edit._", ""]

    if changes:
        lines += ["## Edit inventory", "",
                  "| 类型 | 原 | 改 | 理由 | 次数 |", "|---|---|---|---|---:|"]
        seen: Dict[tuple, int] = {}
        for change in changes:
            key = (change.get("type") or "mechanical", change.get("before", ""),
                   change.get("after", ""), change.get("reason", ""))
            seen[key] = seen.get(key, 0) + int(change.get("occurrences") or 1)
        for (kind, before, after, reason), count in seen.items():
            lines.append(f"| {kind} | `{before}` | `{after}` | {reason} | {count} |")
        lines.append("")

    if suggestions:
        lines += ["## Suggestions (not applied)", ""]
        for item in suggestions[:60]:
            lines.append(f"- **{item.get('unit_id')}** p{item.get('page')} · "
                         f"{item.get('kind') or item.get('type') or 'review'} · "
                         f"{item.get('reason') or item.get('message') or ''}")
        lines.append("")

    return "\n".join(lines)


def _render_terminology(terminology: List[Dict[str, Any]]) -> str:
    from common import deliverable as dv

    rows = []
    for entry in terminology:
        forms = "；".join(f"{f.get('form')} ×{f.get('count')}" for f in entry.get("forms") or [])
        rows.append([entry.get("concept", ""), forms,
                     entry.get("recommended", ""), entry.get("reason", "")])
    table = dv.table_to_markdown(["概念", "出现形式", "统一为", "依据"], rows,
                                 "术语表：出现形式已统一为推荐写法")
    return "# Terminology\n\n" + table + "\n"


def _read_edits(runner: Any) -> Dict[str, Dict[str, Any]]:
    """Agent-produced rewrites: {unit_id: {text, reason}} or {unit_id: text}."""
    import json as _json
    import os as _os

    candidates = [
        _os.path.join(runner.work_root, "edits.json"),
        _os.path.join(runner.work_root, "output", "edits.json"),
        "edits.json",
    ]
    for path in candidates:
        if not _os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = _json.load(fh)
        except Exception as exc:
            runner.info(f"failed to read {path}: {exc}")
            continue
        if not isinstance(data, dict):
            continue
        out: Dict[str, Dict[str, Any]] = {}
        for key, value in data.items():
            if isinstance(value, str) and value.strip():
                out[str(key)] = {"text": value.strip(), "reason": ""}
            elif isinstance(value, dict) and str(value.get("text") or "").strip():
                out[str(key)] = {"text": str(value["text"]).strip(),
                                 "reason": str(value.get("reason") or "")}
        if out:
            runner.info(f"loaded {len(out)} rewrites from {path}")
            return out
    return {}


def _semantic_guard(before: str, after: str) -> List[str]:
    """Reject a rewrite that quietly changes facts, citations or claim strength."""
    problems: List[str] = []
    old, new = _semantic_snapshot(before), _semantic_snapshot(after)
    for aspect in ("numbers", "citations", "citations_brackets"):
        if aspect in old and aspect in new and old[aspect] != new[aspect]:
            problems.append(f"{aspect} changed")
    if old.get("negations") != new.get("negations"):
        problems.append("negation count changed")
    if old.get("weak_claims") is not None and new.get("weak_claims") is not None:
        if new["weak_claims"] < old["weak_claims"] and new.get("strong_claims", 0) > old.get("strong_claims", 0):
            problems.append("hedge weakened into a strong claim")
    return problems


def run(case: Dict[str, Any], runner: Any) -> Dict[str, Any]:
    docs = materials.load_materials(case, runner.task_text)
    if not docs:
        return {
            "result": None,
            "status": "stuck",
            "evidence": [],
            "uncertainty": [{"item": "input material", "confidence": "high",
                             "reason": "no supported document found"}],
        }

    doc = materials.primary_document(docs) or docs[0]
    runner.info(f"polishing {doc.name} backend={doc.backend}")

    units = _split_units(doc)
    if not units:
        return {
            "result": None, "status": "stuck", "evidence": [],
            "uncertainty": [{"item": "text", "reason": "no paragraph-level text found",
                             "confidence": "high"}],
        }

    changes: List[Dict[str, Any]] = []
    suggestions: List[Dict[str, Any]] = []
    revised_units: List[Dict[str, Any]] = []
    terminology = _terminology_consistency(units)
    edits = _read_edits(runner)
    if edits:
        runner.info(f"applying {len(edits)} agent rewrites under semantic guard")

    for unit in units:
        fixed, mechanical = _mechanical_fixes(unit["text"])
        # Terminology unification is deterministic and reversible, so it is
        # applied rather than only suggested: that is the difference between a
        # glossary and a maintained manuscript.
        fixed, term_changes = _apply_terminology(fixed, terminology)
        mechanical.extend(term_changes)
        issues = _sentence_issues(fixed)

        rewrite = edits.get(unit["unit_id"])
        if rewrite:
            problems = _semantic_guard(unit["text"], rewrite["text"])
            if problems:
                # A rewrite that alters a number or a hedge is not a polish; it is
                # a different claim. Keep the original and say why it was refused.
                suggestions.append({
                    "unit_id": unit["unit_id"], "page": unit["page"],
                    "section": unit["section"], "kind": "rewrite_rejected",
                    "reason": "; ".join(problems),
                    "candidate": rewrite["text"][:400],
                    "risk": "high",
                })
            else:
                mechanical.append({
                    "before": unit["text"][:200], "after": rewrite["text"][:200],
                    "reason": rewrite.get("reason") or "agent rewrite accepted after semantic guard",
                    "risk": "none", "type": "rewrite",
                    "unit_id": unit["unit_id"], "page": unit["page"],
                })
                fixed = rewrite["text"]

        for change in mechanical:
            change["unit_id"] = unit["unit_id"]
            change["page"] = unit["page"]
        for issue in issues:
            issue["unit_id"] = unit["unit_id"]
            issue["page"] = unit["page"]
            issue["section"] = unit["section"]

        changes.extend(mechanical)
        suggestions.extend(issues)
        revised_units.append({
            "unit_id": unit["unit_id"],
            "page": unit["page"],
            "section": unit["section"],
            "before": unit["text"],
            "after": fixed,
            "changed": fixed != unit["text"],
            "suggestion_count": len(issues),
        })

    before_text = "\n".join(u["text"] for u in units)
    after_text = "\n".join(u["after"] for u in revised_units)
    deltas = _semantic_delta(before_text, after_text)

    book = evidence.EvidenceBook()
    for unit in units[:300]:
        book.add_text(doc.name, unit["text"][:300], page=unit["page"],
                      section=unit["section"], block_id=unit["block_id"],
                      kind="paragraph")

    uncertainty: List[Dict[str, Any]] = []
    if deltas:
        for delta in deltas:
            uncertainty.append({
                "item": f"semantic:{delta['aspect']}",
                "reason": delta["note"],
                "confidence": "high",
            })
    high_risk = [s for s in suggestions if s.get("risk") == "high"]
    if high_risk:
        uncertainty.append({
            "item": "high-risk suggestions",
            "reason": f"{len(high_risk)} items need author confirmation before applying",
            "confidence": "high",
        })
    if terminology:
        uncertainty.append({
            "item": "terminology",
            "reason": f"{len(terminology)} concepts have more than one surface form",
            "confidence": "medium",
        })

    status = "success" if not deltas else "partial"
    if not any(unit["changed"] for unit in revised_units) and not suggestions:
        status = "success"

    runner.trace.tool_call(
        "text.polish",
        {"units": len(units)},
        f"{len(changes)} mechanical fixes, {len(suggestions)} suggestions",
    )
    runner.note_change(
        f"polished {len(units)} units; {len(changes)} auto-fixable, "
        f"{len(suggestions)} need judgement"
    )

    try:
        runner.deliver(
            "revised.md", after_text, kind="manuscript",
            description="Full polished text with every applied edit already in place",
        )
        runner.deliver(
            "changes.md",
            _render_changes(revised_units, changes, suggestions),
            kind="change-log",
            description="Sentence-level before/after with edit type, reason and unapplied suggestions",
        )
        if terminology:
            runner.deliver(
                "terminology.md", _render_terminology(terminology),
                kind="glossary",
                description="Terminology unified across the manuscript",
            )
    except Exception as exc:
        runner.info(f"deliverables skipped: {exc}")

    return {
        "result": {
            "unit_count": len(units),
            "mechanical_changes": changes,
            "suggestions": suggestions,
            "terminology": terminology,
            "semantic_check": {
                "deltas": deltas,
                "preserved": not deltas,
                "baseline": _semantic_snapshot(before_text),
            },
            "revised_text": after_text,
            "units": revised_units,
        },
        "polish": {
            "changes": changes,
            "suggestions": suggestions,
            "revised_text": after_text,
        },
        "glossary": terminology,
        "evidence": book.to_list(),
        "uncertainty": uncertainty,
        "status": status,
        "materials": materials.describe_materials(docs),
    }
