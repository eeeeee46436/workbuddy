"""Core logic for 写作04｜参考文献与引用管理.

Covers the operations a citation manager actually needs to be trusted:

  * parse in-text citation markers (`[3]`, `(Lee et al., 2020)`, `\\cite{key}`)
  * parse bibliography entries from a numbered list or a .bib file
  * cross-check the two directions (cited-but-missing, listed-but-uncited)
  * detect numbering gaps/duplicates and duplicate entries by DOI/title fingerprint
  * verify entry plausibility from field self-consistency and DOI syntax
  * convert one entry into GB/T 7714—2015 or APA 7 shape

No network access is assumed: authenticity checks are structural and every
verdict carries a confidence, never a bare "valid".
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from common import evidence, materials, structure

# ---------------------------------------------------------------- parse patterns

_BRACKET_CITE = re.compile(r"\[(\d+(?:\s*[-,–]\s*\d+)*)\]")
_AUTHOR_YEAR = re.compile(
    r"\(([A-Z][A-Za-z-]+)(?:\s+et\s+al\.?)?(?:,|\s)\s*(\d{4})[a-z]?\)"
)
_LATEX_CITE = re.compile(r"\\cite[a-z]*\{([^}]+)\}")
_NUMBERED_ENTRY = re.compile(r"^\s*\[(\d+)\]\s*(.+)$")
_PLAIN_NUMBERED = re.compile(r"^\s*(\d+)\.\s+([A-Z].+)$")
_BIB_ENTRY = re.compile(r"@(\w+)\s*\{\s*([^,]+)\s*,(.*?)\n\}", re.S)
_BIB_FIELD = re.compile(r"(\w+)\s*=\s*[{\"](.+?)[}\"]\s*,?\s*\n", re.S)

_DOI = re.compile(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+")
_YEAR = re.compile(r"\b(19|20)\d{2}\b")
_PAGES = re.compile(r"\b(\d+)\s*[-–—]\s*(\d+)\b")

_STYLE_HINTS = {
    "gb_t_7714": re.compile(r"\[J\]|\[M\]|\[C\]|\[D\]|\[EB/OL\]"),
    "ieee": re.compile(r"^\s*\[\d+\]"),
    "apa": re.compile(r"\(\d{4}\)\."),
}

_REQUIRED_JOURNAL_FIELDS = ("author", "title", "journal", "year")


def _expand_bracket(group: str) -> List[str]:
    """Expand `1-3,5` into individual citation numbers."""
    numbers: List[str] = []
    for part in re.split(r"\s*,\s*", group):
        if re.match(r"^\d+\s*[-–]\s*\d+$", part):
            start, end = re.split(r"[-–]", part)
            lo, hi = int(start), int(end)
            if 0 < hi - lo <= 60:
                numbers.extend(str(n) for n in range(lo, hi + 1))
            else:
                numbers.extend([start.strip(), end.strip()])
        elif part.strip().isdigit():
            numbers.append(part.strip())
    return numbers


def _parse_entries(doc: Any, case: Dict[str, Any], runner: Any) -> Tuple[List[Dict[str, Any]], str]:
    """Parse bibliography entries; returns (entries, detected_style)."""
    entries: List[Dict[str, Any]] = []
    style = "unknown"

    # Prefer a .bib file when the case ships one.
    for path in materials.material_paths(case, runner.task_text):
        if path.lower().endswith(".bib"):
            parsed = _parse_bib_file(path, runner)
            if parsed:
                entries.extend(parsed)
                style = "bibtex"
                break

    if entries:
        return entries, style

    in_refs = False
    for page_no, page_blocks in enumerate(doc.pages, start=1):
        for block in page_blocks:
            text = block.text.strip()
            if not text:
                continue
            head = structure.plain(text)
            if re.match(r"^(references|bibliography|参考文献)\s*$", head, re.IGNORECASE):
                in_refs = True
                continue
            if not in_refs:
                continue
            if re.match(r"^(appendix|supplementary|附录)\b", head, re.IGNORECASE):
                in_refs = False
                continue

            for line in text.splitlines():
                line = line.strip()
                if len(line) < 10:
                    continue
                numbered = _NUMBERED_ENTRY.match(line)
                plain_num = _PLAIN_NUMBERED.match(line)
                if numbered:
                    entries.append(_entry_from_text(
                        len(entries) + 1, numbered.group(2), page_no,
                        block_id=block.block_id, declared_index=int(numbered.group(1)),
                    ))
                elif plain_num:
                    entries.append(_entry_from_text(
                        len(entries) + 1, plain_num.group(2), page_no,
                        block_id=block.block_id, declared_index=int(plain_num.group(1)),
                    ))
                elif _DOI.search(line) or _YEAR.search(line):
                    entries.append(_entry_from_text(
                        len(entries) + 1, line, page_no, block_id=block.block_id,
                    ))

    for name, pattern in _STYLE_HINTS.items():
        if entries and any(pattern.search(e["raw"]) for e in entries[:5]):
            style = name
            break

    return entries, style


def _parse_bib_file(path: str, runner: Any) -> List[Dict[str, Any]]:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except Exception as exc:
        runner.info(f"cannot read bib file {path}: {exc}")
        return []

    entries: List[Dict[str, Any]] = []
    for match in _BIB_ENTRY.finditer(text + "\n"):
        kind = match.group(1).lower()
        key = match.group(2).strip()
        body = match.group(3)
        fields = {m.group(1).lower(): m.group(2).strip()
                  for m in _BIB_FIELD.finditer(body + "\n")}
        entries.append({
            "index": len(entries) + 1,
            "declared_index": None,
            "key": key,
            "type": kind,
            "raw": match.group(0)[:600],
            "authors": fields.get("author", ""),
            "title": fields.get("title", ""),
            "journal": fields.get("journal") or fields.get("booktitle", ""),
            "year": fields.get("year", ""),
            "volume": fields.get("volume", ""),
            "pages": fields.get("pages", ""),
            "doi": (fields.get("doi", "") or "").strip(),
            "page": None,
            "block_id": None,
            "fields": fields,
        })
    return entries


def _entry_from_text(
    index: int,
    text: str,
    page: int,
    block_id: Optional[str] = None,
    declared_index: Optional[int] = None,
) -> Dict[str, Any]:
    doi_match = _DOI.search(text)
    doi = doi_match.group(0) if doi_match else ""
    # Strip the DOI before looking for years and page ranges: a DOI such as
    # 10.1038/s41586-020-1234-5 otherwise yields a bogus "020-1234" page range.
    body = _DOI.sub(" ", text)
    year_match = _YEAR.search(body)
    pages_match = re.search(r"(?:^|[:,]\s*)(\d{1,5})\s*[-–—]\s*(\d{1,5})(?:\s*$|[.,;])", body)
    return {
        "index": index,
        "declared_index": declared_index,
        "key": None,
        "type": "unknown",
        "raw": structure.clip(text, 600),
        "authors": body.split(".")[0][:200],
        "title": _guess_title(body),
        "journal": _guess_journal(body),
        "year": year_match.group(0) if year_match else "",
        "volume": _guess_volume(body),
        "pages": f"{pages_match.group(1)}-{pages_match.group(2)}" if pages_match else "",
        "doi": doi,
        "page": page,
        "block_id": block_id,
        "fields": {},
    }


_JOURNAL_HINT = re.compile(
    r"(Nature|Science|Cell|Journal|Proceedings|Conference|Transactions|"
    r"Communications|Letters|Reviews|Physics|Chemistry|Materials|Energy|"
    r"Biolog|Medicine|IEEE|ACM|ACS|RSC|PLOS|arXiv)",
    re.IGNORECASE,
)


def _guess_title(text: str) -> str:
    parts = [p.strip() for p in re.split(r"\.\s+", text) if p.strip()]
    for part in parts[1:4]:
        if 15 <= len(part) <= 220 and not re.match(r"^(doi|https?):", part, re.I):
            return part
    return parts[0] if parts else ""


def _guess_journal(text: str) -> str:
    match = re.search(r"\[J\]\.?\s*([^,]+)", text)
    if match:
        return match.group(1).strip()

    parts = [p.strip() for p in re.split(r"\.\s+|,\s+", text) if p.strip()]
    for part in parts:
        if len(part) <= 90 and _JOURNAL_HINT.search(part):
            # Trim a trailing year from the venue fragment.
            return re.sub(r"\s+(19|20)\d{2}.*$", "", part).strip()
    return ""


def _guess_volume(text: str) -> str:
    match = re.search(r"\b(\d{1,4})\s*(?:\(\s*(\d{1,3})\s*\))?\s*[:,]\s*\d{1,5}\s*[-–—]", text)
    if not match:
        return ""
    volume = match.group(1)
    issue = match.group(2)
    return f"{volume}({issue})" if issue else volume


# --------------------------------------------------------------- citation sweep

def _in_text_citations(doc: Any) -> List[Dict[str, Any]]:
    """Collect citation markers with their location."""
    found: List[Dict[str, Any]] = []
    for page_no, page_blocks in enumerate(doc.pages, start=1):
        for block in page_blocks:
            if block.kind == "header_footer":
                continue
            text = block.text
            for match in _BRACKET_CITE.finditer(text):
                for number in _expand_bracket(match.group(1)):
                    found.append({
                        "marker": f"[{number}]",
                        "kind": "numeric",
                        "number": int(number) if number.isdigit() else None,
                        "page": page_no,
                        "block_id": block.block_id,
                        "context": structure.clip(
                            text[max(0, match.start() - 60): match.end() + 60], 180
                        ),
                    })
            for match in _AUTHOR_YEAR.finditer(text):
                found.append({
                    "marker": match.group(0),
                    "kind": "author_year",
                    "author": match.group(1),
                    "year": match.group(2),
                    "page": page_no,
                    "block_id": block.block_id,
                    "context": structure.clip(
                        text[max(0, match.start() - 60): match.end() + 60], 180
                    ),
                })
            for match in _LATEX_CITE.finditer(text):
                for key in re.split(r"\s*,\s*", match.group(1)):
                    if key.strip():
                        found.append({
                            "marker": f"\\cite{{{key.strip()}}}",
                            "kind": "bibkey",
                            "key": key.strip(),
                            "page": page_no,
                            "block_id": block.block_id,
                            "context": structure.clip(
                                text[max(0, match.start() - 60): match.end() + 60], 180
                            ),
                        })
    return found


def _fingerprint(entry: Dict[str, Any]) -> str:
    if entry.get("doi"):
        return "doi:" + entry["doi"].lower()
    title = re.sub(r"[^a-z0-9]", "", (entry.get("title") or "").lower())
    year = entry.get("year") or ""
    return f"title:{title[:60]}|{year}"


def _duplicates(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    buckets: Dict[str, List[Dict[str, Any]]] = {}
    for entry in entries:
        buckets.setdefault(_fingerprint(entry), []).append(entry)

    groups: List[Dict[str, Any]] = []
    for key, items in buckets.items():
        if len(items) < 2:
            continue
        groups.append({
            "criterion": "doi" if key.startswith("doi:") else "title+year",
            "key": key,
            "entries": [
                {"index": e["index"], "title": e["title"][:120],
                 "year": e["year"], "doi": e["doi"]}
                for e in items
            ],
            "confidence": "high" if key.startswith("doi:") else "medium",
        })
    return groups


def _numbering_issues(entries: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    declared = [e["declared_index"] for e in entries if e.get("declared_index")]
    issues: List[Dict[str, Any]] = []
    if not declared:
        return issues

    seen = set()
    for number in declared:
        if number in seen:
            issues.append({"type": "duplicate_number", "number": number,
                           "reason": "same bibliography number used twice"})
        seen.add(number)

    expected = set(range(1, max(declared) + 1))
    missing = sorted(expected - seen)
    if missing:
        issues.append({
            "type": "gap",
            "numbers": missing[:30],
            "reason": "bibliography numbering is not continuous",
        })
    return issues


def _verify_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Structural plausibility, not truth: every verdict carries confidence."""
    problems: List[str] = []
    if not entry.get("authors"):
        problems.append("missing authors")
    if not entry.get("title"):
        problems.append("missing title")
    if not entry.get("year"):
        problems.append("missing year")
    year = entry.get("year")
    if year and str(year).isdigit() and not (1800 <= int(year) <= 2100):
        problems.append(f"implausible year {year}")
    doi = entry.get("doi")
    if doi and not re.fullmatch(r"10\.\d{4,9}/[-._;()/:A-Za-z0-9]+", doi):
        problems.append("malformed DOI")

    missing = [f for f in _REQUIRED_JOURNAL_FIELDS if not entry.get(f)]
    confidence = "high" if doi and not problems else ("medium" if not problems else "low")
    return {
        "index": entry["index"],
        "title": structure.clip(entry.get("title", ""), 140),
        "doi": doi,
        "missing_fields": missing,
        "problems": problems,
        "verdict": "structurally_complete" if not problems else "needs_review",
        "confidence": confidence,
        "note": "structural check only; not a database lookup",
    }


