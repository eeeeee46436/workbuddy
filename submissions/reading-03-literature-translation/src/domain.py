"""Core logic for 阅读03｜文献翻译.

Two stages, both driven by the same script:

  1. **Prepare** (default): split the source into sentence-grouped segments,
     build a term base from the document, and emit a translation worklist.
     Nothing is invented: `target_text` stays empty until a translator fills it.
  2. **Verify** (when translations are available): align source and target
     segment by segment, then check numbers, units, formulas, figure/table
     references and citation markers for one-to-one correspondence.

Translations are read from `work/translations.json` (a mapping of
`segment_id -> target_text`) or from the case's own `translations` field.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from common import evidence, materials, structure

# ------------------------------------------------------------------- term rules

_ABBREVIATION = re.compile(r"\b([A-Z][A-Za-z]{1,9}(?:-[A-Z][A-Za-z]{1,9})?)\b")
_ACRONYM_PAREN = re.compile(r"([A-Za-z][A-Za-z\s-]{2,60}?)\s*\(([A-Z]{2,10})\)")
_NOUN_PHRASE = re.compile(
    r"\b([a-z][a-z-]{2,}(?:\s+[a-z][a-z-]{2,}){1,3})\b"
)
_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "were", "was", "are",
    "has", "have", "been", "which", "these", "those", "their", "there", "than",
    "into", "such", "using", "used", "based", "also", "more", "most", "can",
    "may", "not", "but", "our", "its", "each", "other", "between", "within",
    "when", "where", "while", "after", "before", "during", "under", "over",
}

# Elements that must survive translation unchanged.
_NUMBER = re.compile(r"(?<![\w.])(\d+(?:[.,]\d+)?(?:\s*[×x]\s*10\^?-?\d+)?)")
_UNIT = re.compile(
    r"\b(nm|µm|um|mm|cm|m|km|nM|µM|uM|mM|M|nL|µL|uL|mL|L|ng|µg|ug|mg|g|kg|"
    r"ms|s|min|h|Hz|kHz|MHz|GHz|K|°C|Pa|kPa|MPa|GPa|eV|keV|MeV|V|mV|A|mA|"
    r"W|mW|kW|J|kJ|mol|mmol|wt%|at%|vol%|ppm|ppb)\b"
)
_CITATION = re.compile(r"(\[\d+(?:\s*[-,–]\s*\d+)*\]|\(\s*[A-Z][A-Za-z-]+(?:\s+et\s+al\.?)?,?\s*\d{4}[a-z]?\s*\)|\\cite\{[^}]+\})")
_FIGREF = re.compile(r"\b(Fig(?:ure|\.)?\s*\d+[A-Za-z]?|Tab(?:le|\.)?\s*\d+[A-Za-z]?|Eq(?:uation|\.)?\s*\(?\d+\)?|图\s*\d+|表\s*\d+|式\s*\(?\d+\)?)")
_FORMULA = re.compile(r"(\$[^$]+\$|\\\(.+?\\\)|\^\{?-?\w|\_\{?\w)")
_NEGATION = re.compile(r"\b(not|no|never|none|cannot|can't|doesn't|don't|without|except|only|merely)\b|(不|未|无|非|没有|仅|只)", re.IGNORECASE)
_HEDGE = re.compile(r"\b(may|might|could|suggest|indicate|appear|likely|possibly|approximately|about|around|~)\b|(可能|或许|似乎|大约|约)", re.IGNORECASE)


def _segment_id(index: int, page: int) -> str:
    return f"s{index:03d}-p{page}"


def _split_segments(doc: Any, max_chars: int = 700) -> List[Dict[str, Any]]:
    """Group sentences into segments that respect section and page boundaries."""
    segments: List[Dict[str, Any]] = []
    counter = 0
    for group in structure.sections(doc):
        if group["title"] == "__preamble__" and not group["blocks"]:
            continue
        buffer: List[str] = []
        buffer_meta: Optional[Dict[str, Any]] = None
        length = 0

        def flush() -> None:
            nonlocal counter, buffer, buffer_meta, length
            if not buffer or buffer_meta is None:
                buffer, buffer_meta, length = [], None, 0
                return
            counter += 1
            segments.append({
                "segment_id": _segment_id(counter, buffer_meta["page"]),
                "section": group["title"],
                "page": buffer_meta["page"],
                "block_id": buffer_meta["block_id"],
                "source_text": " ".join(buffer).strip(),
                "target_text": "",
                "status": "pending",
            })
            buffer, buffer_meta, length = [], None, 0

        for block in group["blocks"]:
            for sentence in structure.sentences(block.text):
                if not sentence:
                    continue
                if buffer and length + len(sentence) > max_chars:
                    flush()
                if buffer_meta is None:
                    buffer_meta = {"page": block.page, "block_id": block.block_id}
                buffer.append(sentence)
                length += len(sentence)
        flush()
    return segments


def _build_glossary(segments: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Extract candidate terms with frequency, acronym pairs and first location."""
    counts: Dict[str, Dict[str, Any]] = {}

    def bump(term: str, page: int, kind: str) -> None:
        key = term.strip()
        if not key or len(key) < 2:
            return
        entry = counts.setdefault(key, {"term": key, "count": 0, "kind": kind,
                                        "first_page": page, "target": ""})
        entry["count"] += 1
        if page < entry["first_page"]:
            entry["first_page"] = page

    joined = "\n".join(s["source_text"] for s in segments)
    page_hint = {s["source_text"]: s["page"] for s in segments}

    for match in _ACRONYM_PAREN.finditer(joined):
        phrase, acronym = match.group(1).strip(), match.group(2)
        bump(acronym, 1, "acronym")
        if len(phrase.split()) <= 6:
            bump(phrase.lower(), 1, "expansion")

    for match in _ABBREVIATION.finditer(joined):
        token = match.group(1)
        if token.lower() in _STOPWORDS:
            continue
        if len(token) >= 4 or token.isupper():
            bump(token, 1, "capitalized")

    for segment in segments:
        for match in _NOUN_PHRASE.finditer(segment["source_text"]):
            phrase = match.group(1).strip()
            words = phrase.split()
            if not words or any(w in _STOPWORDS for w in words):
                continue
            if len(phrase) < 6:
                continue
            bump(phrase, segment["page"], "phrase")

    terms = [e for e in counts.values() if e["count"] >= 2 or e["kind"] in ("acronym", "capitalized")]
    terms.sort(key=lambda e: (-e["count"], e["term"].lower()))
    return terms[:80]


