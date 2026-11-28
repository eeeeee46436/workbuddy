"""Core logic for 阅读01｜文献文档解析.

Parses scientific PDFs (and DOCX/LaTeX/plain text) into a structure that can be
processed further: reading order, section hierarchy, table grids, formulas and
page-level anchors for every block.

The pipeline deliberately reports structure, not scientific interpretation:
figure and formula *meaning* is out of scope for this challenge.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from common import evidence, materials

# --------------------------------------------------------------- section rules

_EN_SECTION = re.compile(
    r"^(?:(?P<num>\d+(?:\.\d+){0,3})\.?\s+)?"
    r"(?P<title>abstract|introduction|background|related work|methods?|"
    r"materials? and methods?|experimental(?: section)?|results?|"
    r"discussion|conclusions?|summary|references|bibliography|"
    r"acknowledg(?:e)?ments?|appendix|supplementary)\b",
    re.IGNORECASE,
)

_ZH_SECTION = re.compile(
    r"^(?P<num>[一二三四五六七八九十]+[、.]|\d+(?:\.\d+){0,3}\s*)?"
    r"(?P<title>摘要|引言|前言|背景|相关工作|研究方法|方法|材料与方法|"
    r"实验|结果|讨论|结论|总结|参考文献|致谢|附录|补充材料)"
)

_HEADING_STYLE_HINT = ("heading", "title", "subtitle")

_EQUATION_BLOCK = re.compile(
    r"(\$\$.+?\$\$|\\\[.+?\\\]|\\begin\{(?:equation|align|eqnarray)\*?\}.+?"
    r"\\end\{(?:equation|align|eqnarray)\*?\})",
    re.S,
)
_EQUATION_NUMBER = re.compile(r"(?:\((\d+(?:\.\d+)*)\)|\\tag\{([^}]+)\})")
_GREEK = re.compile(r"[\u0370-\u03ff]")
_MATH_HINT = re.compile(
    r"(\^\{?-?\w|\_\{?\w|\\frac|\\sum|\\int|\\alpha|\\beta|\\gamma|\\sigma|"
    r"\\partial|\\nabla|\\times|\\cdot|≤|≥|≈|±|∑|∫|√)"
)

_TABLE_CAPTION = re.compile(r"^(table|tab\.|表)\s*[\dA-Z]+[.:：]?\s*", re.IGNORECASE)
_FIGURE_CAPTION = re.compile(r"^(figure|fig\.|图)\s*[\dA-Z]+[.:：]?\s*", re.IGNORECASE)

_REFERENCE_ENTRY = re.compile(
    r"(doi:\s*10\.\d{4,9}/\S+|https?://doi\.org/\S+|"
    r"^\s*\[\d+\]\s+\S+|^\s*\d+\.\s+[A-Z][a-z]+,\s)"
)


# ------------------------------------------------------------------ extraction

def _is_heading(block: Any) -> Tuple[bool, int, str]:
    """Return (is_heading, level, cleaned_title)."""
    text = block.text.strip()
    md = re.match(r"^(#{1,6})\s+(.*)$", text)
    md_level = len(md.group(1)) if md else 0
    if md:
        text = md.group(2).strip()

    if getattr(block, "kind", "") in _HEADING_STYLE_HINT:
        if md_level:
            return True, md_level, text
        match = _EN_SECTION.match(text) or _ZH_SECTION.match(text)
        level = 1
        if match and match.groupdict().get("num"):
            level = len([p for p in re.split(r"[.、]", match.group("num")) if p.strip()])
        return True, max(level, 1), text

    if not text or len(text) > 160:
        return False, 0, text

    match = _EN_SECTION.match(text) or _ZH_SECTION.match(text)
    if match:
        num = match.groupdict().get("num") or ""
        level = len([p for p in re.split(r"[.、]", num) if p.strip()]) if num else 1
        return True, max(level, 1), text

    if re.match(r"^\d+(\.\d+){0,3}\s+\S{2,60}$", text) and not text.endswith((".", "。", ",")):
        level = len(text.split(" ")[0].split("."))
        return True, max(level, 1), text

    return False, 0, text


def _section_outline(doc: Any, book: evidence.EvidenceBook) -> List[Dict[str, Any]]:
    """Build a section hierarchy with page anchors."""
    nodes: List[Dict[str, Any]] = []
    stack: List[Dict[str, Any]] = []

    for page_no, blocks in enumerate(doc.pages, start=1):
        for block in blocks:
            if block.kind == "header_footer":
                continue
            is_head, level, title = _is_heading(block)
            if not is_head:
                continue
            node = {
                "title": _clean_heading(title),
                "level": level,
                "page": page_no,
                "block_id": block.block_id,
            }
            while stack and stack[-1]["level"] >= level:
                stack.pop()
            if stack:
                node["parent"] = stack[-1]["title"]
                stack[-1].setdefault("children", []).append(node["title"])
            stack.append(node)
            nodes.append(node)
            book.add_text(
                doc.name, block.text[:300], page=page_no,
                section=node["title"], block_id=block.block_id, kind="heading",
            )
    return nodes


def _clean_heading(text: str) -> str:
    text = re.sub(r"^#{1,6}\s*", "", text.strip())
    text = re.sub(r"^\d+(\.\d+)*\.?\s*", "", text)
    text = re.sub(r"^[一二三四五六七八九十]+[、.]\s*", "", text)
    return text.strip() or "Untitled"


def _has_pipe_or_tab(text: str) -> bool:
    return "|" in text or "\t" in text


def _tables(doc: Any, book: evidence.EvidenceBook) -> List[Dict[str, Any]]:
    """Recover table grids from table blocks, pipe text and dense numeric rows."""
    tables: List[Dict[str, Any]] = []
    caption: Optional[str] = None

    for page_no, blocks in enumerate(doc.pages, start=1):
        for block in blocks:
            text = block.text.strip()
            if not text:
                continue

            if _TABLE_CAPTION.match(text) and len(text) < 300:
                caption = text
                continue

            rows = _split_table_rows(text)
            if rows is None:
                continue

            header = rows[0] if rows else []
            body = rows[1:] if len(rows) > 1 else []
            col_count = max((len(r) for r in rows), default=0)
            confidence = "high" if block.kind == "table" else (
                "medium" if _has_pipe_or_tab(text) else "low"
            )
            table = {
                "table_id": f"t{len(tables) + 1}",
                "caption": caption,
                "page": page_no,
                "block_id": block.block_id,
                "row_count": len(rows),
                "col_count": col_count,
                "header": header,
                "rows": body,
                "markdown": _to_markdown(rows),
                "confidence": confidence,
            }
            if col_count and len(header) < col_count:
                table["ragged_header"] = True
            tables.append(table)
            book.add_text(doc.name, text[:300], page=page_no,
                          block_id=block.block_id, kind="table", confidence=confidence)
            caption = None
    return tables


def _split_table_rows(text: str) -> Optional[List[List[str]]]:
    """Parse a candidate table block into rows of cells, or None."""
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        return None

    if _has_pipe_or_tab(text):
        rows = []
        for line in lines:
            if re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", line):
                continue
            cells = [c.strip() for c in re.split(r"\s*\|\s*|\t", line.strip().strip("|"))]
            if cells:
                rows.append(cells)
        return rows if len(rows) >= 2 else None

    numeric_rows = 0
    rows = []
    for line in lines:
        cells = [c.strip() for c in re.split(r"\s{2,}", line.strip()) if c.strip()]
        if len(cells) >= 2:
            rows.append(cells)
            if sum(1 for c in cells if re.fullmatch(r"[-+]?\d+(?:\.\d+)?%?", c)):
                numeric_rows += 1
    if len(rows) >= 2 and numeric_rows >= 1:
        return rows
    return None


def _to_markdown(rows: List[List[str]]) -> str:
    if not rows:
        return ""
    width = max(len(r) for r in rows)
    padded = [r + [""] * (width - len(r)) for r in rows]
    out = ["| " + " | ".join(padded[0]) + " |",
           "| " + " | ".join(["---"] * width) + " |"]
    for row in padded[1:]:
        out.append("| " + " | ".join(c.replace("|", "\\|") for c in row) + " |")
    return "\n".join(out)


def _equation_number(raw: str, context: str, offset: int) -> Optional[str]:
    match = _EQUATION_NUMBER.search(raw)
    if match:
        return match.group(1) or match.group(2)
    tail = context[offset: offset + len(raw) + 40]
    match = _EQUATION_NUMBER.search(tail)
    if match:
        return match.group(1) or match.group(2)
    return None


_RELATION = re.compile(r"[=≈≃≤≥<>∝±]")
_ARITHMETIC = re.compile(r"[+\-−×÷·/]|\^")
# A bare token such as `α-MnO2` is a chemical species, not an equation, and must
# not be counted as one: it inflates the formula list and misstates the document.
_BARE_SYMBOL = re.compile(r"^[A-Za-z\u0370-\u03ff][A-Za-z0-9\u0370-\u03ff"
                          r"₀-₉⁰-⁹\-]{0,14}$")
_PLAIN_EQUATION = re.compile(
    r"^(?P<body>[^。；;]{2,180}?[=≈≃≤≥][^。；;]{1,180}?)"
    r"\s*(?:\((?P<num>\d+(?:\.\d+)*)\))?\s*$"
)


def _inline_math(text: str) -> List[str]:
    """Inline math worth listing: must state a relation, not just contain a symbol.

    A single Greek letter inside a token (α-MnO2, β-CD) is chemistry, not
    mathematics. Requiring a relation or two arithmetic operators keeps the
    formula inventory honest.
    """
    out: List[str] = []
    for pattern in (r"\$([^$]{2,140})\$", r"\\\((.{2,140}?)\\\)"):
        for match in re.finditer(pattern, text):
            expr = match.group(1).strip()
            if _BARE_SYMBOL.match(expr):
                continue
            if _RELATION.search(expr) or len(_ARITHMETIC.findall(expr)) >= 2:
                out.append(expr)
    return out


def _plain_equation(text: str) -> Optional[Dict[str, Any]]:
    """Detect a display equation written as plain text rather than LaTeX.

    PDF text layers usually lose the math delimiters, so `E = E0 + 0.059 pH (1)`
    arrives as ordinary text. Recognising it needs a relation plus either a
    trailing number or two operators, and prose sentences are rejected.
    """
    stripped = (text or "").strip()
    if not (6 <= len(stripped) <= 220):
        return None
    if stripped.endswith(("。", "；", ";", ".")) and not _EQUATION_NUMBER.search(stripped):
        return None
    match = _PLAIN_EQUATION.match(stripped)
    if not match:
        return None
    body = match.group("body").strip()
    if not _RELATION.search(body):
        return None
    operators = len(_ARITHMETIC.findall(body))
    has_number = "number" if match.group("num") else None
    if operators < 2 and not has_number:
        return None
    if len(body.split()) > 24:
        return None
    return {"body": body, "number": match.group("num")}


def _formulas(doc: Any, book: evidence.EvidenceBook) -> List[Dict[str, Any]]:
    """Collect formula blocks and inline math candidates with numbering."""
    found: List[Dict[str, Any]] = []

    for page_no, blocks in enumerate(doc.pages, start=1):
        for block in blocks:
            text = block.text.strip()
            if not text:
                continue
            is_formula_block = block.kind == "formula"

            for match in _EQUATION_BLOCK.finditer(text):
                raw = match.group(0).strip()
                found.append({
                    "formula_id": f"eq{len(found) + 1}",
                    "page": page_no,
                    "block_id": block.block_id,
                    "latex": raw,
                    "number": _equation_number(raw, text, match.start()),
                    "confidence": "high",
                    "source_excerpt": _clip(text, 240),
                })
                book.add_text(doc.name, raw, page=page_no,
                              block_id=block.block_id, kind="formula")

            if not is_formula_block and not _EQUATION_BLOCK.search(text):
                plain = _plain_equation(text)
                if plain:
                    found.append({
                        "formula_id": f"eq{len(found) + 1}",
                        "page": page_no,
                        "block_id": block.block_id,
                        "latex": plain["body"],
                        "number": plain["number"],
                        "confidence": "medium",
                        "source_excerpt": _clip(text, 240),
                    })
                    book.add_text(doc.name, plain["body"], page=page_no,
                                  block_id=block.block_id, kind="formula")
                    continue
            if is_formula_block and not _EQUATION_BLOCK.search(text):
                found.append({
                    "formula_id": f"eq{len(found) + 1}",
                    "page": page_no,
                    "block_id": block.block_id,
                    "latex": text,
                    "number": _equation_number(text, text, 0),
                    "confidence": "medium",
                    "source_excerpt": _clip(text, 240),
                })
                book.add_text(doc.name, text[:300], page=page_no,
                              block_id=block.block_id, kind="formula")

            elif not is_formula_block and _MATH_HINT.search(text) and len(text) < 400:
                for expr in _inline_math(text):
                    found.append({
                        "formula_id": f"eq{len(found) + 1}",
                        "page": page_no,
                        "block_id": block.block_id,
                        "latex": expr,
                        "number": None,
                        "confidence": "low",
                        "source_excerpt": _clip(text, 240),
                    })
    return found


def _figures(doc: Any, book: evidence.EvidenceBook) -> List[Dict[str, Any]]:
    """Capture figure captions and their page positions (structure only)."""
    figures: List[Dict[str, Any]] = []
    for page_no, blocks in enumerate(doc.pages, start=1):
        for block in blocks:
            text = block.text.strip()
            if text and _FIGURE_CAPTION.match(text) and len(text) < 400:
                figures.append({
                    "figure_id": f"fig{len(figures) + 1}",
                    "caption": text,
                    "page": page_no,
                    "block_id": block.block_id,
                })
                book.add_text(doc.name, text[:300], page=page_no,
                              block_id=block.block_id, kind="figure")
    return figures


def _extract_doi(text: str) -> Optional[str]:
    match = re.search(r"(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", text)
    return match.group(1) if match else None


def _references(doc: Any, book: evidence.EvidenceBook) -> List[Dict[str, Any]]:
    """Collect reference entries after a References heading."""
    entries: List[Dict[str, Any]] = []
    in_refs = False
    for page_no, blocks in enumerate(doc.pages, start=1):
        for block in blocks:
            text = block.text.strip()
            if not text:
                continue
            plain = _plain(text)
            if re.match(r"^(references|bibliography|参考文献)\s*$", plain, re.IGNORECASE):
                in_refs = True
                continue
            if not in_refs:
                continue
            if re.match(r"^(appendix|supplementary|附录)\b", plain, re.IGNORECASE):
                in_refs = False
                continue
            for line in text.splitlines():
                line = line.strip()
                if len(line) < 12:
                    continue
                if _REFERENCE_ENTRY.search(line) or re.match(r"^[A-Z][^.]{5,}\.", line):
                    entries.append({
                        "index": len(entries) + 1,
                        "text": _clip(line, 400),
                        "page": page_no,
                        "block_id": block.block_id,
                        "doi": _extract_doi(line),
                    })
    return entries


def _clip(text: str, limit: int) -> str:
    cleaned = " ".join(text.split())
    return cleaned if len(cleaned) <= limit else cleaned[:limit] + "…"


def _dedupe_formulas(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Collapse the same formula seen both as a display block and inline math."""
    seen = set()
    kept: List[Dict[str, Any]] = []
    for item in items:
        key = re.sub(r"[\s${}\\]", "", item.get("latex", ""))
        if not key or key in seen:
            continue
        seen.add(key)
        kept.append(item)
    for index, item in enumerate(kept, start=1):
        item["formula_id"] = f"eq{index}"
    return kept


