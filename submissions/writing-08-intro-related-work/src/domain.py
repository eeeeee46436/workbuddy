"""Core logic for 写作08｜引言与相关工作写作.

Audits (and helps draft) the introduction and related-work sections by turning
them into four checkable artefacts:

  * a background chain: domain context -> concrete problem -> constraint
  * related work grouped by comparison dimension, not by chronology
  * a research gap derived from stated limits of the cited work
  * contribution claims, each mapped to the body evidence that supports it

The skill does not invent citations. Missing support is reported as a gap.
"""

from __future__ import annotations

import json

import re
from typing import Any, Dict, List, Optional, Tuple

from common import evidence, materials, structure

_INTRO_HEADING = re.compile(
    r"(introduction|background|引言|前言|绪论)", re.IGNORECASE
)
_RELATED_HEADING = re.compile(
    r"(related\s+work|literature\s+review|prior\s+work|相关工作|研究现状)",
    re.IGNORECASE,
)
_CONTRIB_HEADING = re.compile(
    r"(contribution|our\s+work|本文贡献|主要贡献)", re.IGNORECASE
)

_IMPORTANCE = re.compile(
    r"\b(important|significant|critical|crucial|essential|key challenge|"
    r"has attracted|remains (?:a )?(?:challenge|open)|值得|重要|关键|挑战)\b",
    re.IGNORECASE,
)
_LIMITATION = re.compile(
    r"\b(however|limitation|limited|suffer(?:s)? from|fail(?:s)? to|"
    r"cannot|unable|remains? unclear|remain(?:s)? open|lack(?:s)?|"
    r"largely unknown|few (?:studies|reports?)|not (?:been )?(?:resolved|reported)|"
    r"to be (?:tested|determined)|unclear|unknown|"
    r"但|然而|局限|不足|未能|尚不清楚|仍有待)\b",
    re.IGNORECASE,
)
# Contribution claims are usually enumerated ("First, we design ... Second, we
# characterise ..."), so the verb list must cover more than propose/present.
_CONTRIB = re.compile(
    r"\b(?:first|second|third|fourth|finally|lastly|in this (?:paper|work|study))"
    r"[,\s]+(?:we|this paper|this work)\b|"
    r"\bwe (?:propose|present|introduce|develop|design|show|demonstrate|"
    r"characteri[sz]e|integrate|evaluate|validate|report|establish|derive|"
    r"construct|build|quantify|measure|extend|apply|formulate|implement|"
    r"assess|analyse|analyze|investigate|compare|release|provide)\b|"
    r"this (?:paper|work|study) (?:proposes|presents|introduces|reports|"
    r"describes|addresses)|"
    r"our (?:contribution|contributions|method|approach|work)|"
    r"本文(?:提出|贡献|工作)|(?:主要|本文)贡献",
    re.IGNORECASE,
)
_NOVELTY = re.compile(
    r"\b(first|novel|new|state-of-the-art|unprecedented|首次|新颖|创新)\b",
    re.IGNORECASE,
)
_COMPARE = re.compile(
    r"\b(compared (?:with|to)|outperform(?:s|ed)?|better than|superior to|"
    r"in contrast|unlike|优于|相比|对比)\b",
    re.IGNORECASE,
)
_CITE = re.compile(r"(\[\d+(?:\s*[-,–]\s*\d+)*\]|\(\s*[A-Z][A-Za-z-]+(?:\s+et\s+al\.?)?,?\s*\d{4}[a-z]?\s*\)|\\cite\{[^}]+\})")
_METHOD_HINT = re.compile(
    r"\b(network|model|framework|algorithm|method|approach|architecture|"
    r"solver|transformer|diffusion|graph|kernel|regression|网络|模型|算法|方法)\b",
    re.IGNORECASE,
)
_DATA_HINT = re.compile(
    r"\b(dataset|benchmark|corpus|sample|cohort|数据|数据集|基准)\b", re.IGNORECASE
)
_METRIC_HINT = re.compile(
    r"\b(accuracy|rmse|mae|auc|f1|precision|recall|error|speedup|指标|精度|误差)\b",
    re.IGNORECASE,
)


def _find_section(doc: Any, pattern: re.Pattern) -> Optional[Dict[str, Any]]:
    for group in structure.sections(doc):
        if pattern.search(group["title"]):
            return group
    return None