def _read_translations(case: Dict[str, Any], runner: Any) -> Dict[str, str]:
    """Accept translations from the case itself or from work/translations.json."""
    candidates: List[Dict[str, Any]] = []

    for key in ("translations", "translation", "target_texts", "targets"):
        value = case.get(key)
        if isinstance(value, dict):
            candidates.append(value)
        elif isinstance(value, list):
            mapped = {}
            for item in value:
                if isinstance(item, dict) and item.get("segment_id"):
                    mapped[str(item["segment_id"])] = str(item.get("target_text", ""))
            candidates.append(mapped)

    for path in (
        os.path.join(runner.work_root, "translations.json"),
        os.path.join(runner.work_root, "output", "translations.json"),
        "translations.json",
    ):
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    candidates.append(data)
                    runner.info(f"loaded translations from {path}")
            except Exception as exc:
                runner.info(f"failed to read {path}: {exc}")

    merged: Dict[str, str] = {}
    for mapping in candidates:
        for key, value in mapping.items():
            if isinstance(value, str) and value.strip():
                merged[str(key)] = value.strip()
    return merged


def _elements(text: str) -> Dict[str, List[str]]:
    return {
        "numbers": _NUMBER.findall(text or ""),
        "units": _UNIT.findall(text or ""),
        "citations": [c.strip() for c in _CITATION.findall(text or "")],
        "refs": [r.strip() for r in _FIGREF.findall(text or "")],
        "formulas": [f.strip() for f in _FORMULA.findall(text or "")],
        "negations": len(_NEGATION.findall(text or "")),
        "hedges": len(_HEDGE.findall(text or "")),
    }