# --------------------------------------------------------------------- pipeline

def _render_document(doc: Any, result: Dict[str, Any], outline: List[Dict[str, Any]],
                     tables: List[Dict[str, Any]], formulas: List[Dict[str, Any]],
                     figures: List[Dict[str, Any]], references: List[Dict[str, Any]]) -> str:
    """Rebuild the paper as editable Markdown, in reading order.

    The JSON result is for machines; this file is what a reader opens. Front
    matter is emitted once and then skipped in the body walk, tables are rendered
    where they occur, equations keep their number, and figure captions stay next
    to the text that introduces them.
    """
    from common import deliverable as dv

    heading_by_block = {item.get("block_id"): item for item in outline if item.get("block_id")}
    tables_by_block: Dict[str, List[Dict[str, Any]]] = {}
    for table in tables:
        tables_by_block.setdefault(table.get("block_id"), []).append(table)
    formulas_by_block: Dict[str, List[Dict[str, Any]]] = {}
    for formula in formulas:
        formulas_by_block.setdefault(formula.get("block_id"), []).append(formula)
    figures_by_block: Dict[str, List[Dict[str, Any]]] = {}
    for figure in figures:
        figures_by_block.setdefault(figure.get("block_id"), []).append(figure)

    blocks = [b for b in doc.all_blocks() if b.kind != "header_footer" and b.text.strip()]
    parts: List[str] = []

    title = _plain(result.get("title") or "")
    authors = [_plain(a).replace("**Authors:**", "").strip()
               for a in (result.get("authors") or []) if a]
    abstract = (result.get("abstract") or "").strip()

    if title:
        parts.append(f"# {title}")
    if authors:
        parts.append(" · ".join(a for a in authors if a))
    if abstract:
        parts.append("## Abstract\n\n" + abstract)

    seen_tables: set = set()
    seen_formulas: set = set()
    seen_figures: set = set()

    def attach(block_id: Optional[str]) -> None:
        for table in tables_by_block.get(block_id, []):
            if table.get("table_id") in seen_tables:
                continue
            rendered = dv.table_to_markdown(
                table.get("header") or [], table.get("rows") or [],
                table.get("caption") or "")
            if rendered:
                parts.append(rendered)
            seen_tables.add(table.get("table_id"))
        for formula in formulas_by_block.get(block_id, []):
            if formula.get("formula_id") in seen_formulas:
                continue
            body = (formula.get("latex") or "").strip()
            if body:
                suffix = f"  ({formula['number']})" if formula.get("number") else ""
                parts.append(f"$$\n{body}\n$${suffix}")
            seen_formulas.add(formula.get("formula_id"))
        for figure in figures_by_block.get(block_id, []):
            if figure.get("figure_id") in seen_figures:
                continue
            caption = (figure.get("caption") or "").strip()
            if caption:
                parts.append(f"*{caption}*")
            seen_figures.add(figure.get("figure_id"))

    in_abstract = False
    title_done = not bool(title)
    for block in blocks:
        item = heading_by_block.get(block.block_id)
        text = block.text.strip()
        plain = _plain(text)

        if item:
            lowered = plain.lower()
            if lowered in ("abstract", "摘要") and abstract:
                # Already emitted above; skip the heading and its body.
                in_abstract = True
                continue
            in_abstract = False
            if plain == title:
                title_done = True
                continue
            level = min(int(item.get("level") or 1) + 1, 6)
            parts.append("#" * level + " " + plain)
            attach(block.block_id)
            continue

        if in_abstract:
            continue
        if not title_done and plain == title:
            title_done = True
            continue
        if plain.startswith("**Authors:**") or plain.startswith("Authors:") or plain in authors:
            continue
        if abstract and plain == abstract:
            continue

        body = plain if text.startswith("#") else text
        if body:
            parts.append(body)
        attach(block.block_id)

    for table in tables:
        if table.get("table_id") not in seen_tables:
            attach(table.get("block_id"))
    for formula in formulas:
        if formula.get("formula_id") not in seen_formulas:
            attach(formula.get("block_id"))
    for figure in figures:
        if figure.get("figure_id") not in seen_figures:
            attach(figure.get("block_id"))

    footnotes = result.get("footnotes") or []
    if footnotes:
        lines = ["## Footnotes", ""]
        for note in footnotes:
            label = note.get("label") or note.get("index") or ""
            body_text = (note.get("text") or "").strip()
            if body_text:
                lines.append(f"{label}. {body_text}" if label else f"- {body_text}")
        if len(lines) > 2:
            parts.append("\n".join(lines))

    running = result.get("headers_footers") or []
    if running:
        lines = ["## Running heads and page furniture", "",
                 "Removed from the body; listed so nothing is silently dropped.", ""]
        for item in running[:40]:
            lines.append(f"- p{item.get('page')} · `{item.get('block_id')}` · {item.get('text')}")
        parts.append("\n".join(lines))

    if references:
        lines = ["## References", ""]
        for entry in references:
            lines.append(f"- {entry.get('text', '').strip()}")
        parts.append("\n".join(lines))

    return dv.join_sections(parts)


