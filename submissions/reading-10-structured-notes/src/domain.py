"""Core logic for 阅读10｜文献总结与结构化笔记.

The topic asks for four things, and they decide the data model here:

  * 对得上 — summaries follow the paper's own section order, not a generic
    abstract template.
  * 留得住 — research question, data, method, findings and limitations are all
    recorded, including the conditions the conclusions depend on.
  * 找得回 — every note carries a page + block id + verbatim quote.
  * 用得上 — the note is emitted as retrievable structure (paper card, atomic
    knowledge points, an index) plus a rendered markdown note.

Nothing is inferred beyond the text. Where a field cannot be found it is
reported as `not_reported` with a reason instead of being filled with a
plausible-looking guess.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from common import evidence, materials, structure

# -- section typing ---------------------------------------------------------

_KIND_RULES: Tuple[Tuple[str, "re.Pattern[str]"], ...] = (
    ("abstract", re.compile(r"^(abstract|摘要)\b", re.I)),
    ("background", re.compile(r"(introduction|background|引言|前言|绪论)", re.I)),
    ("related", re.compile(r"(related\s+work|literature|prior\s+work|研究现状|相关工作)", re.I)),
    ("method", re.compile(r"(method|methodology|experimental|materials?\s+and\s+methods|"
                          r"approach|方法|实验)", re.I)),
    ("results", re.compile(r"(results?|findings?|结果)", re.I)),
    ("discussion", re.compile(r"(discussion|讨论)", re.I)),
    ("limitations", re.compile(r"(limitation|限制|不足)", re.I)),
    ("conclusion", re.compile(r"(conclusion|summary|结论|总结)", re.I)),
    ("references", re.compile(r"^(references|bibliography|参考文献)\s*$", re.I)),
)

_PURPOSE = {
    "abstract": "states the problem, the approach and the headline result in compressed form",
    "background": "argues why the problem matters and what is not yet solved",
    "related": "positions the work against prior methods and names what they cannot do",
    "method": "defines the data, protocol and conditions that make the results reproducible",
    "results": "reports what was measured, with numbers and comparison points",
    "discussion": "interprets the results and states the conditions under which they hold",
    "limitations": "names what the study did not establish",
    "conclusion": "restates the claim at the strength the evidence supports",
    "references": "lists the sources cited in the body",
    "other": "carries supporting detail",
}

# -- sentence signals -------------------------------------------------------

_RESEARCH_QUESTION = re.compile(
    r"\b(we (?:address|investigate|ask|examine|study|tackle|target)|"
    r"this (?:paper|work|study) (?:addresses|investigates|asks|examines)|"
    r"(?:the )?(?:question|goal|aim|objective) (?:of|here)|"
    r"remains? (?:unclear|unknown|an open)|we ask whether|本文(?:研究|探讨|关注)|"
    r"研究问题)\b",
    re.I,
)
_DATA = re.compile(
    r"\b(dataset|corpus|cohort|specimens?|samples?|patients?|subjects?|participants?|"
    r"benchmark|database|records?|((?:\d+|two|three|four|five|six|ten|twenty|"
    r"twenty-four)\s+(?:runs?|trials?|sessions?|replicates?|mice|rats?|cells?))|"
    r"数据集|样本|受试者|病例)\b",
    re.I,
)
_METHOD_CUE = re.compile(
    r"\b(we (?:use|used|employ|apply|propose|develop|design|construct|fabricate|"
    r"train|fine-?tune|measure|simulate|compute)|was (?:measured|computed|"
    r"fabricated|constructed|performed)|were (?:measured|computed|collected|"
    r"performed|randomi[sz]ed)|protocol|procedure|采用|构建|提出|测量)\b",
    re.I,
)
_FINDING = re.compile(
    r"\b(we (?:find|found|show|showed|observe|observed|report|reported|"
    r"demonstrate|demonstrated)|results? (?:show|showed|indicate|suggest)|"
    r"was (?:reduced|improved|increased|decreased)|outperform\w*|"
    r"发现|结果表明|显著)\b",
    re.I,
)
_LIMITATION = re.compile(
    r"\b(limitation|limited|caveat|however|not (?:tested|evaluated|considered)|"
    r"we did not|future work|remains? (?:unclear|unknown|to be)|"
    r"cannot|may not|局限|不足|未(?:能|测试)|有待)\b",
    re.I,
)
_BASELINE = re.compile(
    r"\b(baseline|compared (?:with|to)|in comparison|reference (?:method|transducer|"
    r"model)|state[- ]of[- ]the[- ]art|control (?:group|condition)|对照|基线)\b",
    re.I,
)
_METRIC = re.compile(
    r"\b(accuracy|precision|recall|f1|auc|rmse|mae|mape|r2|r\^2|iou|bleu|"
    r"perplexity|sensitivity|specificity|error|latency|throughput|"
    r"指标|精度|误差|灵敏度)\b",
    re.I,
)
_NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?")
_CITE = re.compile(
    r"(\[\d+(?:\s*[-,–]\s*\d+)*\]|\\cite\{[^}]+\}|"
    r"\(\s*[A-Z][A-Za-z-]+[^)]{0,40}\d{4}[a-z]?\s*\))"
)
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_DOI = re.compile(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b")
_VENUE = re.compile(
    r"\b(Nature(?:\s+\w+)?|Science(?:\s+\w+)?|Cell(?:\s+\w+)?|"
    r"[A-Z][A-Za-z&\s]{2,40}?(?:Journal|Letters|Reviews|Transactions|Proceedings|"
    r"Conference|Symposium|Magazine)|arXiv|bioRxiv|medRxiv)\b"
)
_ABBREV = re.compile(r"\b([A-Z][A-Za-z]*(?:\s+[A-Za-z]+){0,4})\s*\(([A-Z]{2,8})\)")
_DEFINITION = re.compile(
    r"(?P<term>[A-Za-z][A-Za-z0-9\- ]{2,50})\s+(?:is|are|refers to|denotes|means)\s+"
    r"(?P<def>[^.;]{10,300})",
    re.I,
)


def _anchor_id(anchor: Any) -> str:
    """Stable id for an anchor: the platform has no anchor uuid, but the quote
    hash is deterministic across runs, so notes can cite it."""
    return "a" + evidence.short_hash(anchor.quote)[:10]


def _kind_of(title: str) -> str:
    for kind, pattern in _KIND_RULES:
        if pattern.search(title or ""):
            return kind
    return "other"


def _sentence_items(blocks: List[Any]) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for block in blocks:
        for index, sentence in enumerate(structure.sentences(block.text)):
            text = sentence.strip()
            if len(text) < 25:
                continue
            items.append({
                "text": text,
                "page": block.page,
                "block_id": block.block_id,
                "index_in_block": index,
            })
    return items


def _informativeness(sentence: str) -> float:
    """Prefer sentences that carry numbers, claims and conditions."""
    score = 0.0
    score += 1.0 * len(_NUMBER.findall(sentence))
    if _FINDING.search(sentence):
        score += 2.0
    if _RESEARCH_QUESTION.search(sentence):
        score += 2.0
    if _LIMITATION.search(sentence):
        score += 1.5
    if _METHOD_CUE.search(sentence):
        score += 1.0
    if _CITE.search(sentence):
        score += 0.5
    words = len(sentence.split())
    if words < 8:
        score -= 0.5
    if words > 70:
        score -= 1.0
    return score


def _section_summaries(
    doc: Any, book: evidence.EvidenceBook, per_section: int = 4,
    doc_title: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Chapter-aligned summaries: one entry per section, in paper order."""
    summaries: List[Dict[str, Any]] = []
    outline = structure.section_outline(doc)

    for node in structure.iter_sections(doc):
        merged = structure.with_subsections(node)
        kind = _kind_of(merged["title"])
        if kind == "references":
            continue
        # The document-title heading wraps the whole paper; it is a label, not a
        # section, and must not appear as a chapter in the note.
        if doc_title and merged["title"].strip().lower() == doc_title.strip().lower() \
                and node.get("children"):
            continue
        # A heading that only wraps subsections (e.g. "Methods" over 3.1-3.4)
        # is a container: its content lives in the children, so summarising it
        # with merged blocks would duplicate every child entry.
        is_container = bool(node.get("children")) and not node.get("blocks")
        items = [] if is_container else _sentence_items(node.get("blocks", []))
        if not items:
            summaries.append({
                "section": merged["title"],
                "kind": kind,
                "purpose": _PURPOSE.get(kind, _PURPOSE["other"]),
                "page": merged.get("page"),
                "block_id": merged.get("heading_block_id"),
                "subsections": [s["title"] for s in merged.get("subsections", [])],
                "key_points": [],
                "word_count": 0,
                "status": "container" if is_container else "empty",
            })
            continue

        ranked = sorted(items, key=lambda it: -_informativeness(it["text"]))
        chosen = ranked[:per_section]
        # Restore reading order so the summary does not read like a jumble.
        order = {id(it): i for i, it in enumerate(items)}
        chosen.sort(key=lambda it: order[id(it)])

        key_points = []
        for item in chosen:
            anchor = book.add_text(
                doc.name, structure.clip(item["text"], 300), page=item["page"],
                block_id=item["block_id"], section=merged["title"],
                kind="note", confidence="high",
            )
            key_points.append({
                "point": structure.clip(item["text"], 320),
                "page": item["page"],
                "block_id": item["block_id"],
                "anchor_id": _anchor_id(anchor),
                "signals": {
                    "has_number": bool(_NUMBER.search(item["text"])),
                    "has_finding": bool(_FINDING.search(item["text"])),
                    "has_limitation": bool(_LIMITATION.search(item["text"])),
                    "has_citation": bool(_CITE.search(item["text"])),
                },
            })

        summaries.append({
            "section": merged["title"],
            "kind": kind,
            "purpose": _PURPOSE.get(kind, _PURPOSE["other"]),
            "page": merged.get("page"),
            "block_id": merged.get("heading_block_id"),
            "subsections": [s["title"] for s in merged.get("subsections", [])],
            "key_points": key_points,
            "word_count": sum(len(i["text"].split()) for i in items),
            "status": "summarised",
        })

    # Carry-over links: each section states what the next one depends on.
    for index, item in enumerate(summaries[:-1]):
        nxt = summaries[index + 1]
        item["carries_over_to"] = nxt["section"]
        nxt["depends_on"] = item["section"]

    return summaries, outline


