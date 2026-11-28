"""Core logic for 阅读14｜Nanopublication.

A nanopublication is three linked parts: the assertion (the smallest statement
that can be true or false), the provenance (who asserted it, in which paper and
version), and the publication info (when and by whom it was published). This
module builds exactly that, because the topic's four criteria map one-to-one:

  * 拆得细 — a compound sentence becomes several assertions, each independently
    checkable, with conditions and hedges kept attached to the assertion they
    modify instead of being dropped.
  * 对得上 — each assertion carries the minimal quote that supports it, and the
    evidence is typed `direct` (the numbers/terms appear in the quote) or
    `indirect` (the quote supports the claim only through an inference).
  * 追得回 — assertion → evidence → section → paper → authors/year/doi is a
    closed chain; every hop is a field, not a convention.
  * 读得懂 — the export is JSON plus line-oriented N-Quads, so a downstream
    program can parse it without cleaning prose first.

Rule-based extraction is used throughout. Nothing is asserted that the text does
not contain: when a subject or object cannot be located, the assertion is marked
`incomplete` with the reason.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from common import evidence, materials, structure

# -- text signals -----------------------------------------------------------

_NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?(?:\s*[×x]\s*10\s*\^?\s*[-+]?\d+)?")
_UNIT = re.compile(
    r"(?:%|°C|mmHg|kPa|MPa|GPa|Pa|Hz|kHz|MHz|GHz|nm|µm|μm|um|mm|cm|km|mL|µL|uL|L|"
    r"µg|ug|mg|kg|ng|pg|ms|min|h|hr|s|K|eV|keV|MeV|mV|kV|V|mA|A|mW|kW|W|J|kJ|"
    r"mol|mmol|M|mM|µM|uM|nM|rpm|d|days?|hours?|minutes?|weeks?|months?|years?)"
)
_HEDGE = re.compile(
    r"\b(may|might|could|suggest(?:s|ed)?|appears?|seems?|likely|possibly|"
    r"presumably|we assume|it is assumed|tends? to|往往|可能|提示|说明)\b", re.I
)
_CONDITION = re.compile(
    r"\b(?:at|under|in|for|during|within|between|up to|above|below|after|before|"
    r"when|while|if|provided that)\s+[^,.;]{1,60}", re.I
)
_GENERIC = re.compile(
    r"\b(all|every|always|never|none|no one|any|entirely|completely|only)\b", re.I
)
_NOT_A_CLAIM = re.compile(
    r"^(?:in this (?:paper|work|study)|this (?:paper|work|study)|"
    r"the remainder of|the rest of|we (?:organise|organize|structure|outline)|"
    r"section \d|figure \d|table \d|appendix|acknowledg|references|"
    r"本文|本文结构|下一节)",
    re.I,
)
_FUTURE = re.compile(r"\b(future work|we plan|remains? to be|further study|有待)\b", re.I)
_QUESTION = re.compile(r"\?\s*$")
_DEFINITION = re.compile(r"\b(is|are)\s+(?:defined|known|called|termed)\b", re.I)

_RELATIONS: Tuple[Tuple[str, str], ...] = (
    ("better_than", r"\b(outperform\w*|better than|superior to|exceed\w*|"
                    r"outperform\w*|优于|高于)\b"),
    ("measured_value", r"\b(measur\w*|record\w*|quantif\w*|sampled|测量|测得)\b"),
    ("achieved_value", r"\b(achiev\w*|reach\w*|attain\w*|obtain\w*|deliver\w*|"
                       r"达到|实现)\b"),
    ("changed_by", r"\b(increas\w*|decreas\w*|reduc\w*|improv\w*|enhanc\w*|"
                   r"lower\w*|rais\w*|提高|降低)\b"),
    ("causes", r"\b(caus\w*|lead(?:s|ing)? to|result(?:s|ed)? in|attribut\w* to|"
               r"due to|导致|引起)\b"),
    ("suggests", r"\b(suggest\w*|indicat\w*|impl(?:y|ies|ied)|point(?:s|ed)? to|"
                r"提示|表明|说明)\b"),
    ("uses", r"\b(us(?:e|es|ed|ing)|employ\w*|appl(?:y|ies|ied)|rely on|based on|"
             r"integrat\w*|mount\w*|install\w*|embed\w*|采用|使用|基于|集成)\b"),
    ("part_of", r"\b(consists? of|comprises?|contains?|includes?|composed of|"
                r"包含|由.*组成)\b"),
    ("associated_with", r"\b(correlat\w*|associat\w*|accompan\w*|coincid\w*|"
                        r"相关|伴随)\b"),
)
# Only finite verbs may mark the subject/predicate boundary. "monitoring" in
# "Continuous monitoring of X is essential" is a gerund and splitting on it
# yields subject "Continuous", so "-ing" is deliberately excluded.
_VERB = re.compile(r"\b(?P<verb>[a-z]{3,}ed)\b", re.I)
_COPULA = re.compile(
    r"\b(?P<verb>is|are|was|were|has|have|had|remains?|can|could|may|might|"
    r"must|should|will|would)\b", re.I
)
_FINITE_S = re.compile(
    r"\b(?P<verb>shows?|indicates?|suggests?|improves?|reduces?|increases?|"
    r"reaches?|achieves?|uses?|employs?|reports?|demonstrates?|exceeds?|"
    r"outperforms?|differs?|depends?|requires?|contains?|comprises?|consists?|"
    r"measures?|records?|remains?|becomes?|yields?|gives?|provides?)\b", re.I
)
_PRONOUN_SUBJECT = re.compile(r"^(it|they|this|these|those|such|the former|the latter)\b",
                              re.I)
# A leading adverbial ("During a session, ...", "In this work, ...") is a
# condition, not part of the subject; keeping it produces subjects that cannot
# be matched to any entity.
_ADJUNCT = re.compile(
    r"^(?:In|During|At|For|After|Before|With|Without|Under|Over|By|On|Since|As|"
    r"When|While|Across|Among|Through)\b[^,]{0,70},\s*",
    re.I,
)
_STOP_SUBJECT = re.compile(
    r"^(the|a|an|this|that|these|those|we|our|it|they|in|at|for|by|with)\b", re.I
)
_CLAUSE_SPLIT = re.compile(r";\s+|,\s+(?:and|whereas|while|but)\s+|\s+whereas\s+|\s+but\s+")

_CONFIDENT = {"high": 0.9, "medium": 0.6, "low": 0.3}


def _sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _sentences_with_section(doc: Any, doc_title: Optional[str] = None
                            ) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for node in structure.iter_sections(doc):
        title = node.get("title") or ""
        # The title heading carries the author and affiliation lines, which are
        # not assertions about the world and must not become nanopublications.
        if doc_title and title.strip().lower() == doc_title.strip().lower():
            continue
        for block in node.get("blocks", []):
            if _is_metadata(block.text) and len(block.text) < 300:
                continue
            for sentence in structure.sentences(block.text):
                sentence = sentence.strip()
                if len(sentence) < 20:
                    continue
                out.append({
                    "text": sentence,
                    "page": block.page,
                    "block_id": block.block_id,
                    "section": title,
                })
    return out


def _clauses(sentence: str) -> List[str]:
    """Split a compound sentence into independently checkable clauses."""
    parts = [p.strip() for p in _CLAUSE_SPLIT.split(sentence) if p and p.strip()]
    out: List[str] = []
    for part in parts:
        # "X was 1.8 mmHg and Y was 4.2 s" is two claims; "a and b were cured"
        # is one. Only split when both halves contain their own number.
        halves = re.split(r",?\s+and\s+", part)
        if len(halves) == 2 and all(_NUMBER.search(h) for h in halves):
            out.extend(h.strip() for h in halves if h.strip())
        else:
            out.append(part)
    return out or [sentence]


def _verb_position(text: str) -> Tuple[Optional[int], Optional[str]]:
    candidates = [m for m in (_COPULA.search(text), _VERB.search(text),
                              _FINITE_S.search(text)) if m]
    if not candidates:
        return None, None
    first = min(candidates, key=lambda m: m.start())
    return first.start(), first.group("verb")


def _subject_object(text: str) -> Tuple[Optional[str], Optional[str]]:
    text = _ADJUNCT.sub("", text).strip()
    pos, verb = _verb_position(text)
    if pos is None:
        return None, None
    subject = text[:pos].strip(" ,;:")
    obj = text[pos + len(verb or ""):].strip(" ,;:")
    if len(subject.split()) > 8:
        subject = " ".join(subject.split()[-8:])
    return subject or None, obj or None


def _relation_of(text: str) -> str:
    for name, pattern in _RELATIONS:
        if re.search(pattern, text, re.I):
            return name
    return "has_property"


def _qualifiers(text: str) -> Dict[str, Any]:
    adjunct = _ADJUNCT.match(text)
    conditions = []
    for match in _CONDITION.finditer(text):
        phrase = match.group(0).strip(" ,.;")
        if 4 <= len(phrase) <= 70:
            conditions.append(phrase)
    numbers = []
    for match in _NUMBER.finditer(text):
        # "kPa^-1" and "0-40" would otherwise register as free-standing -1 and
        # -40 values; a range is recorded once, with both ends.
        before = text[match.start() - 1] if match.start() > 0 else ""
        if before in "^-–":
            continue
        tail = text[match.end():match.end() + 12].strip()
        if tail[:1] in ("-", "–"):
            end = _NUMBER.match(tail[1:].strip())
            if end:
                numbers.append({"value": f"{match.group(0)}–{end.group(0)}",
                                "unit": None, "kind": "range"})
                continue
        unit = _UNIT.match(tail) if tail else None
        numbers.append({
            "value": match.group(0),
            "unit": unit.group(0) if unit else None,
        })
    hedge = _HEDGE.search(text)
    return {
        "adjunct": adjunct.group(0).strip(" ,") if adjunct else None,
        "conditions": conditions[:4],
        "numbers": numbers[:6],
        "hedge": hedge.group(0).lower() if hedge else None,
        "generic_scope": _GENERIC.search(text).group(0).lower()
        if _GENERIC.search(text) else None,
    }


_METADATA = re.compile(
    r"(@|https?://|\borcid\b|\bdoi\b|keywords?\b|"
    r"\b(university|institute|department|laborator|college|school|academy|"
    r"hospital|centre|center)\b.*\b(china|usa|uk|germany|japan|beijing|shanghai)\b|"
    r"\d{5,6}\s*,?\s*(china|usa|uk|germany|japan)|"
    r"(学院|大学|研究所|通讯作者|收稿日期))",
    re.I,
)


def _is_metadata(text: str) -> bool:
    return bool(_METADATA.search(text))


def _checkability(text: str) -> Dict[str, Any]:
    """Decide whether a clause can be judged true or false at all."""
    if text[:1].islower():
        return {"checkable": False,
                "reason": "sentence fragment: clause starts mid-sentence"}
    if _QUESTION.search(text):
        return {"checkable": False, "reason": "question, not a claim"}
    if _NOT_A_CLAIM.search(text):
        return {"checkable": False, "reason": "structural statement about the paper"}
    if _FUTURE.search(text):
        return {"checkable": False, "reason": "statement about future work"}
    if _DEFINITION.search(text):
        return {"checkable": False,
                "reason": "definition; true by stipulation, not by evidence"}
    if len(text.split()) < 5:
        return {"checkable": False, "reason": "too short to carry a proposition"}
    return {"checkable": True, "reason": ""}


def _evidence_type(claim: str, quote: str) -> Dict[str, Any]:
    """Direct when the load-bearing tokens appear verbatim in the quote."""
    claim_numbers = set(_NUMBER.findall(claim))
    quote_numbers = set(_NUMBER.findall(quote))
    missing = sorted(claim_numbers - quote_numbers)
    same_sentence = evidence.normalize(claim)[:120] in evidence.normalize(quote)
    if missing:
        return {
            "evidence_type": "indirect",
            "reason": "claim numbers are not in the quoted span: " + ", ".join(missing),
            "strength": "medium",
        }
    if not same_sentence:
        return {
            "evidence_type": "indirect",
            "reason": "quote is a wider span than the clause; the link needs inference",
            "strength": "medium",
        }
    return {"evidence_type": "direct", "reason": "", "strength": "high"}


def _paper_metadata(doc: Any) -> Dict[str, Any]:
    front = [b.text for b in doc.all_blocks()[:14]]
    joined = " ".join(front)
    title = None
    for line in front:
        cleaned = structure.plain(line).strip()
        if cleaned and len(cleaned) > 15 and not re.match(r"^(abstract|摘要)", cleaned, re.I):
            title = cleaned[:240]
            break
    authors: List[str] = []
    for line in front[:6]:
        cleaned = structure.plain(line).strip()
        if not cleaned or cleaned == title:
            continue
        if re.search(r"\b(university|institute|department|laborator|college|"
                     r"school|academy|中心|学院|大学|研究所)\b", cleaned, re.I):
            break
        if re.search(r"\d{3,}|@|http", cleaned):
            continue
        if 2 <= len(cleaned.split()) <= 20:
            for piece in re.split(r",|;| and ", cleaned):
                piece = piece.strip()
                if 2 <= len(piece.split()) <= 5 and re.search(r"[A-Za-z\u4e00-\u9fff]", piece):
                    authors.append(piece)
    year = None
    year_match = re.search(r"\b(19|20)\d{2}\b", joined)
    if year_match:
        year = year_match.group(0)
    doi = re.search(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b", joined)
    venue = re.search(
        r"\b(Nature(?:\s+\w+)?|Science|Cell(?:\s+\w+)?|"
        r"[A-Z][A-Za-z&\s]{2,40}?(?:Journal|Letters|Reviews|Transactions|Proceedings))\b",
        joined,
    )
    return {
        "title": title,
        "authors": authors[:12],
        "year": year,
        "venue": venue.group(0).strip() if venue else None,
        "doi": doi.group(0) if doi else None,
        "source_file": doc.name,
        "version": "as supplied in this case",
    }


def _triple(subject: Optional[str], relation: str, obj: Optional[str],
            qualifiers: Dict[str, Any]) -> Dict[str, Any]:
    """A subject-predicate-object view, honest about missing slots."""
    missing = [name for name, value in (("subject", subject), ("object", obj))
               if not value]
    return {
        "subject": subject,
        "relation": relation,
        "object": obj,
        "complete": not missing,
        "missing_slots": missing,
    }


def _quality_checks(assertion: Dict[str, Any]) -> List[Dict[str, Any]]:
    flags: List[Dict[str, Any]] = []
    qual = assertion["qualifiers"]
    if qual["generic_scope"] and not qual["conditions"]:
        flags.append({
            "code": "overbroad_claim",
            "severity": "error",
            "message": f"universal scope ('{qual['generic_scope']}') with no stated "
                       "condition",
            "basis": "a universal claim needs either complete coverage or a condition",
        })
    if not assertion["evidence"]["quote"]:
        flags.append({
            "code": "no_evidence",
            "severity": "error",
            "message": "assertion has no supporting quote",
            "basis": "an assertion without evidence cannot be checked",
        })
    if not assertion["triple"]["complete"]:
        flags.append({
            "code": "incomplete_triple",
            "severity": "warning",
            "message": "missing " + ", ".join(assertion["triple"]["missing_slots"]),
            "basis": "subject or object could not be located in the clause",
        })
    if assertion["subject_pronoun"]:
        flags.append({
            "code": "pronoun_subject",
            "severity": "warning",
            "message": "subject is a pronoun; the antecedent lives in the previous "
                       "sentence",
            "basis": "pronoun resolution is not attempted, so the node may be ambiguous",
        })
    if assertion["evidence"]["evidence_type"] == "indirect":
        flags.append({
            "code": "indirect_evidence",
            "severity": "info",
            "message": assertion["evidence"]["reason"],
            "basis": "the quote supports the claim through an inference step",
        })
    return flags


def _nquads(nanopubs: List[Dict[str, Any]]) -> str:
    """Line-oriented N-Quads: one triple per line, tab-free, ASCII escapes."""

    def escape(text: Optional[str]) -> str:
        if not text:
            return "?"
        return (text.replace("\\", "\\\\").replace('"', '\\"')
                    .replace("\n", "\\n").replace("\r", " ").strip())

    lines: List[str] = []
    for np in nanopubs:
        graph = f"<urn:nanopub:{np['nanopub_id']}>"
        subject = f"<urn:nanopub:{np['nanopub_id']}:assertion:subject>"
        predicate = np["triple"]["relation"]
        obj = np["triple"]["object"]
        if obj and _NUMBER.fullmatch(obj.strip()):
            object_term = f'"{escape(obj)}"^^<http://www.w3.org/2001/XMLSchema#decimal>'
        else:
            object_term = f'"{escape(obj)}"'
        lines.append(f"{subject} <urn:relation:{predicate}> {object_term} {graph} .")
        lines.append(
            f'<urn:nanopub:{np["nanopub_id"]}:assertion> '
            f'<http://www.w3.org/1999/02/22-rdf-syntax-ns#value> '
            f'"{escape(np["assertion_text"])}" {graph} .'
        )
        lines.append(
            f'<urn:nanopub:{np["nanopub_id"]}:assertion> '
            f'<urn:np:hasEvidence> '
            f'"{escape(np["evidence"]["quote"])}" {graph} .'
        )
        lines.append(
            f'<urn:nanopub:{np["nanopub_id"]}:provenance> '
            f'<urn:np:derivedFrom> '
            f'"{escape(np["provenance"]["source_file"])}" {graph} .'
        )
        lines.append(
            f'<urn:nanopub:{np["nanopub_id"]}:publication> '
            f'<urn:np:assertedBy> '
            f'"{escape(", ".join(np["provenance"]["authors"]) or "unknown")}" {graph} .'
        )
    return "\n".join(lines)


# --------------------------------------------------------------------- pipeline

def _render_claims(nanopubs: List[Dict[str, Any]]) -> str:
    """Human-readable claim table; the machine-readable copy is the .nq export."""
    from common import deliverable as dv

    rows = []
    for item in nanopubs[:200]:
        triple = item.get("triple") or {}
        evidence = item.get("evidence") or {}
        rows.append([
            item.get("nanopub_id", ""),
            (item.get("assertion_text") or "")[:160],
            f"{triple.get('subject', '')} → {triple.get('relation', '')} → {triple.get('object', '')}"[:160],
            str(evidence.get("page") or ""),
            str(evidence.get("block_id") or ""),
            "hedged" if item.get("hedged") else "",
        ])
    table = dv.table_to_markdown(
        ["id", "断言", "主体→关系→客体", "页", "区块", "限定"], rows,
        "逐条断言与证据位置；完整结构见 nanopublications.json / .nq")
    return "# Claims\n\n" + table + "\n"


def run(case: Dict[str, Any], runner: Any) -> Dict[str, Any]:
    docs = materials.load_materials(case, runner.task_text)
    if not docs:
        return {
            "result": None,
            "status": "stuck",
            "uncertainty": [{
                "item": "materials",
                "reason": "no readable document found in the case materials",
                "confidence": "high",
            }],
            "evidence": [],
        }

    doc = docs[0]
    runner.info(f"building nanopublications from {doc.name}")

    meta = _paper_metadata(doc)
    book = evidence.EvidenceBook()
    sentences = _sentences_with_section(doc, doc_title=meta.get("title"))

    nanopubs: List[Dict[str, Any]] = []
    skipped: List[Dict[str, Any]] = []

    for item in sentences:
        for clause in _clauses(item["text"]):
            check = _checkability(clause)
            if not check["checkable"]:
                skipped.append({
                    "text": structure.clip(clause, 200),
                    "reason": check["reason"],
                    "page": item["page"],
                    "block_id": item["block_id"],
                })
                continue

            subject, obj = _subject_object(clause)
            relation = _relation_of(clause)
            # Passive voice: "The sensor was integrated into X" leaves the
            # participle at the head of the object. The participle is the real
            # predicate, so it moves into the relation and the object becomes the
            # thing acted on.
            if obj:
                participle = re.match(r"^([a-z]{3,}ed)\b", obj)
                remainder = obj[participle.end():].strip() if participle else ""
                if participle and len(remainder.split()) >= 2:
                    relation = _relation_of(participle.group(1))
                    # Drop the preposition the participle governs: the object is
                    # the thing, not the prepositional phrase.
                    obj = re.sub(r"^(?:into|onto|to|from|with|on|in|at|by|"
                                 r"against|through|using)\s+", "", remainder)
            qualifiers = _qualifiers(clause)
            ev = _evidence_type(clause, item["text"])

            anchor = book.add_text(
                doc.name, structure.clip(item["text"], 300), page=item["page"],
                block_id=item["block_id"], section=item["section"],
                kind="nanopub_evidence", confidence=ev["strength"],
            )
            evidence_id = "a" + evidence.short_hash(anchor.quote)[:10]
            np_id = "np-" + _sha1(f"{clause}|{item['block_id']}|{doc.name}")[:16]

            assertion = {
                "nanopub_id": np_id,
                "assertion_text": structure.clip(clause, 400),
                "triple": _triple(subject, relation, obj, qualifiers),
                "qualifiers": qualifiers,
                "hedged": bool(qualifiers["hedge"]),
                "subject_pronoun": bool(subject and _PRONOUN_SUBJECT.match(subject)),
                "evidence": {
                    "quote": structure.clip(item["text"], 400),
                    "page": item["page"],
                    "block_id": item["block_id"],
                    "section": item["section"],
                    "anchor_id": evidence_id,
                    "evidence_type": ev["evidence_type"],
                    "reason": ev["reason"],
                    "strength": ev["strength"],
                },
                "provenance": dict(meta),
                "publication": {
                    "asserted_by": "pipeline:reading-14-nanopublication",
                    "generated_from": doc.name,
                    "is_machine_generated": True,
                    "needs_human_confirmation": ev["evidence_type"] != "direct",
                },
            }
            assertion["quality"] = _quality_checks(assertion)
            nanopubs.append(assertion)

    # Duplicate assertions are a real defect: the same claim restated in the
    # abstract and the conclusion should be one nanopublication with two quotes.
    by_text: Dict[str, Dict[str, Any]] = {}
    for np in nanopubs:
        key = evidence.normalize(np["assertion_text"]).lower()[:160]
        if key in by_text:
            by_text[key].setdefault("restatements", []).append({
                "page": np["evidence"]["page"],
                "block_id": np["evidence"]["block_id"],
                "quote": np["evidence"]["quote"],
            })
            continue
        by_text[key] = np
    merged = list(by_text.values())

    flags = [{"nanopub_id": np["nanopub_id"], "flags": np["quality"]}
             for np in merged if np["quality"]]
    direct = sum(1 for np in merged
                 if np["evidence"]["evidence_type"] == "direct")
    summary = {
        "paper": meta,
        "nanopublication_count": len(merged),
        "candidate_count": len(nanopubs),
        "skipped_count": len(skipped),
        "direct_evidence_count": direct,
        "indirect_evidence_count": len(merged) - direct,
        "hedged_count": sum(1 for np in merged if np["hedged"]),
        "complete_triple_count": sum(1 for np in merged if np["triple"]["complete"]),
        "evidence_ratio": round(direct / max(len(merged), 1), 3),
        "quality_flag_count": sum(len(np["quality"]) for np in merged),
        "relations_used": sorted({np["triple"]["relation"] for np in merged}),
    }

    runner.info(f"{len(merged)} nanopublications ({direct} direct evidence), "
                f"{len(skipped)} non-claim clauses skipped")

    uncertainty: List[Dict[str, Any]] = []
    if not merged:
        uncertainty.append({
            "item": "assertions",
            "reason": "no checkable clause found; the material may be reference or "
                      "front matter rather than body text",
            "confidence": "high",
        })
    if any(not np["triple"]["complete"] for np in merged):
        count = sum(1 for np in merged if not np["triple"]["complete"])
        uncertainty.append({
            "item": "triple completeness",
            "reason": f"{count} assertions have an unresolved subject or object; "
                      "they carry the quote but not a full subject-predicate-object",
            "confidence": "medium",
        })
    if meta["authors"] and len(meta["authors"]) > 6:
        uncertainty.append({
            "item": "author list",
            "reason": "author extraction is positional and may include group names",
            "confidence": "medium",
        })
    if not meta["doi"]:
        uncertainty.append({
            "item": "persistent identifier",
            "reason": "no DOI found in the supplied text; the provenance chain ends at "
                      "the file name",
            "confidence": "high",
        })

    status = "success"
    if not merged:
        status = "stuck"
    elif summary["evidence_ratio"] < 0.5 or any(
            f["code"] == "no_evidence" for np in merged for f in np["quality"]):
        status = "partial"

    nquads = _nquads(merged)
    export = {
        "@context": {
            "np": "urn:np:",
            "assertion": "np:assertion",
            "provenance": "np:provenance",
            "publication": "np:publication",
            "relation": "urn:relation:",
        },
        "type": "NanopublicationSet",
        "paper": meta,
        "count": len(merged),
        "nanopublications": merged,
    }

    # Write the machine-readable exports next to result.json so a downstream
    # program can consume them without re-running the pipeline.
    # Beside result.json, not nested under results/results.
    out_dir = runner.out_root
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for name, payload in (
        ("nanopublications.json", json.dumps(export, ensure_ascii=False, indent=2)),
        ("nanopublications.nq", nquads),
    ):
        path = os.path.join(out_dir, name)
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(payload)
            written.append(name)
        except Exception as exc:  # pragma: no cover - filesystem guard
            runner.info(f"could not write {name}: {exc}")

    runner.trace.tool_call(
        "nanopub.build",
        {"file": doc.name, "clauses": len(sentences)},
        f"{len(merged)} nanopublications, {direct} direct evidence",
    )
    runner.note_change(
        f"{len(merged)} assertions exported as JSON + N-Quads; "
        f"{len(skipped)} clauses rejected as non-claims"
    )

    try:
        runner.deliver(
            "claims.md", _render_claims(merged),
            kind="table",
            description="Readable claim table; machine-readable form is nanopublications.json/.nq",
        )
    except Exception as exc:
        runner.info(f"deliverable skipped: {exc}")

    return {
        "result": {
            "paper": meta,
            "summary": summary,
            "nanopublications": merged,
            "skipped_clauses": skipped[:40],
            "quality_flags": flags,
            "exports": written,
            "schema": {
                "assertion": ["assertion_text", "triple", "qualifiers",
                              "hedged", "evidence"],
                "provenance": ["title", "authors", "year", "venue", "doi",
                               "source_file"],
                "publication": ["asserted_by", "generated_from",
                                "is_machine_generated", "needs_human_confirmation"],
                "evidence": ["quote", "page", "block_id", "section", "anchor_id",
                             "evidence_type", "strength"],
                "serialisations": ["application/json", "application/n-quads"],
            },
            "nquads_preview": "\n".join(nquads.splitlines()[:12]),
        },
        "assertions": merged,
        "outline": structure.section_outline(doc),
        "evidence": book.to_list(),
        "uncertainty": uncertainty,
        "status": status,
        "materials": materials.describe_materials(docs),
    }