def run(case: Dict[str, Any], runner: Any) -> Dict[str, Any]:
    docs = materials.load_materials(case, runner.task_text)
    book = evidence.EvidenceBook()

    if not docs:
        runner.info("no material found")
        return {
            "result": None,
            "status": "stuck",
            "evidence": [],
            "uncertainty": [{
                "item": "input material",
                "reason": "no supported document found under the input roots",
                "confidence": "high",
            }],
        }

    doc = materials.primary_document(docs) or docs[0]
    runner.info("materials: " + ", ".join(m["name"] for m in materials.describe_materials(docs)))
    runner.info(f"primary backend={doc.backend} pages={doc.page_count}")

    outline = _section_outline(doc, book)
    tables = _tables(doc, book)
    formulas = _dedupe_formulas(_formulas(doc, book))
    figures = _figures(doc, book)
    references = _references(doc, book)
    body_blocks = [b for b in doc.all_blocks() if b.kind != "header_footer" and b.text.strip()]

    body_lines: List[str] = []
    for page_no, blocks in enumerate(doc.pages, start=1):
        kept = [b for b in blocks if b.kind != "header_footer" and b.text.strip()]
        if not kept:
            continue
        body_lines.append(f"<!-- page {page_no} -->")
        body_lines.extend(b.text for b in kept)

    running = [
        {"page": b.page, "block_id": b.block_id, "text": _clip(b.text, 160)}
        for b in doc.all_blocks() if b.kind == "header_footer"
    ]

    title = _detect_title(doc)
    authors = _detect_authors(doc)
    abstract = _detect_abstract(doc)

    result = {
        "title": title,
        "authors": authors,
        "abstract": abstract,
        "sections": outline,
        "tables": tables,
        "formulas": formulas,
        "figures": figures,
        "references": references,
        "headers_footers": running,
        "body_text": "\n".join(body_lines),
        "document": {
            "name": doc.name,
            "backend": doc.backend,
            "pages": doc.page_count,
            "blocks": len(body_blocks),
            "multi_column_pages": doc.multi_column_pages,
        },
        "coverage": {
            "has_title": bool(title),
            "has_abstract": bool(abstract),
            "section_count": len(outline),
            "table_count": len(tables),
            "formula_count": len(formulas),
            "figure_count": len(figures),
            "reference_count": len(references),
        },
    }

    uncertainty = evidence.merge_uncertainty(book, _quality_gaps(doc, result))
    status = "success" if result["coverage"]["section_count"] else "partial"
    if not body_blocks:
        status = "stuck"
        uncertainty.append({
            "item": "text layer",
            "reason": "no extractable text; document may be a scanned image",
            "confidence": "high",
        })

    runner.trace.tool_call(
        "document.parse",
        {"file": doc.name, "backend": doc.backend},
        f"{len(body_blocks)} blocks, {len(tables)} tables, {len(formulas)} formulas",
    )
    runner.note_change(
        f"parsed {doc.name} with {doc.backend}; {len(outline)} sections recovered"
    )

    try:
        runner.deliver(
            "document.md",
            _render_document(doc, result, outline, tables, formulas, figures, references),
            kind="document",
            description=("Reconstructed paper in reading order: heading hierarchy, tables "
                         "as pipe tables, numbered equations, figure captions, references"),
        )
    except Exception as exc:  # a deliverable must never cost the JSON result
        runner.info(f"document deliverable skipped: {exc}")

    return {
        "result": result,
        "text": result["body_text"],
        "outline": outline,
        "tables": tables,
        "formulas": formulas,
        "figures": figures,
        "citations": references,
        "evidence": book.to_list(),
        "uncertainty": uncertainty,
        "status": status,
        "materials": materials.describe_materials(docs),
    }