def _section_sentences(group: Dict[str, Any]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for block in group.get("blocks", []):
        for index, sentence in enumerate(structure.sentences(block.text)):
            out.append({
                "text": sentence,
                "page": block.page,
                "block_id": block.block_id,
                "index": index,
            })
    return out


def _background_chain(sentences: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Tag sentences as context / problem / constraint and keep the chain."""
    chain: List[Dict[str, Any]] = []
    for item in sentences:
        tags: List[str] = []
        if _IMPORTANCE.search(item["text"]):
            tags.append("context_or_importance")
        if _LIMITATION.search(item["text"]):
            tags.append("limitation_or_gap")
        if _COMPARE.search(item["text"]):
            tags.append("comparison")
        if _CONTRIB.search(item["text"]):
            tags.append("contribution")
        if tags:
            chain.append({
                "text": structure.clip(item["text"], 300),
                "page": item["page"],
                "block_id": item["block_id"],
                "tags": tags,
            })
    return chain


def _group_related(sentences: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Bucket related-work sentences by the dimension they actually compare on."""
    dimensions: Dict[str, List[Dict[str, Any]]] = {
        "problem_setting": [], "method": [], "data": [], "metric": [],
        "limitation": [], "uncited": [],
    }
    for item in sentences:
        text = item["text"]
        bucket = None
        if _LIMITATION.search(text):
            bucket = "limitation"
        elif _METRIC_HINT.search(text):
            bucket = "metric"
        elif _DATA_HINT.search(text):
            bucket = "data"
        elif _METHOD_HINT.search(text):
            bucket = "method"
        elif _IMPORTANCE.search(text):
            bucket = "problem_setting"

        if not _CITE.search(text):
            dimensions["uncited"].append({
                "text": structure.clip(text, 260), "page": item["page"],
                "block_id": item["block_id"],
                "reason": "comparative or background statement without a citation",
            })
            continue
        if bucket:
            dimensions[bucket].append({
                "text": structure.clip(text, 260),
                "page": item["page"],
                "block_id": item["block_id"],
                "citations": [c.strip() for c in _CITE.findall(text)],
            })

    return [
        {"dimension": name, "count": len(items), "items": items}
        for name, items in dimensions.items() if items
    ]


def _extract_gaps(sentences: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    gaps: List[Dict[str, Any]] = []
    for item in sentences:
        if not _LIMITATION.search(item["text"]):
            continue
        gaps.append({
            "statement": structure.clip(item["text"], 300),
            "page": item["page"],
            "block_id": item["block_id"],
            "has_citation": bool(_CITE.search(item["text"])),
            "usable_as_gap": bool(_CITE.search(item["text"])),
            "note": "" if _CITE.search(item["text"])
                    else "limitation asserted without citing the work it applies to",
        })
    return gaps


def _extract_contributions(
    doc: Any, intro_sentences: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """Collect contribution claims and look for body support."""
    body_groups = structure.sections(doc)
    body_text = " ".join(
        b.text for g in body_groups for b in g.get("blocks", [])
        if not _INTRO_HEADING.search(g["title"])
    )
    body_metrics = set(_METRIC_HINT.findall(body_text))
    body_compare = len(_COMPARE.findall(body_text))

    contributions: List[Dict[str, Any]] = []
    for item in intro_sentences:
        if not _CONTRIB.search(item["text"]):
            continue
        claimed_metrics = {m for m in _METRIC_HINT.findall(item["text"])}
        supported = bool(claimed_metrics & body_metrics) if claimed_metrics else None
        contributions.append({
            "claim": structure.clip(item["text"], 320),
            "page": item["page"],
            "block_id": item["block_id"],
            "claims_metrics": sorted(claimed_metrics),
            "metrics_found_in_body": sorted(claimed_metrics & body_metrics),
            "has_comparison_in_body": body_compare > 0,
            "supported": supported,
            "novelty_words": sorted(set(w.lower() for w in _NOVELTY.findall(item["text"]))),
        })
    return contributions


def _citation_coverage(group: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    if not group:
        return {"sentences": 0, "cited": 0, "uncited": 0, "density": 0.0}
    sentences = _section_sentences(group)
    cited = sum(1 for s in sentences if _CITE.search(s["text"]))
    return {
        "sentences": len(sentences),
        "cited": cited,
        "uncited": len(sentences) - cited,
        "density": round(cited / max(len(sentences), 1), 3),
    }


# --------------------------------------------------------------------- pipeline

def _render_introduction(background: List[Dict[str, Any]],
                         grouped: List[Dict[str, Any]],
                         gaps: List[Dict[str, Any]],
                         contributions: List[Dict[str, Any]],
                         coverage: Dict[str, Any]) -> str:
    """Assemble a four-part introduction draft from evidenced material.

    Every sentence keeps its page and block, and parts the paper does not supply
    are marked as missing rather than written from general knowledge.
    """
    from common import deliverable as dv

    parts: List[str] = []
    parts.append("# Introduction and related work (draft)")
    parts.append("Built from the manuscript's own statements. Each item carries the page "
                 "and block it came from, so a reviewer can check it before accepting.")

    parts.append("## 1 Background")
    if background:
        for item in background:
            tag = ", ".join(item.get("tags") or []) or "background"
            parts.append(f"- {item.get('text', '').strip()}  \n"
                         f"  `p{item.get('page')}` · `{item.get('block_id')}` · `{tag}`")
    else:
        parts.append("_No background sentence was extracted; the paper may open directly "
                     "with related work, or the introduction heading was not detected._")

    parts.append("## 2 Related work, grouped by comparison dimension")
    if grouped:
        for group in grouped:
            dimension = group.get("dimension") or "unclassified"
            parts.append(f"### {dimension} ({group.get('count', len(group.get('items') or []))} works)")
            for item in group.get("items") or []:
                cites = ", ".join(item.get("citations") or []) or "no citation marker"
                parts.append(f"- {item.get('text', '').strip()}  \n"
                             f"  `p{item.get('page')}` · `{item.get('block_id')}` · {cites}")
    else:
        parts.append("_No related-work sentences were found under a related-work heading._")

    parts.append("## 3 Research gap")
    if gaps:
        for gap in gaps:
            parts.append(f"- {gap.get('statement', '').strip()}  \n"
                         f"  `p{gap.get('page')}` · `{gap.get('block_id')}` · "
                         f"citation: {'yes' if gap.get('has_citation') else 'no'}")
    else:
        parts.append("_No gap statement matched the limitation patterns; this section must be "
                     "written by the author rather than inferred._")

    parts.append("## 4 Contributions")
    if contributions:
        for item in contributions:
            support = item.get("supported")
            verdict = {True: "supported by body", False: "not found in body",
                       None: "not checkable from text"}.get(support, "unknown")
            parts.append(f"- {item.get('claim', '').strip()}  \n"
                         f"  `p{item.get('page')}` · `{item.get('block_id')}` · {verdict}")
    else:
        parts.append("_No contribution sentence was detected._")

    intro = (coverage or {}).get("introduction") or {}
    if intro:
        parts.append("## Citation coverage")
        parts.append(f"- introduction: {intro.get('cited')}/{intro.get('sentences')} sentences "
                     f"carry a citation (density {intro.get('density')})")

    return "\n\n".join(parts) + "\n"


def _agent_draft(runner: Any) -> str:
    """Accept an author/agent-written introduction if one was supplied."""
    import os as _os

    for path in (_os.path.join(runner.work_root, "introduction.md"),
                 _os.path.join(runner.work_root, "output", "introduction.md"),
                 "introduction.md"):
        if _os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    text = fh.read().strip()
            except OSError:
                continue
            if text:
                runner.info(f"using agent draft from {path}")
                return text
    return ""


_SECTION_NAMES = {
    "background": re.compile(r"背景|introduction|background|研究现状", re.I),
    "related_work": re.compile(r"相关工作|related work|文献综述", re.I),
    "research_gap": re.compile(r"空白|缺口|研究空白|research gap|remains open", re.I),
    "contribution": re.compile(r"贡献|本文工作|contribution|we (?:propose|report|present)", re.I),
}


def _verify_draft(draft: str, source: str, gaps: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Check a manuscript, never write it.

    An agent-authored introduction is accepted only if its four parts are present,
    its citations resolve to the supplied material, and it introduces no number
    that is absent from the source. This is verification, not generation.
    """
    from common import deliverable as dv

    checks: List[Dict[str, Any]] = []
    for name, pattern in _SECTION_NAMES.items():
        found = bool(pattern.search(draft))
        checks.append({"item": name, "passed": found,
                       "note": "found" if found else "section not identified"})

    known = set(m.group(0).strip() for m in _CITE.finditer(source or ""))
    used = set(m.group(0).strip() for m in _CITE.finditer(draft))
    unresolved = sorted(used - known)
    checks.append({"item": "citation_resolution",
                   "passed": not unresolved,
                   "note": ("all markers found in source" if not unresolved else
                            "unresolved markers: " + ", ".join(unresolved[:8]))})

    src_numbers = set(re.findall(r"\d+(?:\.\d+)?", source or ""))
    draft_numbers = set(re.findall(r"\d+(?:\.\d+)?", draft))
    invented = sorted(n for n in draft_numbers - src_numbers
                      if not (n.isdigit() and len(n) == 1 and int(n) <= 9))
    checks.append({"item": "number_fidelity",
                   "passed": not invented,
                   "note": ("no new numbers" if not invented else
                            "numbers absent from source: " + ", ".join(invented[:10]))})

    gap_tokens = [g.get("statement", "")[:24] for g in gaps if g.get("statement")]
    gap_hit = any(t and t in draft for t in gap_tokens)
    checks.append({"item": "gap_from_evidence",
                   "passed": gap_hit,
                   "note": ("gap statement traceable to source" if gap_hit else
                            "no extracted gap statement appears in the draft")})

    passed = sum(1 for c in checks if c["passed"])
    return {"checks": checks, "passed": passed, "total": len(checks),
            "verdict": "complete" if passed == len(checks) else "needs_revision"}


def _render_verification(verification: Dict[str, Any]) -> str:
    from common import deliverable as dv

    rows = [[c["item"], "PASS" if c["passed"] else "REVIEW", c["note"]]
            for c in verification["checks"]]
    table = dv.table_to_markdown(["检查项", "结果", "说明"], rows,
                                 f"{verification['passed']}/{verification['total']} checks passed")
    return "# Draft verification\n\n" + table + "\n"


def _render_brief(meta: Dict[str, Any], title: str) -> str:
    """Evidence bank for the writing agent. Not an answer and not a deliverable."""
    from common import deliverable as dv

    lines = [f"# Writing brief: {title}", "",
             "This file is INPUT for the writing agent. Write the introduction yourself "
             "from these evidenced statements, save it as /app/work/introduction.md, "
             "then rerun with PHASE=finalize for verification.", ""]

    lines += ["## Background and motivation", ""]
    for item in meta.get("background_chain") or []:
        lines.append(f"- {item.get('text')} (`p{item.get('page')}`, `{item.get('block_id')}`)")

    lines += ["", "## Related work by comparison dimension", ""]
    for group in meta.get("related_work") or []:
        lines.append(f"### {group.get('dimension')}")
        for item in group.get("items") or []:
            cites = ", ".join(item.get("citations") or [])
            lines.append(f"- {item.get('text')} (`p{item.get('page')}`) {cites}")

    lines += ["", "## Research gaps (must be derived from cited work)", ""]
    for gap in meta.get("research_gaps") or []:
        lines.append(f"- {gap.get('statement')} (`p{gap.get('page')}`)")

    lines += ["", "## Contribution claims (check against the body)", ""]
    for item in meta.get("contributions") or []:
        lines.append(f"- {item.get('claim')} (`p{item.get('page')}`)")

    coverage = meta.get("citation_coverage") or {}
    if coverage:
        lines += ["", "## Citation coverage", "", json.dumps(coverage, ensure_ascii=False)]
    return "\n".join(lines) + "\n"


def run(case: Dict[str, Any], runner: Any) -> Dict[str, Any]:
    docs = materials.load_materials(case, runner.task_text)
    if not docs:
        return {
            "result": None, "status": "stuck", "evidence": [],
            "uncertainty": [{"item": "input material", "confidence": "high",
                             "reason": "no supported document found"}],
        }

    doc = materials.primary_document(docs) or docs[0]
    runner.info(f"auditing introduction/related work in {doc.name}")

    intro = _find_section(doc, _INTRO_HEADING)
    related = _find_section(doc, _RELATED_HEADING)
    contrib_section = _find_section(doc, _CONTRIB_HEADING)

    intro_sentences = _section_sentences(intro) if intro else []
    related_sentences = _section_sentences(related) if related else []
    if not related_sentences and contrib_section:
        related_sentences = _section_sentences(contrib_section)

    runner.info(f"intro sentences={len(intro_sentences)} "
                f"related sentences={len(related_sentences)}")

    background = _background_chain(intro_sentences)
    grouped = _group_related(related_sentences or intro_sentences)
    gaps = _extract_gaps((related_sentences or []) + intro_sentences)
    contributions = _extract_contributions(doc, intro_sentences)

    coverage = {
        "introduction": _citation_coverage(intro),
        "related_work": _citation_coverage(related),
    }

    book = evidence.EvidenceBook()
    for item in (intro_sentences + related_sentences)[:300]:
        book.add_text(doc.name, item["text"][:300], page=item["page"],
                      block_id=item["block_id"], kind="sentence")

    uncertainty: List[Dict[str, Any]] = []
    if not intro:
        uncertainty.append({
            "item": "introduction section",
            "reason": "no introduction/background heading detected",
            "confidence": "medium",
        })
    if not related:
        uncertainty.append({
            "item": "related work section",
            "reason": "no related-work heading detected; intro sentences were used instead",
            "confidence": "medium",
        })
    weak_gaps = [g for g in gaps if not g["has_citation"]]
    if weak_gaps:
        uncertainty.append({
            "item": "research gap",
            "reason": f"{len(weak_gaps)} limitation statements do not cite the work they criticise",
            "confidence": "medium",
        })
    unsupported = [c for c in contributions if c["supported"] is False]
    if unsupported:
        uncertainty.append({
            "item": "contributions",
            "reason": f"{len(unsupported)} contribution claims mention metrics absent from the body",
            "confidence": "high",
        })
    for bucket in grouped:
        if bucket["dimension"] == "uncited" and bucket["count"]:
            uncertainty.append({
                "item": "uncited comparative claims",
                "reason": f"{bucket['count']} statements compare or assert without a citation",
                "confidence": "medium",
            })
            break

    status = "success" if (intro or related) and contributions else (
        "partial" if (intro or related) else "stuck"
    )

    runner.trace.tool_call(
        "intro.audit",
        {"intro": bool(intro), "related": bool(related)},
        f"{len(background)} background items, {len(gaps)} gaps, "
        f"{len(contributions)} contributions",
    )
    runner.note_change(
        f"grouped related work into {len(grouped)} dimensions; "
        f"citation density intro={coverage['introduction']['density']}"
    )

    draft_verification: Dict[str, Any] = {}
    try:
        meta = {
            "background_chain": background,
            "related_work": grouped,
            "research_gaps": gaps,
            "contributions": contributions,
            "citation_coverage": coverage,
        }
        runner.deliver(
            "brief.md",
            _render_brief(meta, doc.name),
            kind="brief",
            description="Evidence bank for the writing agent; explicitly not a finished answer",
        )
        draft = _agent_draft(runner)
        if draft:
            # The agent's own prose is the deliverable. Copy it verbatim rather
            # than editing it: verification happens separately.
            runner.deliver(
                "introduction.md", draft if draft.endswith("\n") else draft + "\n",
                kind="manuscript",
                description="Agent-authored introduction, accepted verbatim",
            )
            draft_verification = _verify_draft(draft, doc.full_text(), gaps)
            runner.deliver(
                "verification.md", _render_verification(draft_verification),
                kind="audit",
                description="Section, citation and number checks on the agent's draft",
            )
            runner.info(f"draft verification: {draft_verification['verdict']}")
    except Exception as exc:
        runner.info(f"deliverables skipped: {exc}")

    return {
        "result": {
            "sections_found": {
                "introduction": bool(intro),
                "related_work": bool(related),
                "contributions": bool(contrib_section),
            },
            "background_chain": background,
            "related_work": grouped,
            "research_gaps": gaps,
            "contributions": contributions,
            "citation_coverage": coverage,
            "draft_verification": draft_verification,
            "outline": structure.section_outline(doc),
        },
        "outline": structure.section_outline(doc),
        "notes": {
            "background": background,
            "gaps": gaps,
            "contributions": contributions,
        },
        "evidence": book.to_list(),
        "uncertainty": uncertainty,
        "status": status,
        "materials": materials.describe_materials(docs),
    }
