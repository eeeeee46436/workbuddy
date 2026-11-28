"""Document structure helpers shared by the reading-oriented skills.

Turns a Document into section-scoped paragraphs, which is the unit most reading
tasks need: translate a section, summarise a section, mine claims from a section,
or anchor a note to a section.

Pure standard library only.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterator, List, Optional, Tuple

from . import evidence

EN_SECTION = re.compile(
    r"^(?:(?P<num>\d+(?:\.\d+){0,3})\.?\s+)?"
    r"(?P<title>abstract|introduction|background|related work|methods?|"
    r"materials? and methods?|experimental(?: section)?|results?|"
    r"discussion|conclusions?|summary|references|bibliography|"
    r"acknowledg(?:e)?ments?|appendix|supplementary)\b",
    re.IGNORECASE,
)

ZH_SECTION = re.compile(
    r"^(?P<num>[一二三四五六七八九十]+[、.]|\d+(?:\.\d+){0,3}\s*)?"
    r"(?P<title>摘要|引言|前言|背景|相关工作|研究方法|方法|材料与方法|"
    r"实验|结果|讨论|结论|总结|参考文献|致谢|附录|补充材料)"
)

HEADING_KINDS = ("heading", "title", "subtitle")

_SENT_SPLIT = re.compile(r"(?<=[.!?。！？])\s+|(?<=[;；])\s+")
_REF_HEADING = re.compile(r"^(references|bibliography|参考文献)\s*$", re.IGNORECASE)


def plain(text: str) -> str:
    """Strip a markdown heading prefix."""
    return re.sub(r"^#{1,6}\s*", "", (text or "").strip())


def clean_heading(text: str) -> str:
    text = plain(text)
    text = re.sub(r"^\d+(?:\.\d+)*\.?\s*", "", text)
    text = re.sub(r"^[一二三四五六七八九十]+[、.]\s*", "", text)
    return text.strip() or "Untitled"


def classify_heading(block: Any) -> Tuple[bool, int, str]:
    """Return (is_heading, level, title) for one block."""
    text = block.text.strip()
    md = re.match(r"^(#{1,6})\s+(.*)$", text)
    md_level = len(md.group(1)) if md else 0
    if md:
        text = md.group(2).strip()

    if getattr(block, "kind", "") in HEADING_KINDS:
        if md_level:
            return True, md_level, text
        match = EN_SECTION.match(text) or ZH_SECTION.match(text)
        level = 1
        if match and match.groupdict().get("num"):
            level = len([p for p in re.split(r"[.、]", match.group("num")) if p.strip()])
        return True, max(level, 1), text

    if not text or len(text) > 160:
        return False, 0, text

    match = EN_SECTION.match(text) or ZH_SECTION.match(text)
    if match:
        num = match.groupdict().get("num") or ""
        level = len([p for p in re.split(r"[.、]", num) if p.strip()]) if num else 1
        return True, max(level, 1), text

    if re.match(r"^\d+(?:\.\d+){0,3}\s+\S{2,60}$", text) and not text.endswith((".", "。", ",")):
        level = len(text.split(" ")[0].split("."))
        return True, max(level, 1), text

    return False, 0, text


def blocks_of(doc: Any, include_running: bool = False) -> List[Any]:
    out = []
    for block in doc.all_blocks():
        if not block.text.strip():
            continue
        if not include_running and block.kind == "header_footer":
            continue
        out.append(block)
    return out


def section_outline(doc: Any, book: Optional[evidence.EvidenceBook] = None) -> List[Dict[str, Any]]:
    """Flat list of headings with level, page and parent title."""
    nodes: List[Dict[str, Any]] = []
    stack: List[Dict[str, Any]] = []
    for page_no, page_blocks in enumerate(doc.pages, start=1):
        for block in page_blocks:
            if block.kind == "header_footer":
                continue
            is_head, level, title = classify_heading(block)
            if not is_head:
                continue
            node: Dict[str, Any] = {
                "title": clean_heading(title),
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
            if book is not None:
                book.add_text(doc.name, block.text[:300], page=page_no,
                              section=node["title"], block_id=block.block_id,
                              kind="heading")
    return nodes


def sections(doc: Any) -> List[Dict[str, Any]]:
    """Group body blocks under their nearest heading."""
    groups: List[Dict[str, Any]] = []
    current: Dict[str, Any] = {
        "title": "__preamble__",
        "level": 0,
        "page": 1,
        "blocks": [],
    }
    groups.append(current)

    for page_no, page_blocks in enumerate(doc.pages, start=1):
        for block in page_blocks:
            if block.kind == "header_footer" or not block.text.strip():
                continue
            is_head, level, title = classify_heading(block)
            if is_head:
                current = {
                    "title": clean_heading(title),
                    "level": level,
                    "page": page_no,
                    "heading_block_id": block.block_id,
                    "blocks": [],
                }
                groups.append(current)
                continue
            current["blocks"].append(block)

    # Drop an empty preamble so callers do not have to special-case it.
    if not groups[0]["blocks"]:
        groups = groups[1:]
    return groups


def sections_tree(doc: Any) -> List[Dict[str, Any]]:
    """Nest ``sections()`` by heading level.

    ``sections()`` closes a group at the *next* heading of any level, so a
    "Methods" group whose paragraphs live under "3.1 / 3.2 / 3.3" comes back
    empty. Real papers put nearly all of their body text there, so reading
    tasks must be able to ask for a section *including* its subsections.
    """
    groups = sections(doc)
    roots: List[Dict[str, Any]] = []
    stack: List[Dict[str, Any]] = []
    for group in groups:
        node = dict(group)
        node["children"] = []
        if node.get("title") == "__preamble__":
            # Title/authors precede the first heading. Keep the blocks visible
            # as their own root, but never let the rest of the paper nest
            # underneath it.
            node["level"] = 0
            roots.append(node)
            stack = []
            continue
        node["level"] = node.get("level") or 1
        # A flat document (every heading at the same level) must not nest into
        # a single chain, so only pop while the stack is deeper-or-equal.
        while stack and stack[-1]["level"] >= node["level"]:
            stack.pop()
        if stack:
            stack[-1]["children"].append(node)
        else:
            roots.append(node)
        stack.append(node)
    return roots


def with_subsections(node: Dict[str, Any]) -> Dict[str, Any]:
    """Return a copy of ``node`` whose ``blocks`` include every descendant."""
    merged = dict(node)
    blocks = list(node.get("blocks", []))
    subsections: List[Dict[str, Any]] = []

    def walk(current: Dict[str, Any]) -> None:
        for child in current.get("children", []) or []:
            subsections.append({
                "title": child.get("title"),
                "level": child.get("level"),
                "page": child.get("page"),
                "block_id": child.get("heading_block_id"),
            })
            blocks.extend(child.get("blocks", []))
            walk(child)

    walk(node)
    merged["blocks"] = blocks
    merged["subsections"] = subsections
    return merged


def find_section(
    doc: Any,
    pattern: "re.Pattern[str]",
    merge_subsections: bool = True,
) -> Optional[Dict[str, Any]]:
    """First section at any depth whose title matches ``pattern``."""
    found: List[Dict[str, Any]] = []

    def walk(node: Dict[str, Any]) -> None:
        if not found and pattern.search(node.get("title") or ""):
            found.append(node)
        for child in node.get("children", []) or []:
            walk(child)

    for root in sections_tree(doc):
        walk(root)
        if found:
            break
    if not found:
        return None
    return with_subsections(found[0]) if merge_subsections else dict(found[0])


def iter_sections(doc: Any, skip_preamble: bool = True) -> Iterator[Dict[str, Any]]:
    """Every section node, depth first, in reading order.

    ``sections_tree`` returns roots only, which for a paper with a title heading
    is a single node containing the whole document. Callers that need one entry
    per section must walk the tree instead of iterating its roots.
    """
    def walk(node: Dict[str, Any]) -> Iterator[Dict[str, Any]]:
        yield node
        for child in node.get("children", []) or []:
            yield from walk(child)

    for root in sections_tree(doc):
        if skip_preamble and root.get("title") == "__preamble__":
            continue
        yield from walk(root)


def largest_body_section(doc: Any) -> Optional[Dict[str, Any]]:
    """Fallback for heading-less extractions: the longest non-reference section.

    Container headings (a paper title, or "Methods" wrapping 3.1-3.4) are
    skipped so the fallback does not simply hand back the whole document.
    """
    roots = sections_tree(doc)
    real = [n for n in roots if n.get("title") != "__preamble__"]

    if not real:
        # No heading was detected anywhere: one flat body of text.
        for node in roots:
            candidate = with_subsections(node)
            if candidate.get("blocks"):
                return candidate
        return None

    best: Optional[Dict[str, Any]] = None
    best_len = 0

    def walk(node: Dict[str, Any]) -> None:
        nonlocal best, best_len
        children = node.get("children") or []
        if not children and not _REF_HEADING.match(node.get("title") or ""):
            size = sum(len(b.text) for b in node.get("blocks", []))
            if size > best_len:
                best, best_len = with_subsections(node), size
        for child in children:
            walk(child)

    for node in real:
        walk(node)
    if best is None:
        for node in real:
            candidate = with_subsections(node)
            size = sum(len(b.text) for b in candidate["blocks"])
            if size > best_len:
                best, best_len = candidate, size
    return best


def paragraphs(doc: Any) -> List[Dict[str, Any]]:
    """Flat paragraph list with section and page context."""
    out: List[Dict[str, Any]] = []
    for group in sections(doc):
        for block in group["blocks"]:
            text = block.text.strip()
            if not text:
                continue
            out.append({
                "text": text,
                "page": block.page,
                "block_id": block.block_id,
                "section": group["title"],
                "kind": block.kind,
            })
    return out


def sentences(text: str) -> List[str]:
    return [s.strip() for s in _SENT_SPLIT.split(text or "") if s and s.strip()]


def iter_sentences(doc: Any) -> Iterator[Dict[str, Any]]:
    """Yield sentences with their page/block/section provenance."""
    for group in sections(doc):
        for block in group["blocks"]:
            for index, sentence in enumerate(sentences(block.text)):
                yield {
                    "text": sentence,
                    "page": block.page,
                    "block_id": block.block_id,
                    "section": group["title"],
                    "index": index,
                }


def references_entries(doc: Any) -> List[Dict[str, Any]]:
    """Collect bibliography entries following a References heading."""
    entries: List[Dict[str, Any]] = []
    in_refs = False
    for page_no, page_blocks in enumerate(doc.pages, start=1):
        for block in page_blocks:
            text = block.text.strip()
            if not text:
                continue
            head = plain(text)
            if _REF_HEADING.match(head):
                in_refs = True
                continue
            if not in_refs:
                continue
            if re.match(r"^(appendix|supplementary|附录)\b", head, re.IGNORECASE):
                in_refs = False
                continue
            for line in text.splitlines():
                line = line.strip()
                if len(line) < 12:
                    continue
                if re.search(r"(doi:\s*10\.\d{4,9}/\S+|^\s*\[\d+\]\s+\S+|^\s*\d+\.\s+[A-Z])", line):
                    entries.append({
                        "index": len(entries) + 1,
                        "text": " ".join(line.split())[:400],
                        "page": page_no,
                        "block_id": block.block_id,
                        "doi": _doi(line),
                    })
    return entries


def _doi(text: str) -> Optional[str]:
    match = re.search(r"(10\.\d{4,9}/[-._;()/:A-Za-z0-9]+)", text)
    return match.group(1) if match else None


def body_text(doc: Any, with_page_markers: bool = True) -> str:
    lines: List[str] = []
    for page_no, page_blocks in enumerate(doc.pages, start=1):
        kept = [b for b in page_blocks if b.kind != "header_footer" and b.text.strip()]
        if not kept:
            continue
        if with_page_markers:
            lines.append(f"<!-- page {page_no} -->")
        lines.extend(b.text for b in kept)
    return "\n".join(lines)


def language_of(text: str) -> str:
    """Coarse language guess used to decide translation direction."""
    sample = text[:4000]
    chinese = len(re.findall(r"[\u4e00-\u9fff]", sample))
    latin = len(re.findall(r"[A-Za-z]", sample))
    if chinese > latin * 0.3:
        return "zh"
    return "en"


def word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z]+|[\u4e00-\u9fff]", text or ""))


def clip(text: str, limit: int) -> str:
    cleaned = " ".join((text or "").split())
    return cleaned if len(cleaned) <= limit else cleaned[:limit] + "…"