def _quality_gaps(doc: Any, result: Dict[str, Any]) -> List[Dict[str, Any]]:
    gaps: List[Dict[str, Any]] = []
    if not result["coverage"]["has_title"]:
        gaps.append({"item": "title", "reason": "no title-like block detected",
                     "confidence": "medium"})
    if not result["coverage"]["has_abstract"]:
        gaps.append({"item": "abstract", "reason": "no abstract section detected",
                     "confidence": "medium"})
    if doc.multi_column_pages:
        gaps.append({
            "item": "reading order",
            "reason": f"multi-column layout detected on pages {doc.multi_column_pages}; "
                      "column-major ordering applied",
            "confidence": "medium",
        })
    low_tables = [t["table_id"] for t in result["tables"] if t["confidence"] == "low"]
    if low_tables:
        gaps.append({
            "item": "table structure",
            "reason": "no ruling lines or delimiters for " + ", ".join(low_tables),
            "confidence": "low",
        })
    for warning in doc.warnings:
        gaps.append({"item": "extraction", "reason": warning, "confidence": "medium"})
    return gaps


def _plain(text: str) -> str:
    """Strip a markdown heading prefix so downstream regexes see clean text."""
    return re.sub(r"^#{1,6}\s*", "", (text or "").strip())


def _detect_title(doc: Any) -> Optional[str]:
    for block in doc.all_blocks()[:12]:
        text = _plain(block.text)
        if not text or block.kind == "header_footer":
            continue
        if 12 <= len(text) <= 220 and not _EN_SECTION.match(text) and not _ZH_SECTION.match(text):
            if not text.endswith((".", "。")) and len(text.split()) <= 30:
                return text
    blocks = doc.all_blocks()
    return _plain(blocks[0].text) if blocks else None


