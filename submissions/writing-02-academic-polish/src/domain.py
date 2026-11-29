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

    for unit in units:
        fixed, mechanical = _mechanical_fixes(unit["text"])
        issues = _sentence_issues(fixed)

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

    terminology = _terminology_consistency(units)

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