def _rank_hits(
    sentences: List[Dict[str, Any]],
    pattern: "re.Pattern[str]",
    preferred_kinds: Tuple[str, ...] = (),
    limit: int = 3,
    require_number: bool = False,
) -> List[Dict[str, Any]]:
    """Match sentences, then order them by where a reader would look first.

    A limitations claim in the Limitations section outranks the same word in
    Related Work, and a data description next to a number outranks one that only
    mentions "patient" in passing.
    """
    hits = [s for s in sentences if pattern.search(s["text"])]
    if require_number:
        # "blood is drawn from the patient" mentions data vocabulary but states
        # no quantity; a real data field names how much or which corpus.
        with_number = [s for s in hits if _NUMBER.search(s["text"])]
        hits = with_number or hits
    if not hits:
        return []

    def score(item: Dict[str, Any]) -> Tuple[int, int, float]:
        structural = 1 if item.get("kind") in preferred_kinds else 0
        quantitative = 1 if _NUMBER.search(item["text"]) else 0
        return (structural, quantitative, _informativeness(item["text"]))

    return sorted(hits, key=score, reverse=True)[:limit]


def _paper_card(
    doc: Any,
    sentences: List[Dict[str, Any]],
    book: evidence.EvidenceBook,
    summaries: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Uniform, comparable fields; each one says how it was obtained."""

    def pack(field_name: str, hits: List[Dict[str, Any]], judge: str) -> Dict[str, Any]:
        if not hits:
            return {
                "field": field_name,
                "value": None,
                "status": "not_reported",
                "anchors": [],
                "judged_by": judge,
                "reason": f"no sentence matching {field_name} found in the text",
            }
        anchors = []
        for hit in hits:
            anchor = book.add_text(
                doc.name, structure.clip(hit["text"], 300), page=hit["page"],
                block_id=hit["block_id"], section=hit.get("section", ""),
                kind=f"card:{field_name}", confidence="high",
            )
            anchors.append({
                "anchor_id": _anchor_id(anchor),
                "page": hit["page"],
                "block_id": hit["block_id"],
                "quote": structure.clip(hit["text"], 240),
            })
        return {
            "field": field_name,
            "value": [structure.clip(h["text"], 300) for h in hits],
            "status": "reported",
            "anchors": anchors,
            "judged_by": judge,
        }

    rq_hits = _rank_hits(sentences, _RESEARCH_QUESTION,
                         ("background", "abstract"), 2)
    data_hits = _rank_hits(sentences, _DATA, ("method", "results", "abstract"), 3,
                           require_number=True)
    method_hits = _rank_hits(sentences, _METHOD_CUE, ("method", "abstract"), 3)
    find_hits = _rank_hits(sentences, _FINDING,
                           ("results", "abstract", "conclusion"), 3)
    limit_hits = _rank_hits(sentences, _LIMITATION, ("limitations", "discussion"), 3)
    base_hits = _rank_hits(sentences, _BASELINE, ("results", "method", "related"), 2)
    metric_hits = _rank_hits(sentences, _METRIC, ("results", "abstract"), 3,
                             require_number=True)

    front = " ".join(b.text for b in doc.all_blocks()[:12])
    years = [m.group(0) for m in _YEAR.finditer(front)]
    venue_match = _VENUE.search(front)
    doi_match = _DOI.search(front) or _DOI.search(
        " ".join(b.text for b in doc.all_blocks()))
    venue_year = {
        "field": "venue_year",
        "value": {
            "venue": venue_match.group(0).strip() if venue_match else None,
            "year": years[0] if years else None,
            "doi": doi_match.group(0) if doi_match else None,
        },
        "status": "reported" if (venue_match or years) else "not_reported",
        "judged_by": "machine",
        "anchors": [],
    }

    card = {
        "research_question": pack("research_question", rq_hits, "machine"),
        "data": pack("data", data_hits, "machine"),
        "method": pack("method", method_hits, "machine"),
        "main_findings": pack("main_findings", find_hits, "machine"),
        "limitations": pack("limitations", limit_hits, "machine"),
        "baselines": pack("baselines", base_hits, "machine"),
        "metrics": pack("metrics", metric_hits, "machine"),
        "venue_year": venue_year,
    }
    missing = [k for k, v in card.items()
               if isinstance(v, dict) and v.get("status") != "reported"]
    card["comparability"] = {
        "comparable_fields": [k for k, v in card.items()
                              if isinstance(v, dict) and v.get("status") == "reported"],
        "missing_fields": missing,
        # Fields a rule cannot settle even when the text looks like it does.
        "manual_review_required": [f for f in ("research_question", "limitations")
                                   if f in missing],
    }
    card["sections_used"] = [s["section"] for s in summaries]
    return card


def _knowledge_points(
    doc: Any,
    sentences: List[Dict[str, Any]],
    book: evidence.EvidenceBook,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Atomic, deduplicated, retrievable items with alias handling."""
    points: List[Dict[str, Any]] = []
    seen: Dict[str, Dict[str, Any]] = {}
    aliases: Dict[str, str] = {}

    full_text = " ".join(s["text"] for s in sentences)

    # Abbreviations declared as "Full Name (ABBR)" become aliases of one concept.
    for match in _ABBREV.finditer(full_text):
        long_form, short = match.group(1).strip(), match.group(2).strip()
        if len(long_form.split()) < 2:
            continue
        key = structure.plain(long_form).lower()
        aliases.setdefault(short.lower(), key)
        aliases.setdefault(key, key)

    def add_point(kind: str, term: str, detail: str, hit: Dict[str, Any]) -> None:
        key = re.sub(r"\s+", " ", term.strip().lower())
        key = aliases.get(key, key)
        if not key or len(key) < 3:
            return
        anchor = book.add_text(
            doc.name, structure.clip(hit["text"], 300), page=hit["page"],
            block_id=hit["block_id"], kind=f"kp:{kind}", confidence="high",
        )
        if key in seen:
            existing = seen[key]
            existing["occurrences"] += 1
            if detail and detail not in existing.get("details", []):
                existing.setdefault("details", []).append(structure.clip(detail, 240))
            # Only a concept can genuinely be defined two incompatible ways.
            # For methods and metrics, a second sentence is just another
            # occurrence, and recording it as a conflict would bury the real ones.
            if kind == "concept" and existing.get("statement") and detail and \
                    evidence.normalize(existing["statement"]) != evidence.normalize(detail):
                existing.setdefault("variant_statements", []).append(
                    structure.clip(detail, 240))
            return
        point = {
            "kp_id": f"kp{len(points) + 1:03d}",
            "type": kind,
            "term": term.strip(),
            "statement": structure.clip(detail or hit["text"], 320),
            "aliases": sorted({k for k, v in aliases.items() if v == key and k != key}),
            "page": hit["page"],
            "block_id": hit["block_id"],
            "anchor_id": _anchor_id(anchor),
            "occurrences": 1,
            "details": [structure.clip(detail, 240)] if detail else [],
        }
        seen[key] = point
        points.append(point)

    for hit in sentences:
        text = hit["text"]
        definition = _DEFINITION.search(text)
        if definition:
            add_point("concept", definition.group("term").strip(),
                      definition.group("def").strip(), hit)
        if _METRIC.search(text) and _NUMBER.search(text):
            add_point("metric", _METRIC.search(text).group(0), text, hit)
        if _METHOD_CUE.search(text):
            add_point("method", _METHOD_CUE.search(text).group(0).strip(), text, hit)
        if _LIMITATION.search(text):
            add_point("constraint", _LIMITATION.search(text).group(0).strip(), text, hit)
        if _DATA.search(text) and _NUMBER.search(text):
            add_point("data", _DATA.search(text).group(0).strip(), text, hit)

    conflicts = [
        {"kp_id": p["kp_id"], "term": p["term"],
         "reason": "same term described with different statements",
         "statements": [p["statement"]] + p.get("variant_statements", [])}
        for p in points if p.get("variant_statements")
    ]

    index: Dict[str, List[str]] = {}
    for point in points:
        tokens = set(re.findall(r"[a-z0-9]{4,}", point["term"].lower())) | \
            set(re.findall(r"[a-z0-9]{4,}", point["statement"].lower()))
        for token in tokens:
            index.setdefault(token, []).append(point["kp_id"])
    top_terms = sorted(index.items(), key=lambda kv: -len(kv[1]))[:40]

    return points, {
        "term_count": len(index),
        "top_terms": [{"term": t, "kp_ids": ids[:6]} for t, ids in top_terms],
        "conflicts": conflicts,
    }


def _coverage(card: Dict[str, Any], summaries: List[Dict[str, Any]],
              outline: List[Dict[str, Any]]) -> Dict[str, Any]:
    required = ["research_question", "data", "method", "main_findings", "limitations"]
    present = [f for f in required if card.get(f, {}).get("status") == "reported"]
    missing = [f for f in required if f not in present]
    kinds = {s["kind"] for s in summaries}
    return {
        "required_elements": required,
        "present": present,
        "missing": missing,
        "element_ratio": round(len(present) / len(required), 3),
        "sections": len(summaries),
        "headings": len(outline),
        "has_results_section": "results" in kinds,
        "has_limitations_section": "limitations" in kinds or "limitations" in present,
        "empty_sections": [s["section"] for s in summaries if s["status"] == "empty"],
        "container_sections": [s["section"] for s in summaries
                               if s["status"] == "container"],
    }


def _note_markdown(
    title: Optional[str], card: Dict[str, Any], summaries: List[Dict[str, Any]],
    points: List[Dict[str, Any]], coverage: Dict[str, Any],
) -> str:
    """A note someone can actually read next time, not just a JSON dump."""
    lines = [f"# {title or 'Untitled document'}", ""]

    lines.append("## Paper card")
    for field, entry in card.items():
        if not isinstance(entry, dict) or "field" not in entry:
            continue
        if entry["status"] == "reported":
            value = entry["value"]
            rendered = "; ".join(value) if isinstance(value, list) else str(value)
            pages = ", ".join(f"p{a['page']}" for a in entry.get("anchors", [])
                              if a.get("page"))
            lines.append(f"- **{field}**: {rendered}" + (f" ({pages})" if pages else ""))
        else:
            lines.append(f"- **{field}**: not reported")
    lines.append("")

    lines.append("## Section notes")
    for summary in summaries:
        lines.append(f"### {summary['section']}")
        lines.append(f"_{summary['purpose']}_")
        if summary.get("subsections"):
            lines.append("Subsections: " + ", ".join(summary["subsections"]))
        for point in summary["key_points"]:
            lines.append(f"- (p{point['page']}) {point['point']}")
        if not summary["key_points"]:
            lines.append("- (no extractable sentence)")
        lines.append("")

    if points:
        lines.append("## Knowledge points")
        for point in points[:60]:
            lines.append(f"- `{point['kp_id']}` [{point['type']}] **{point['term']}** "
                         f"— {point['statement']} (p{point['page']})")
        lines.append("")

    lines.append("## Coverage")
    lines.append(f"- elements present: {', '.join(coverage['present']) or 'none'}")
    lines.append(f"- elements missing: {', '.join(coverage['missing']) or 'none'}")
    return "\n".join(lines)


# --------------------------------------------------------------------- pipeline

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
    runner.info(f"building structured notes for {doc.name}")

    book = evidence.EvidenceBook()

    doc_title: Optional[str] = None
    for node in structure.sections_tree(doc):
        if node.get("title") == "__preamble__" and node.get("blocks"):
            doc_title = structure.plain(node["blocks"][0].text)[:200]
            break
    if not doc_title:
        first = next(structure.iter_sections(doc), None)
        if first is not None:
            doc_title = first.get("title")

    summaries, outline = _section_summaries(doc, book, doc_title=doc_title)

    all_sentences: List[Dict[str, Any]] = []
    for node in structure.iter_sections(doc):
        title_of_node = node.get("title") or ""
        if _kind_of(title_of_node) == "references":
            continue
        for item in _sentence_items(node.get("blocks", [])):
            item["section"] = title_of_node
            item["kind"] = _kind_of(title_of_node)
            all_sentences.append(item)

    card = _paper_card(doc, all_sentences, book, summaries)
    points, kp_stats = _knowledge_points(doc, all_sentences, book)
    coverage = _coverage(card, summaries, outline)

    title = doc_title

    runner.info(f"sections={len(summaries)} kp={len(points)} "
                f"elements={len(coverage['present'])}/"
                f"{len(coverage['required_elements'])}")

    uncertainty: List[Dict[str, Any]] = []
    for field in coverage["missing"]:
        uncertainty.append({
            "item": f"paper_card.{field}",
            "reason": "not reported in the text; left as not_reported rather than inferred",
            "confidence": "high",
        })
    for empty in coverage["empty_sections"]:
        uncertainty.append({
            "item": f"section:{empty}",
            "reason": "heading found but no body sentence could be extracted",
            "confidence": "medium",
        })
    for conflict in kp_stats["conflicts"]:
        uncertainty.append({
            "item": f"knowledge point {conflict['kp_id']}",
            "reason": conflict["reason"],
            "confidence": "medium",
        })
    if doc.multi_column_pages:
        uncertainty.append({
            "item": "reading order",
            "reason": f"multi-column layout on pages {doc.multi_column_pages}; "
                      "section boundaries may shift",
            "confidence": "medium",
        })

    if not uncertainty:
        # An empty uncertainty list reads as "we checked nothing". State the
        # boundary explicitly instead: what this note does not verify.
        uncertainty.append({
            "item": "scope of verification",
            "reason": "all required card elements were located in the text, but "
                      "numbers were transcribed not recomputed, and figure "
                      "contents were not read (only captions and prose)",
            "confidence": "high",
        })

    status = "success"
    if not summaries:
        status = "stuck"
    elif coverage["element_ratio"] < 1.0 or coverage["empty_sections"]:
        status = "partial"

    runner.trace.tool_call(
        "notes.build",
        {"file": doc.name, "sections": len(summaries)},
        f"{len(points)} knowledge points, coverage {len(coverage['present'])}/"
        f"{len(coverage['required_elements'])}",
    )
    runner.note_change(
        f"section-aligned notes for {len(summaries)} sections; "
        f"{len(coverage['missing'])} card fields not reported"
    )

    note_markdown = _note_markdown(title, card, summaries, points, coverage)

    try:
        runner.deliver(
            "notes.md", note_markdown if note_markdown.endswith("\n") else note_markdown + "\n",
            kind="notes",
            description="Section-aligned notes in reading order, each with page and block anchors",
        )
        card_lines = ["# Paper card", ""]
        for key, value in (card or {}).items():
            if isinstance(value, list):
                card_lines.append(f"- **{key}**: " + "；".join(str(v) for v in value))
            elif value not in (None, ""):
                card_lines.append(f"- **{key}**: {value}")
        if len(card_lines) > 2:
            runner.deliver(
                "paper-card.md", "\n".join(card_lines) + "\n",
                kind="card",
                description="Fixed-field paper card so papers in one field can be compared side by side",
            )
    except Exception as exc:
        runner.info(f"deliverables skipped: {exc}")

    return {
        "result": {
            "note_title": title,
            "paper_card": card,
            "section_notes": summaries,
            "knowledge_points": points,
            "index": kp_stats,
            "coverage": coverage,
            "note_markdown": note_markdown,
        },
        "notes": summaries,
        "outline": outline,
        "paper_card": card,
        "knowledge_points": points,
        "evidence": book.to_list(),
        "uncertainty": uncertainty,
        "status": status,
        "materials": materials.describe_materials(docs),
    }