_AFFILIATION = re.compile(
    r"(@|\bUniversity\b|\bInstitute\b|\bDepartment\b|\bLaborator(?:y|ies)\b|大学|学院|研究所)"
)


def _detect_authors(doc: Any) -> List[str]:
    blocks = [
        b for b in doc.all_blocks()[:14]
        if b.text.strip() and b.kind not in _HEADING_STYLE_HINT
    ]
    for index, block in enumerate(blocks[:5]):
        lines = [ln.strip() for ln in block.text.splitlines() if ln.strip()]
        if not any(_AFFILIATION.search(ln) for ln in lines):
            continue
        candidate = ""
        # Authors and affiliation often share one block: keep the line above.
        if lines and not _AFFILIATION.search(lines[0]):
            candidate = lines[0]
        elif index:
            candidate = blocks[index - 1].text.strip()
        if not candidate or _AFFILIATION.search(candidate) or len(candidate) > 300:
            continue
        names = [n.strip() for n in re.split(r"[,;，；]|\band\b", candidate) if n.strip()]
        names = [n for n in names if len(n) < 60 and not re.search(r"\d{4}", n)]
        if names:
            return names
    return []


def _detect_abstract(doc: Any) -> Optional[str]:
    blocks = doc.all_blocks()
    for index, block in enumerate(blocks):
        text = _plain(block.text)
        if re.match(r"^(abstract|摘要)[:：\s]*", text, re.IGNORECASE):
            inline = re.sub(r"^(abstract|摘要)[:：\s]*", "", text, flags=re.IGNORECASE)
            if len(inline) > 60:
                return _clip(inline, 2000)
            collected: List[str] = []
            for follow in blocks[index + 1: index + 5]:
                candidate = _plain(follow.text)
                if not candidate:
                    continue
                if _is_heading(follow)[0]:
                    break
                collected.append(candidate)
                if sum(len(c) for c in collected) > 400:
                    break
            return _clip(" ".join(collected), 2000) if collected else None
    return None
