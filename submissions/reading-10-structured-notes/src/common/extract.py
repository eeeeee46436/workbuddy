"""Document extraction with capability probing and graceful degradation.

The grading image pins its own tooling (pdf-text-tool, pdf-render-tool, ocr-tool,
latex-compiler, office-renderer). Which Python binding actually exists is not
guaranteed, so every backend is probed at runtime and the first available one
wins. When the highest-fidelity backend is missing the module degrades rather
than failing, and reports which backend produced the text.

Pure standard library only; third-party imports are optional and guarded.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import zipfile
from typing import Any, Dict, List, Optional, Tuple

# --------------------------------------------------------------- backend probes

_BACKENDS: Optional[Dict[str, Any]] = None


def available_backends() -> Dict[str, Any]:
    """Probe optional PDF/DOCX backends once and cache the result."""
    global _BACKENDS
    if _BACKENDS is not None:
        return _BACKENDS

    found: Dict[str, Any] = {}

    try:  # PyMuPDF: best layout fidelity, gives bboxes.
        import fitz  # type: ignore

        found["pymupdf"] = fitz
    except Exception:
        pass

    try:  # pdfplumber: strong on tables.
        import pdfplumber  # type: ignore

        found["pdfplumber"] = pdfplumber
    except Exception:
        pass

    try:  # pypdf: pure-python, always a safe fallback.
        import pypdf  # type: ignore

        found["pypdf"] = pypdf
    except Exception:
        try:
            import PyPDF2 as pypdf  # type: ignore

            found["pypdf"] = pypdf
        except Exception:
            pass

    try:
        import docx  # type: ignore

        found["python_docx"] = docx
    except Exception:
        pass

    for binary in ("pdftotext", "pdftoppm", "tesseract"):
        try:
            proc = subprocess.run(
                [binary, "-v"], capture_output=True, timeout=10, check=False
            )
            found[binary] = proc.returncode in (0, 1) or bool(proc.stdout or proc.stderr)
        except Exception:
            pass

    _BACKENDS = found
    return found


def backend_report() -> Dict[str, bool]:
    return {name: True for name in sorted(available_backends())}


# ------------------------------------------------------------------- structures

class Block:
    """A layout block: a run of text sharing a visual region."""

    __slots__ = ("text", "bbox", "page", "block_id", "order", "column", "kind")

    def __init__(
        self,
        text: str,
        bbox: Optional[Tuple[float, float, float, float]] = None,
        page: int = 1,
        block_id: Optional[str] = None,
        column: int = 0,
        kind: str = "text",
    ) -> None:
        self.text = text
        self.bbox = bbox
        self.page = page
        self.block_id = block_id or f"p{page}-b0"
        self.order = 0
        self.column = column
        self.kind = kind

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "block_id": self.block_id,
            "page": self.page,
            "text": self.text,
        }
        if self.bbox:
            data["bbox"] = [round(v, 2) for v in self.bbox]
        if self.column is not None:
            data["column"] = self.column
        if self.kind != "text":
            data["kind"] = self.kind
        return data


class Document:
    """Extracted document with page/block structure and layout diagnostics."""

    def __init__(self, path: str) -> None:
        self.path = path
        self.name = os.path.basename(path)
        self.backend = "unknown"
        self.page_count = 0
        self.pages: List[List[Block]] = []
        self.metadata: Dict[str, Any] = {}
        self.warnings: List[str] = []
        self._multi_column_pages: List[int] = []

    # -- convenience -----------------------------------------------------
    def all_blocks(self) -> List[Block]:
        out: List[Block] = []
        for blocks in self.pages:
            out.extend(blocks)
        return out

    def full_text(self, with_markers: bool = True) -> str:
        chunks: List[str] = []
        for idx, blocks in enumerate(self.pages, start=1):
            if with_markers:
                chunks.append(f"\n\n<!-- page {idx} -->\n")
            for block in blocks:
                chunks.append(block.text)
        return "\n".join(chunks).strip()

    def page_text(self, page: int) -> str:
        if 1 <= page <= len(self.pages):
            return "\n".join(b.text for b in self.pages[page - 1])
        return ""

    @property
    def multi_column_pages(self) -> List[int]:
        return self._multi_column_pages

    def stats(self) -> Dict[str, Any]:
        blocks = self.all_blocks()
        chars = sum(len(b.text) for b in blocks)
        return {
            "backend": self.backend,
            "pages": self.page_count,
            "blocks": len(blocks),
            "chars": chars,
            "multi_column_pages": self._multi_column_pages,
            "warnings": self.warnings,
        }


# --------------------------------------------------------------- layout helpers

def _cluster_columns(blocks: List[Block]) -> List[Block]:
    """Assign a column index per block using left-edge clustering."""
    edged = [(b, b.bbox[0]) for b in blocks if b.bbox]
    if len(edged) < 4:
        return blocks

    xs = sorted(x for _, x in edged)
    # Simple 1-D clustering: break when going right jumps a wide gap.
    clusters: List[List[float]] = [[xs[0]]]
    for value in xs[1:]:
        if value - clusters[-1][-1] > 30:
            clusters.append([value])
        else:
            clusters[-1].append(value)

    if len(clusters) == 1:
        return blocks

    centers = [sum(c) / len(c) for c in clusters]
    for block in blocks:
        if not block.bbox:
            block.column = 0
            continue
        x0 = block.bbox[0]
        block.column = min(range(len(centers)), key=lambda i: abs(centers[i] - x0))
    return blocks


def _order_blocks(blocks: List[Block], multi_column: bool) -> List[Block]:
    """Sort into reading order: column-major for multi-column layouts."""
    if multi_column:
        blocks.sort(
            key=lambda b: (
                b.column,
                b.bbox[1] if b.bbox else 0.0,
                b.bbox[0] if b.bbox else 0.0,
            )
        )
    else:
        blocks.sort(
            key=lambda b: (
                b.bbox[1] if b.bbox else 0.0,
                b.bbox[0] if b.bbox else 0.0,
            )
        )
    for idx, block in enumerate(blocks):
        block.order = idx
    return blocks


def _looks_multi_column(blocks: List[Block], page_width: Optional[float]) -> bool:
    if not blocks or not page_width or page_width <= 0:
        return False
    wide = [b for b in blocks if b.bbox and (b.bbox[2] - b.bbox[0]) > 0.45 * page_width]
    narrow = [b for b in blocks if b.bbox and (b.bbox[2] - b.bbox[0]) <= 0.45 * page_width]
    if len(narrow) < 3:
        return False
    if not wide:
        return True
    # Multi-column when narrow blocks outnumber full-width ones decisively.
    return len(narrow) > 2 * len(wide)


_HEADER_FOOTER_HINT = re.compile(
    r"^(page\s*\d+|\d+\s*$|doi:|https?://|arxiv:|preprint|received|accepted|"
    r"published|copyright|©|all rights reserved|第\s*\d+\s*页)",
    re.IGNORECASE,
)


def _flag_header_footer(blocks: List[Block], page_height: Optional[float]) -> List[Block]:
    """Mark obvious running heads/feet so callers can exclude them from body."""
    for block in blocks:
        text = block.text.strip()
        if not text:
            continue
        if _HEADER_FOOTER_HINT.match(text) and len(text) < 90:
            block.kind = "header_footer"
            continue
        if block.bbox and page_height and page_height > 0:
            top = block.bbox[1] / page_height
            bottom = block.bbox[3] / page_height
            if (top < 0.055 or bottom > 0.945) and len(text) < 90:
                block.kind = "header_footer"
    return blocks


# ----------------------------------------------------------------- PDF backends

def _extract_pdf_pymupdf(path: str, doc: Document) -> bool:
    fitz = available_backends().get("pymupdf")
    if fitz is None:
        return False
    try:
        pdf = fitz.open(path)
    except Exception as exc:
        doc.warnings.append(f"pymupdf failed to open: {exc}")
        return False

    doc.backend = "pymupdf"
    doc.page_count = pdf.page_count
    doc.metadata = dict(pdf.metadata or {})

    for pno in range(pdf.page_count):
        page = pdf.load_page(pno)
        width = float(page.rect.width)
        height = float(page.rect.height)
        raw = page.get_text("blocks") or []
        blocks: List[Block] = []
        for idx, item in enumerate(raw):
            if len(item) < 5:
                continue
            x0, y0, x1, y1, text = item[0], item[1], item[2], item[3], item[4]
            if not str(text).strip():
                continue
            blocks.append(
                Block(
                    text=str(text).strip(),
                    bbox=(float(x0), float(y0), float(x1), float(y1)),
                    page=pno + 1,
                    block_id=f"p{pno + 1}-b{idx}",
                )
            )
        multi = _looks_multi_column(blocks, width)
        if multi:
            doc._multi_column_pages.append(pno + 1)
        blocks = _cluster_columns(blocks)
        blocks = _order_blocks(blocks, multi)
        blocks = _flag_header_footer(blocks, height)
        doc.pages.append(blocks)

    pdf.close()
    return True


def _extract_pdf_pdfplumber(path: str, doc: Document) -> bool:
    pdfplumber = available_backends().get("pdfplumber")
    if pdfplumber is None:
        return False
    try:
        with pdfplumber.open(path) as pdf:
            doc.backend = "pdfplumber"
            doc.page_count = len(pdf.pages)
            for pno, page in enumerate(pdf.pages, start=1):
                width = float(page.width or 0)
                height = float(page.height or 0)
                blocks = []
                for idx, word in enumerate(page.extract_words() or []):
                    blocks.append(
                        Block(
                            text=word.get("text", ""),
                            bbox=(
                                float(word.get("x0", 0)),
                                float(word.get("top", 0)),
                                float(word.get("x1", 0)),
                                float(word.get("bottom", 0)),
                            ),
                            page=pno,
                            block_id=f"p{pno}-w{idx}",
                        )
                    )
                # pdfplumber gives words; regroup them into lines.
                blocks = _regroup_lines(blocks, pno)
                multi = _looks_multi_column(blocks, width)
                if multi:
                    doc._multi_column_pages.append(pno)
                blocks = _cluster_columns(blocks)
                blocks = _order_blocks(blocks, multi)
                blocks = _flag_header_footer(blocks, height)
                doc.pages.append(blocks)
        return True
    except Exception as exc:
        doc.warnings.append(f"pdfplumber failed: {exc}")
        return False


def _regroup_lines(words: List[Block], page: int) -> List[Block]:
    """Merge word boxes into line boxes by y proximity."""
    if not words:
        return []
    words = [w for w in words if w.text.strip()]
    words.sort(key=lambda b: (round(b.bbox[1] / 3) if b.bbox else 0, b.bbox[0] if b.bbox else 0))
    lines: List[Block] = []
    current: List[Block] = []
    last_y = None
    for word in words:
        y = word.bbox[1] if word.bbox else 0
        if last_y is None or abs(y - last_y) <= 3:
            current.append(word)
            last_y = y if last_y is None else last_y
        else:
            lines.append(_merge_line(current, page, len(lines)))
            current = [word]
            last_y = y
    if current:
        lines.append(_merge_line(current, page, len(lines)))
    return lines


def _merge_line(words: List[Block], page: int, idx: int) -> Block:
    words = sorted(words, key=lambda b: b.bbox[0] if b.bbox else 0)
    text = " ".join(w.text for w in words)
    boxes = [w.bbox for w in words if w.bbox]
    if boxes:
        bbox = (
            min(b[0] for b in boxes),
            min(b[1] for b in boxes),
            max(b[2] for b in boxes),
            max(b[3] for b in boxes),
        )
    else:
        bbox = None
    return Block(text=text, bbox=bbox, page=page, block_id=f"p{page}-l{idx}")


def _extract_pdf_pypdf(path: str, doc: Document) -> bool:
    pypdf = available_backends().get("pypdf")
    if pypdf is None:
        return False
    try:
        reader = pypdf.PdfReader(path)
        doc.backend = "pypdf"
        doc.page_count = len(reader.pages)
        try:
            doc.metadata = dict(reader.metadata or {})
        except Exception:
            doc.metadata = {}
        for pno, page in enumerate(reader.pages, start=1):
            try:
                text = page.extract_text() or ""
            except Exception as exc:
                doc.warnings.append(f"pypdf page {pno} failed: {exc}")
                text = ""
            paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
            if not paras and text.strip():
                paras = [line.strip() for line in text.splitlines() if line.strip()]
            blocks = [
                Block(text=p, page=pno, block_id=f"p{pno}-b{idx}")
                for idx, p in enumerate(paras)
            ]
            doc.pages.append(blocks)
        if doc.page_count and not any(doc.pages):
            doc.warnings.append(
                "pypdf returned no text: page may be scanned or use non-standard encoding"
            )
        return True
    except Exception as exc:
        doc.warnings.append(f"pypdf failed: {exc}")
        return False


def _extract_pdf_cli(path: str, doc: Document) -> bool:
    if not available_backends().get("pdftotext"):
        return False
    try:
        proc = subprocess.run(
            ["pdftotext", "-layout", "-enc", "UTF-8", path, "-"],
            capture_output=True,
            timeout=180,
            check=False,
        )
        text = proc.stdout.decode("utf-8", "replace")
    except Exception as exc:
        doc.warnings.append(f"pdftotext failed: {exc}")
        return False
    if not text.strip():
        return False
    doc.backend = "pdftotext-cli"
    pages = text.split("\f")
    for pno, page_text in enumerate(pages, start=1):
        paras = [p.strip() for p in re.split(r"\n\s*\n", page_text) if p.strip()]
        doc.pages.append(
            [Block(text=p, page=pno, block_id=f"p{pno}-b{i}") for i, p in enumerate(paras)]
        )
    doc.page_count = len(doc.pages)
    return True


# --------------------------------------------------------------- other formats

def _extract_docx(path: str, doc: Document) -> bool:
    docx = available_backends().get("python_docx")
    if docx is None:
        return False
    try:
        document = docx.Document(path)
    except Exception as exc:
        doc.warnings.append(f"python-docx failed: {exc}")
        return False
    doc.backend = "python-docx"
    blocks: List[Block] = []
    for idx, para in enumerate(document.paragraphs):
        text = (para.text or "").strip()
        if not text:
            continue
        style = ""
        try:
            style = (para.style.name or "").lower() if para.style else ""
        except Exception:
            style = ""
        kind = "text"
        if style.startswith("heading") or style.startswith("标题"):
            kind = "heading"
        elif style in ("title", "subtitle"):
            kind = "heading"
        blocks.append(
            Block(text=text, page=1, block_id=f"p1-b{idx}", kind=kind)
        )
    for t_idx, table in enumerate(document.tables):
        rows: List[str] = []
        for row in table.rows:
            cells = [(cell.text or "").strip().replace("\n", " ") for cell in row.cells]
            rows.append(" | ".join(cells))
        if rows:
            blocks.append(
                Block(
                    text="\n".join(rows),
                    page=1,
                    block_id=f"p1-t{t_idx}",
                    kind="table",
                )
            )
    doc.pages = [blocks]
    doc.page_count = 1
    return True


_MD_HEADING = re.compile(r"^(#{1,6})\s+(\S.*)$")


def _extract_text_file(path: str, doc: Document) -> bool:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except Exception as exc:
        doc.warnings.append(f"text read failed: {exc}")
        return False
    doc.backend = "plain-text"

    blocks: List[Block] = []
    buffer: List[str] = []
    idx = 0

    def flush() -> None:
        nonlocal idx, buffer
        chunk = "\n".join(buffer).strip()
        buffer = []
        if chunk:
            blocks.append(Block(text=chunk, page=1, block_id=f"p1-b{idx}", kind="text"))
            idx += 1

    for line in text.splitlines():
        heading = _MD_HEADING.match(line)
        if heading:
            flush()
            blocks.append(
                Block(
                    text=line.strip(),
                    page=1,
                    block_id=f"p1-b{idx}",
                    kind="heading",
                )
            )
            idx += 1
            continue
        if not line.strip():
            flush()
            continue
        buffer.append(line)
    flush()

    doc.pages = [blocks]
    doc.page_count = 1
    return True


def _extract_zip_office(path: str, doc: Document) -> bool:
    """Read text from an OOXML file without python-docx installed."""
    try:
        with zipfile.ZipFile(path) as zf:
            names = [n for n in zf.namelist() if n.endswith(".xml")]
            target = None
            for candidate in ("word/document.xml", "xl/sharedStrings.xml",
                              "ppt/slides/slide1.xml"):
                if candidate in names:
                    target = candidate
                    break
            if target is None:
                for name in names:
                    if "document" in name or "sharedStrings" in name:
                        target = name
                        break
            if target is None:
                return False
            xml = zf.read(target).decode("utf-8", "replace")
    except Exception as exc:
        doc.warnings.append(f"ooxml fallback failed: {exc}")
        return False
    texts = re.findall(r"<w:t[^>]*>(.*?)</w:t>", xml, re.S) or re.findall(
        r"<t[^>]*>(.*?)</t>", xml, re.S
    )
    joined = "\n".join(re.sub(r"<[^>]+>", "", t) for t in texts if t.strip())
    if not joined.strip():
        return False
    doc.backend = "ooxml-fallback"
    doc.pages = [[Block(text=p.strip(), page=1, block_id=f"p1-b{i}", kind="text")
                  for i, p in enumerate(joined.split("\n")) if p.strip()]]
    doc.page_count = 1
    doc.warnings.append("python-docx unavailable; structure fidelity is reduced")
    return True


# ------------------------------------------------------------------- entry point

# Extraction is the expensive step and several call sites want the same file
# (the pipeline, then the self-assessment pass that builds a quote corpus).
# Cache by path plus mtime and size so a second read is free but a changed file
# is never served stale.
_DOC_CACHE: Dict[str, Any] = {}


def _cache_key(path: str) -> Optional[str]:
    try:
        st = os.stat(path)
    except OSError:
        return None
    return f"{os.path.abspath(path)}|{int(st.st_mtime)}|{st.st_size}"


def extract_document(path: str) -> Document:
    """Extract any supported document into a uniform Document structure."""
    key = _cache_key(path)
    if key is not None and key in _DOC_CACHE:
        return _DOC_CACHE[key]
    doc = _extract_document_impl(path)
    if key is not None:
        _DOC_CACHE[key] = doc
    return doc


def _extract_document_impl(path: str) -> Document:
    doc = Document(path)
    if not os.path.isfile(path):
        doc.warnings.append(f"file not found: {path}")
        return doc

    ext = os.path.splitext(path)[1].lower()

    if ext == ".pdf":
        for backend in (
            _extract_pdf_pymupdf,
            _extract_pdf_pdfplumber,
            _extract_pdf_pypdf,
            _extract_pdf_cli,
        ):
            if backend(path, doc):
                break
        if not any(doc.pages):
            doc.warnings.append(
                "no text layer recovered; treat as scanned and route to OCR"
            )
        return doc

    if ext in (".docx", ".docm", ".dotx"):
        if _extract_docx(path, doc):
            return doc
        if _extract_zip_office(path, doc):
            return doc
        return doc

    if ext in (".tex", ".latex", ".bib", ".md", ".txt", ".json", ".yaml", ".yml",
               ".csv", ".tsv", ".py", ".r", ".m"):
        if ext in (".tex", ".latex"):
            return _extract_latex(path, doc)
        _extract_text_file(path, doc)
        return doc

    # Unknown extension: try text, then office zip.
    if _extract_text_file(path, doc):
        return doc
    if _extract_zip_office(path, doc):
        return doc
    doc.warnings.append(f"unsupported extension: {ext}")
    return doc


def _extract_latex(path: str, doc: Document) -> Document:
    """Split LaTeX into structure-aware blocks (sections, equations, tables)."""
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    doc.backend = "latex-source"
    doc.page_count = 1

    blocks: List[Block] = []
    pattern = re.compile(
        r"(\\(?:sub)*section\*?\{[^}]*\})"
        r"|(\\begin\{(equation|align|table|figure)\*?\}.*?\\end\{\3\*?\})",
        re.S,
    )
    cursor = 0
    idx = 0
    for match in pattern.finditer(text):
        if match.start() > cursor:
            chunk = text[cursor:match.start()].strip()
            if chunk:
                blocks.append(Block(text=chunk, page=1, block_id=f"p1-b{idx}"))
                idx += 1
        body = match.group(0)
        if match.group(1):
            kind = "heading"
        elif match.group(3) == "table":
            kind = "table"
        elif match.group(3) == "figure":
            kind = "figure"
        else:
            kind = "formula"
        blocks.append(Block(text=body, page=1, block_id=f"p1-b{idx}", kind=kind))
        idx += 1
        cursor = match.end()
    tail = text[cursor:].strip()
    if tail:
        blocks.append(Block(text=tail, page=1, block_id=f"p1-b{idx}"))

    doc.pages = [blocks]
    doc.metadata = {
        "packages": re.findall(r"\\usepackage(?:\[[^\]]*\])?\{([^}]+)\}", text),
        "documentclass": (
            re.findall(r"\\documentclass(?:\[[^\]]*\])?\{([^}]+)\}", text) or [""]
        )[0],
        "bib_entries": len(re.findall(r"@\w+\s*\{", text)),
        "labels": len(re.findall(r"\\label\{", text)),
        "refs": len(re.findall(r"\\(?:ref|eqref|cite)\{", text)),
        "equations": len(re.findall(r"\\begin\{(?:equation|align)", text)),
        "tables": len(re.findall(r"\\begin\{table", text)),
        "figures": len(re.findall(r"\\begin\{figure", text)),
    }
    return doc


def find_task_materials(roots: Optional[List[str]] = None) -> List[str]:
    """Locate candidate source files the case points at."""
    roots = roots or ["/input", "input", "/app/input", "."]
    exts = {".pdf", ".docx", ".tex", ".md", ".txt", ".csv", ".json", ".bib"}
    found: List[str] = []
    for root in roots:
        if not os.path.isdir(root):
            continue
        for dirpath, _dirnames, filenames in os.walk(root):
            for name in filenames:
                if os.path.splitext(name)[1].lower() in exts:
                    full = os.path.join(dirpath, name)
                    if full not in found:
                        found.append(full)
    return found