def _to_gb_t(entry: Dict[str, Any]) -> str:
    authors = entry.get("authors") or ""
    title = entry.get("title") or ""
    journal = entry.get("journal") or ""
    year = entry.get("year") or ""
    volume = entry.get("volume") or ""
    pages = entry.get("pages") or ""
    out = f"{authors}. {title}[J]. {journal}"
    if year:
        out += f", {year}"
    if volume:
        out += f", {volume}"
    if pages:
        out += f": {pages}"
    return out + "."


def _to_apa(entry: Dict[str, Any]) -> str:
    authors = entry.get("authors") or ""
    year = entry.get("year") or "n.d."
    title = entry.get("title") or ""
    journal = entry.get("journal") or ""
    volume = entry.get("volume") or ""
    pages = entry.get("pages") or ""
    out = f"{authors} ({year}). {title}. {journal}"
    if volume:
        out += f", {volume}"
    if pages:
        out += f", {pages}"
    return out + "."


# --------------------------------------------------------------------- pipeline

def run(case: Dict[str, Any], runner: Any) -> Dict[str, Any]:
    docs = materials.load_materials(case, runner.task_text)
    if not docs:
        return {
            "result": None, "status": "stuck", "evidence": [],
            "uncertainty": [{"item": "input material", "confidence": "high",
                             "reason": "no supported document found"}],
        }

    doc = materials.primary_document(docs) or docs[0]
    runner.info(f"citation audit on {doc.name}")

    entries, style = _parse_entries(doc, case, runner)
    citations = _in_text_citations(doc)

    runner.info(f"parsed {len(entries)} entries (style={style}), "
                f"{len(citations)} in-text markers")

    # -- cross-check both directions ---------------------------------
    cited_numbers = {c["number"] for c in citations if c.get("number")}
    declared = {e["declared_index"] for e in entries if e.get("declared_index")}

    missing_entries = sorted(n for n in cited_numbers if declared and n not in declared)
    uncited = sorted(n for n in declared if cited_numbers and n not in cited_numbers)

    author_year_cited = {(c.get("author"), c.get("year")) for c in citations
                         if c["kind"] == "author_year"}
    bib_keys = {e["key"] for e in entries if e.get("key")}
    latex_keys = {c["key"] for c in citations if c["kind"] == "bibkey"}
    undefined_keys = sorted(k for k in latex_keys if bib_keys and k not in bib_keys)
    unused_keys = sorted(k for k in bib_keys if latex_keys and k not in latex_keys)

    issues: List[Dict[str, Any]] = []
    for number in missing_entries:
        issues.append({"type": "cited_but_missing", "number": number,
                       "reason": "in-text citation has no bibliography entry",
                       "confidence": "high"})
    for number in uncited:
        issues.append({"type": "listed_but_uncited", "number": number,
                       "reason": "bibliography entry never cited in the body",
                       "confidence": "medium"})
    for key in undefined_keys:
        issues.append({"type": "undefined_bibkey", "key": key,
                       "reason": "\\cite key has no matching entry", "confidence": "high"})
    for key in unused_keys:
        issues.append({"type": "unused_bibkey", "key": key,
                       "reason": "entry never cited", "confidence": "medium"})

    numbering = _numbering_issues(entries)
    duplicates = _duplicates(entries)
    verification = [_verify_entry(e) for e in entries]

    # -- conversions --------------------------------------------------
    conversions = []
    for entry in entries[:40]:
        conversions.append({
            "index": entry["index"],
            "gb_t_7714_2015": _to_gb_t(entry),
            "apa_7": _to_apa(entry),
        })

    book = evidence.EvidenceBook()
    for citation in citations[:400]:
        book.add_text(doc.name, citation["context"], page=citation["page"],
                      block_id=citation["block_id"], kind="citation",
                      confidence="high")
    for entry in entries[:200]:
        if entry.get("page"):
            book.add_text(doc.name, entry["raw"][:300], page=entry["page"],
                          block_id=entry.get("block_id"), kind="reference",
                          confidence="medium")

    uncertainty: List[Dict[str, Any]] = []
    for issue in issues[:40]:
        uncertainty.append({
            "item": f"citation:{issue['type']}",
            "reason": str(issue.get("number") or issue.get("key") or ""),
            "confidence": issue.get("confidence", "medium"),
        })
    for group in duplicates:
        uncertainty.append({
            "item": "duplicate entries",
            "reason": f"{len(group['entries'])} entries share {group['criterion']} {group['key']}",
            "confidence": group["confidence"],
        })
    review = [v for v in verification if v["verdict"] != "structurally_complete"]
    if review:
        uncertainty.append({
            "item": "entry verification",
            "reason": f"{len(review)} entries are structurally incomplete; "
                      "no online lookup was performed",
            "confidence": "medium",
        })

    status = "success" if entries and not issues and not duplicates else (
        "partial" if entries else "stuck"
    )

    runner.trace.tool_call(
        "citations.audit",
        {"entries": len(entries), "markers": len(citations), "style": style},
        f"{len(issues)} link issues, {len(duplicates)} duplicate groups",
    )
    runner.note_change(f"audited {len(entries)} entries and {len(citations)} markers")

    return {
        "result": {
            "detected_style": style,
            "entry_count": len(entries),
            "marker_count": len(citations),
            "entries": entries,
            "in_text_citations": citations,
            "link_issues": issues,
            "numbering_issues": numbering,
            "duplicates": duplicates,
            "verification": verification,
            "format_conversions": conversions,
            "author_year_markers": [{"author": a, "year": y}
                                    for a, y in sorted(author_year_cited) if a],
        },
        "citations": {"entries": entries, "in_text": citations,
                      "issues": issues, "duplicates": duplicates,
                      "conversions": conversions},
        "outline": [{"title": "Bibliography", "entries": len(entries)}],
        "evidence": book.to_list(),
        "uncertainty": uncertainty,
        "status": status,
        "materials": materials.describe_materials(docs),
    }
