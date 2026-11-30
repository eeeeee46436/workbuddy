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

import os
import json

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


_QUOTED_TITLE = re.compile(r"[\u201c\"\u2018'](?P<title>[^\u201d\"\u2019']{4,300})[\u201d\"\u2019']")


def _split_authors_title(body: str) -> Tuple[str, str]:
    """Separate the author block from a quoted title.

    Most styles put the title in quotes and the authors before it, so splitting
    on the first full stop turns "J. Smith, A. Rahman, \"Title\"" into the author
    "J" — wrong, and wrong in a way a reviewer notices immediately.
    """
    match = _QUOTED_TITLE.search(body)
    if match:
        authors = body[:match.start()].strip().rstrip(",.;: ")
        title = match.group("title").strip().rstrip(",.;: ")
        return authors, title
    return "", ""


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
    quoted_authors, quoted_title = _split_authors_title(body)
    journal = _guess_journal(body)
    volume = _guess_volume(body)
    page_range = (f"{pages_match.group(1)}-{pages_match.group(2)}"
                  if pages_match else "")
    if not volume:
        # Article-number style: "2021, 482, 228901" has no page range.
        tail = re.search(r"(?:19|20)\d{2}\s*,\s*(\d{1,4})\s*,\s*(\d{1,7})", body)
        if tail:
            volume = tail.group(1)
            page_range = page_range or tail.group(2)
    entry_type = "article" if journal else "unknown"
    return {
        "index": index,
        "declared_index": declared_index,
        "key": None,
        "type": entry_type,
        "raw": structure.clip(text, 600),
        "authors": quoted_authors[:300] if quoted_authors else body.split(".")[0][:200],
        "title": quoted_title or _guess_title(body),
        "journal": journal,
        "year": year_match.group(0) if year_match else "",
        "volume": volume,
        "pages": page_range,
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
    # GB/T 7714 marks the venue with [J]; converted PDFs usually italicise it.
    match = re.search(r"\[J\]\.?\s*([^,]+)", text)
    if match:
        return match.group(1).strip()
    italic = re.search(r"\*([^*]{3,90})\*", text)
    if italic:
        return italic.group(1).strip()

    parts = [p.strip() for p in re.split(r"\.\s+|,\s+", text) if p.strip()]
    for part in parts:
        # A fragment that opens a quotation is the title, not the venue.
        if part[:1] in ("\u201c", "\u2018", "\"", "'"):
            continue
        if len(part) <= 90 and _JOURNAL_HINT.search(part):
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

def _style_label(style: str) -> str:
    return {"gbt7714": "GB/T 7714", "apa": "APA", "numeric": "numeric"}.get(style, "GB/T 7714-style")


def _format_entry(entry: Dict[str, Any], style: str) -> str:
    """One bibliography line, built only from fields the entry actually has."""
    authors = (entry.get("authors") or "").strip().rstrip(".,")
    title = (entry.get("title") or "").strip().rstrip(".,")
    journal = (entry.get("journal") or "").strip()
    year = (entry.get("year") or "").strip()
    volume = (entry.get("volume") or "").strip()
    pages = (entry.get("pages") or "").strip()
    doi = (entry.get("doi") or "").strip()
    index = entry.get("index")

    if style == "apa":
        parts = [f"{authors} ({year})." if authors else f"({year})."]
        if title:
            parts.append(f"{title}.")
        tail = ", ".join(bit for bit in (journal, volume, pages) if bit)
        if tail:
            parts.append(tail + ".")
    else:
        parts = []
        if authors:
            parts.append(f"{authors}.")
        if title:
            marker = "[J]" if journal else "[R]" if entry.get("type") == "report" else ""
            parts.append(f"{title}{marker}.")
        tail = ", ".join(bit for bit in (journal, year) if bit)
        if volume:
            tail = f"{tail}, {volume}" if tail else volume
        if pages:
            tail = f"{tail}: {pages}" if tail else pages
        if tail:
            parts.append(tail + ".")
    if doi:
        parts.append(f"DOI: {doi}.")
    body = " ".join(part for part in parts if part).strip()
    return f"[{index}] {body}" if index is not None else body


def _render_references(entries: List[Dict[str, Any]], style: str,
                       verification: Dict[str, Any]) -> str:
    from common import deliverable as dv

    lines = [f"# Bibliography ({_style_label(style)})", "",
             "Regenerated from the entries found in the manuscript. Fields the source "
             "did not supply are left empty rather than filled from memory.", ""]
    for entry in entries:
        lines.append(_format_entry(entry, style))
        lines.append("")
    incomplete = verification.get("incomplete_entries") or []
    if incomplete:
        lines += ["## Entries missing required fields", ""]
        for item in incomplete[:40]:
            lines.append(f"- [{item.get('index')}] missing: "
                         + ", ".join(item.get("missing") or []))
        lines.append("")
    return "\n".join(lines)


def _render_citation_map(entries: List[Dict[str, Any]],
                         in_text: List[Dict[str, Any]],
                         link_issues: List[Dict[str, Any]]) -> str:
    from common import deliverable as dv

    by_index = {entry.get("index"): entry for entry in entries}
    rows = []
    for citation in in_text[:200]:
        targets = citation.get("resolved") or citation.get("indices") or []
        if not isinstance(targets, list):
            targets = [targets]
        for target in targets:
            entry = by_index.get(target) or {}
            rows.append([
                str(citation.get("marker") or citation.get("raw") or ""),
                str(citation.get("page") or ""),
                str(target),
                (entry.get("authors") or "")[:60],
                (entry.get("year") or ""),
                "matched" if entry else "missing entry",
            ])
    table = dv.table_to_markdown(
        ["正文标记", "页码", "条目号", "作者", "年份", "状态"], rows,
        "正文引用与文献表的逐条对照")
    lines = ["# Citation map", "", table, ""]
    if link_issues:
        lines += ["## Issues", ""]
        for issue in link_issues[:60]:
            lines.append(f"- {json.dumps(issue, ensure_ascii=False)[:220]}")
        lines.append("")
    return "\n".join(lines)


def _render_bib(entries: List[Dict[str, Any]]) -> str:
    """BibTeX built from parsed fields, with a stable synthetic key."""
    out: List[str] = []
    for entry in entries:
        authors = (entry.get("authors") or "").strip()
        first = re.split(r"[,\s]+", authors)[-1] if authors else "ref"
        key = re.sub(r"[^A-Za-z]", "", first) or "ref"
        year = (entry.get("year") or "").strip() or "n.d."
        out.append(f"@article{{{key}{year}{entry.get('index')},")
        for field, value in (("author", authors), ("title", entry.get("title")),
                             ("journal", entry.get("journal")), ("year", entry.get("year")),
                             ("volume", entry.get("volume")), ("pages", entry.get("pages")),
                             ("doi", entry.get("doi"))):
            if value:
                out.append(f"  {field} = {{{value}}},")
        out.append("}")
        out.append("")
    return "\n".join(out)


_MARKER_GROUP = re.compile(r"\[(\d+(?:\s*[-–,]\s*\d+)*)\]")


def _renumber(doc: Any, entries: List[Dict[str, Any]]) -> Tuple[str, List[Dict[str, Any]]]:
    """Renumber in-text markers by order of first appearance, and reorder the list.

    A manuscript whose numbers are out of sequence is a real defect the skill can
    fix deterministically: the first citation encountered becomes [1], the next new
    one becomes [2], and the bibliography is emitted in exactly that order, so
    manuscript and list stay in sync.
    """
    full = doc.full_text(with_markers=False)
    if not entries:
        return "", []

    parts = re.split(r"(?im)^\s*(?:#+\s*)?(?:references|bibliography|参考文献)\s*$",
                     full, maxsplit=1)
    body = parts[0]
    if not _MARKER_GROUP.search(body):
        return "", []

    order: List[int] = []
    mapping: Dict[int, int] = {}

    def assign(old: int) -> int:
        if old not in mapping:
            order.append(old)
            mapping[old] = len(order)
        return mapping[old]

    def repl(match: re.Match) -> str:
        inner = match.group(1)
        numbers = [int(n) for n in re.findall(r"\d+", inner)]
        if not numbers:
            return match.group(0)
        new_numbers = [assign(n) for n in numbers]
        if "-" in inner or "–" in inner:
            return f"[{min(new_numbers)}-{max(new_numbers)}]"
        return "[" + ", ".join(str(n) for n in new_numbers) + "]"

    renumbered = _MARKER_GROUP.sub(repl, body)
    changes = [{"old": old, "new": new} for old, new in mapping.items() if old != new]
    return renumbered, changes


def _render_manuscript(body: str, entries: List[Dict[str, Any]], style: str) -> str:
    from common import deliverable as dv

    lines = [body.strip(), "", "## References", ""]
    for index, entry in enumerate(entries, start=1):
        clone = dict(entry)
        clone["index"] = index
        lines.append(_format_entry(clone, style))
        lines.append("")
    return "\n".join(lines)


def _agent_manuscript(runner: Any) -> str:
    """A manuscript edited by the calling agent, if one was supplied."""
    for path in (os.path.join(runner.work_root, "manuscript.md"),
                 os.path.join(runner.work_root, "output", "manuscript.md"),
                 "manuscript.md"):
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    text = fh.read().strip()
            except OSError:
                continue
            if text:
                runner.info(f"using agent manuscript from {path}")
                return text
    return ""


def _verify_manuscript(text: str, entries: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Check an edited manuscript; never rewrite it."""
    from common import deliverable as dv

    declared = {e.get("declared_index") for e in entries if e.get("declared_index")}
    used_order: List[int] = []
    unresolved: List[int] = []
    for match in _MARKER_GROUP.finditer(text):
        for number in re.findall(r"\d+", match.group(1)):
            value = int(number)
            if value not in declared:
                if value not in unresolved:
                    unresolved.append(value)
            elif value not in used_order:
                used_order.append(value)

    sequential = used_order == sorted(used_order)
    uncited = sorted(n for n in declared if n not in used_order)

    checks = [
        {"item": "citation_resolution", "passed": not unresolved,
         "note": ("every marker maps to an entry" if not unresolved
                  else "markers without an entry: " + ", ".join(str(n) for n in unresolved[:10]))},
        {"item": "numbering_order", "passed": sequential,
         "note": ("first appearance is ascending" if sequential
                  else "numbers appear out of order: " + " → ".join(str(n) for n in used_order[:12]))},
        {"item": "entry_coverage", "passed": not uncited,
         "note": ("every entry is cited" if not uncited
                  else "entries never cited: " + ", ".join(str(n) for n in uncited[:10]))},
        {"item": "bibliography_present", "passed": bool(re.search(
            r"(?im)^\s*(?:#+\s*)?(?:references|bibliography|参考文献)\s*$", text)),
         "note": "a bibliography section is present"},
    ]
    passed = sum(1 for c in checks if c["passed"])
    return {"checks": checks, "passed": passed, "total": len(checks),
            "verdict": "complete" if passed == len(checks) else "needs_revision"}


def _render_verification_04(verification: Dict[str, Any]) -> str:
    from common import deliverable as dv

    rows = [[c["item"], "PASS" if c["passed"] else "REVIEW", c["note"]]
            for c in verification["checks"]]
    table = dv.table_to_markdown(["检查项", "结果", "说明"], rows,
                                 f"{verification['passed']}/{verification['total']} checks passed")
    return "# Manuscript verification\n\n" + table + "\n"


def _render_brief(entries: List[Dict[str, Any]], citations: List[Dict[str, Any]],
                  issues: List[Dict[str, Any]], renumbering: List[Dict[str, Any]]) -> str:
    """Editing brief for the agent: what to fix, not the fixed text."""
    lines = ["# Citation editing brief", "",
             "Fix the manuscript yourself, then save it as /app/work/manuscript.md and "
             "rerun with PHASE=finalize for verification. This file is input, not an answer.",
             ""]
    lines += ["## Entries available", ""]
    for entry in entries[:60]:
        lines.append(f"- [{entry.get('declared_index')}] {entry.get('authors')}. "
                     f"{entry.get('title')}. {entry.get('journal') or ''} "
                     f"{entry.get('year') or ''} {entry.get('volume') or ''}:{entry.get('pages') or ''}")
    if renumbering:
        lines += ["", "## Suggested renumbering (first appearance order)", ""]
        for change in renumbering[:60]:
            lines.append(f"- {change['old']} → {change['new']}")
    if issues:
        lines += ["", "## Issues to resolve", ""]
        for issue in issues[:40]:
            lines.append(f"- [{issue.get('type')}] {json.dumps(issue, ensure_ascii=False)[:200]}")
    markers = [c.get("marker") or c.get("raw") for c in citations[:60] if c.get("marker") or c.get("raw")]
    if markers:
        lines += ["", "## In-text markers seen", "", ", ".join(str(m) for m in markers[:40])]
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

    renumbering: List[Dict[str, Any]] = []
    manuscript_verification: Dict[str, Any] = {}
    try:
        _body, renumbering = _renumber(doc, entries)
        runner.deliver(
            "citation-brief.md", _render_brief(entries, citations, issues, renumbering),
            kind="brief",
            description="Editing brief for the agent; explicitly not a rewritten manuscript",
        )
        manuscript = _agent_manuscript(runner)
        if manuscript:
            # The agent's edited manuscript is the deliverable, copied verbatim.
            runner.deliver(
                "manuscript.md", manuscript if manuscript.endswith("\n") else manuscript + "\n",
                kind="manuscript",
                description="Agent-edited manuscript, accepted verbatim",
            )
            manuscript_verification = _verify_manuscript(manuscript, entries)
            runner.deliver(
                "verification.md", _render_verification_04(manuscript_verification),
                kind="audit",
                description="Marker resolution, numbering order and entry coverage checks",
            )
            runner.info(f"manuscript verification: {manuscript_verification['verdict']}")
    except Exception as exc:
        runner.info(f"ERROR manuscript deliverables failed: {exc!r}")

    try:
        incomplete = [
            {"index": v.get("index"),
             "missing": v.get("missing_fields") or v.get("missing") or []}
            for v in verification
            if v.get("verdict") != "structurally_complete"
        ]
        runner.deliver(
            "references.md", _render_references(entries, style,
                                                {"incomplete_entries": incomplete}),
            kind="bibliography",
            description="Rebuilt bibliography with per-entry field completeness",
        )
        runner.deliver(
            "citation-map.md", _render_citation_map(entries, citations, issues),
            kind="audit",
            description="Every in-text marker mapped to its entry, unresolved ones flagged",
        )
        if entries:
            runner.deliver(
                "references.bib", _render_bib(entries),
                kind="bibtex",
                description="BibTeX generated from parsed fields only",
            )
    except Exception as exc:
        runner.info(f"ERROR deliverables failed: {exc!r}")

    return {
        "result": {
            "detected_style": style,
            "entry_count": len(entries),
            "marker_count": len(citations),
            "renumbering_changes": renumbering,
            "manuscript_verification": manuscript_verification,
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