def _verify(segments: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], Dict[str, int]]:
    """Check source/target correspondence element by element."""
    issues: List[Dict[str, Any]] = []
    verification: List[Dict[str, Any]] = []
    totals = {"checked": 0, "passed": 0, "failed": 0}

    for segment in segments:
        target = (segment.get("target_text") or "").strip()
        if not target:
            continue
        totals["checked"] += 1
        src = _elements(segment["source_text"])
        tgt = _elements(target)
        problems: List[str] = []

        for name in ("numbers", "units", "citations", "refs"):
            missing = _multiset_diff(src[name], tgt[name])
            if missing:
                problems.append(f"{name} missing: {missing[:6]}")

        if src["negations"] != tgt["negations"]:
            problems.append(
                f"negation count {src['negations']} -> {tgt['negations']}"
            )
        if src["hedges"] and not tgt["hedges"]:
            problems.append("hedging weakened or removed")
        if src["formulas"] and not tgt["formulas"]:
            problems.append("formula symbols dropped")

        ratio = len(target) / max(len(segment["source_text"]), 1)
        if ratio < 0.25 or ratio > 4.0:
            problems.append(f"length ratio outlier ({ratio:.2f})")

        record = {
            "segment_id": segment["segment_id"],
            "page": segment["page"],
            "ok": not problems,
            "issues": problems,
        }
        verification.append(record)

        if problems:
            totals["failed"] += 1
            issues.append({
                "segment_id": segment["segment_id"],
                "page": segment["page"],
                "source_excerpt": structure.clip(segment["source_text"], 160),
                "target_excerpt": structure.clip(target, 160),
                "issues": problems,
            })
        else:
            totals["passed"] += 1
    return issues, verification, totals


def _multiset_diff(source: List[str], target: List[str]) -> List[str]:
    remaining = list(target)
    missing: List[str] = []
    for item in source:
        if item in remaining:
            remaining.remove(item)
        else:
            missing.append(item)
    return missing


# --------------------------------------------------------------------- pipeline

def _render_bilingual(segments: List[Dict[str, Any]], issues: List[Dict[str, Any]],
                      target_lang: str) -> str:
    """Paragraph-level bilingual table: source, target, page, check status."""
    from common import deliverable as dv

    failed = {issue.get("segment_id") for issue in issues}
    parts: List[str] = []
    for segment in segments:
        translated = bool((segment.get("target_text") or "").strip())
        if not translated:
            status = "未翻译"
        elif segment["segment_id"] in failed:
            status = "需人工确认"
        else:
            status = "已通过"
        head = (f"### {segment['segment_id']} · p{segment.get('page')} · "
                f"{segment.get('section') or 'body'}")
        block = [head, ""]
        block.append("**原文**\n\n" + (segment.get("source_text") or "").strip())
        target = (segment.get("target_text") or "").strip()
        block.append("**译文**\n\n" + (target if target else "_（未翻译）_"))
        block.append(f"`{status}` · `block {segment.get('block_id')}`")
        parts.append("\n\n".join(block))
    header = f"# Bilingual alignment ({target_lang})\n\n" \
             "Each segment keeps its source page and block so a reviewer can check " \
             "the translation against the original."
    return header + "\n\n" + "\n\n".join(parts) + "\n"


def _render_glossary(glossary: List[Dict[str, Any]]) -> str:
    from common import deliverable as dv

    rows = [[item.get("term", ""), item.get("kind", ""), item.get("target", "") or "（待定）",
             str(item.get("count", "")), str(item.get("first_page", ""))]
            for item in glossary]
    table = dv.table_to_markdown(
        ["术语", "类型", "译名", "出现次数", "首现页"], rows,
        "术语表：全篇锁定同一译名，未定译名的条目留空并计入不确定性")
    return "# Glossary\n\n" + table + "\n"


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
    runner.info(f"source={doc.name} backend={doc.backend}")

    source_lang = structure.language_of(doc.full_text())
    target_lang = str(
        case.get("target_language")
        or (case.get("options") or {}).get("target_language")
        or ("en" if source_lang == "zh" else "zh")
    )
    runner.info(f"language {source_lang} -> {target_lang}")

    segments = _split_segments(doc)
    glossary = _build_glossary(segments)
    translations = _read_translations(case, runner)
    phase = os.environ.get("PHASE", "").strip().lower()

    # The deliverable is a translation, and no fixed case will ship one ready
    # made. Publish an explicit worklist so the calling agent has something to
    # translate into, and record where to put it.
    worklist_path = os.path.join(runner.out_root, "segments.json")
    try:
        with open(worklist_path, "w", encoding="utf-8") as fh:
            json.dump({
                "schema": "translation-worklist/v1",
                "source": doc.name,
                "source_language": source_lang,
                "target_language": target_lang,
                "instructions": (
                    "Translate every segment's source_text into target_language, "
                    "keeping glossary terms fixed. Write a JSON object mapping "
                    "segment_id to target_text at /app/work/translations.json, then "
                    "rerun the entrypoint with PHASE=finalize to verify and publish."
                ),
                "glossary": glossary,
                "segments": [
                    {key: segment[key] for key in
                     ("segment_id", "page", "block_id", "section", "source_text")}
                    for segment in segments
                ],
            }, fh, ensure_ascii=False, indent=2)
        runner.info(f"worklist -> {worklist_path} ({len(segments)} segments)")
    except OSError as exc:
        runner.info(f"could not write worklist: {exc}")

    if translations:
        filled = 0
        for segment in segments:
            value = translations.get(segment["segment_id"]) or translations.get(str(segment["block_id"]))
            if value:
                segment["target_text"] = value
                segment["status"] = "translated"
                filled += 1
        runner.info(f"applied {filled}/{len(segments)} translations")
    else:
        runner.info("no translations supplied; emitting the worklist only")

    issues, verification, totals = _verify(segments)
    alignment = [
        {
            "segment_id": s["segment_id"],
            "section": s["section"],
            "page": s["page"],
            "block_id": s["block_id"],
            "source_text": s["source_text"],
            "target_text": s["target_text"],
            "status": s["status"],
        }
        for s in segments
    ]

    book = evidence.EvidenceBook()
    for segment in segments[:400]:
        book.add_text(doc.name, segment["source_text"][:300], page=segment["page"],
                      section=segment["section"], block_id=segment["block_id"],
                      kind="segment", confidence="high")

    uncertainty: List[Dict[str, Any]] = []
    if not translations:
        uncertainty.append({
            "item": "target_text",
            "reason": "no translations supplied; the worklist is ready but untranslated",
            "confidence": "high",
            "next_step": "translate each segment, write work/translations.json, rerun",
        })
    for issue in issues[:40]:
        uncertainty.append({
            "item": f"verification:{issue['segment_id']}",
            "reason": "; ".join(issue["issues"]),
            "page": issue["page"],
            "confidence": "medium",
        })
    undefined_terms = [t["term"] for t in glossary if not t.get("target")]
    if undefined_terms:
        uncertainty.append({
            "item": "glossary",
            "reason": f"{len(undefined_terms)} terms have no locked target yet",
            "confidence": "medium",
        })

    status = "partial"
    if segments and totals["checked"] == len(segments) and totals["failed"] == 0:
        status = "success"
    elif not segments:
        status = "stuck"
    if phase == "finalize" and not translations:
        # Refuse to publish an empty translation as if it were a finished job.
        status = "stuck"
        uncertainty.append({
            "item": "translations",
            "reason": "PHASE=finalize was requested but no translations were found; "
                      "expected /app/work/translations.json mapping segment_id to target_text",
            "confidence": "high",
        })

    runner.trace.tool_call(
        "translation.prepare",
        {"segments": len(segments), "target_language": target_lang},
        f"{len(segments)} segments, {len(glossary)} terms, {totals['checked']} verified",
    )
    runner.note_change(
        f"segmented {len(segments)} units from {doc.name}; glossary size {len(glossary)}"
    )

    try:
        runner.deliver(
            "bilingual.md",
            _render_bilingual(segments, issues, target_lang),
            kind="bilingual",
            description="Paragraph-level source/target alignment with page, block and check status",
        )
        runner.deliver(
            "glossary.md",
            _render_glossary(glossary),
            kind="glossary",
            description="Locked terminology with first occurrence page",
        )
    except Exception as exc:
        runner.info(f"deliverables skipped: {exc}")

    return {
        "result": {
            "source_language": source_lang,
            "target_language": target_lang,
            "segment_count": len(segments),
            "translated_count": totals["checked"],
            "next_step": (
                None if translations else
                "translate /app/output/segments.json into target_language, write "
                "/app/work/translations.json, then rerun with PHASE=finalize"
            ),
            "verification": {
                "checked": totals["checked"],
                "passed": totals["passed"],
                "failed": totals["failed"],
                "issues": issues,
            },
            "glossary": glossary,
            "alignment": alignment,
        },
        "translation": [{"segment_id": s["segment_id"],
                         "source_text": s["source_text"],
                         "target_text": s["target_text"],
                         "page": s["page"],
                         "section": s["section"]} for s in segments],
        "translations": alignment,
        "alignment": alignment,
        "glossary": glossary,
        "evidence": book.to_list(),
        "uncertainty": uncertainty,
        "status": status,
        "materials": materials.describe_materials(docs),
    }
