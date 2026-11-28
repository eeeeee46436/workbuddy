"""Case material discovery.

case.json does not pin one key for its inputs across challenges, so this module
searches every plausible shape (explicit lists, nested dicts, bare strings) and
then falls back to scanning the documented input roots. Paths are resolved
against the case file's own directory, the input root, and the CWD.

Pure standard library only.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, Iterable, List, Optional

from . import extract

MATERIAL_KEYS = (
    "materials", "material", "files", "file", "inputs", "input", "sources",
    "source", "attachments", "attachment", "documents", "document", "docs",
    "paper", "papers", "pdf", "pdfs", "resources", "assets", "artifacts_in",
)

_DOC_EXTS = {
    ".pdf", ".docx", ".docm", ".dotx", ".tex", ".latex", ".bib", ".md", ".txt",
    ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml", ".html", ".htm", ".rtf",
    ".pptx", ".xlsx",
    # LaTeX project files: a build cannot be audited without the log, and the
    # class/style files tell us which template the source is written against.
    ".log", ".cls", ".sty", ".ltx", ".bbl", ".aux", ".toc", ".out", ".eps",
}


def _is_doc_path(value: str) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    ext = os.path.splitext(value.strip())[1].lower()
    return ext in _DOC_EXTS


def _walk_values(node: Any, depth: int = 0) -> Iterable[str]:
    """Yield every string leaf that looks like a document path."""
    if depth > 6:
        return
    if isinstance(node, str):
        if _is_doc_path(node):
            yield node.strip()
        return
    if isinstance(node, dict):
        for key, value in node.items():
            if isinstance(key, str) and _is_doc_path(key) and value in (True, 1, "true"):
                yield key.strip()
                continue
            for leaf in _walk_values(value, depth + 1):
                yield leaf
        return
    if isinstance(node, (list, tuple, set)):
        for item in node:
            for leaf in _walk_values(item, depth + 1):
                yield leaf


def _candidate_roots(case: Dict[str, Any]) -> List[str]:
    roots: List[str] = []
    case_path = case.get("_case_path")
    if case_path:
        roots.append(os.path.dirname(os.path.abspath(case_path)))
    roots.extend(["/input", "input", "/app/input", os.getcwd()])
    seen: List[str] = []
    for root in roots:
        if root and root not in seen and os.path.isdir(root):
            seen.append(root)
    return seen


def _resolve(path: str, roots: List[str]) -> Optional[str]:
    if os.path.isabs(path) and os.path.isfile(path):
        return path
    candidates = [path]
    for root in roots:
        candidates.append(os.path.join(root, path))
        candidates.append(os.path.join(root, os.path.basename(path)))
    for candidate in candidates:
        if os.path.isfile(candidate):
            return os.path.abspath(candidate)
    return None


def material_paths(case: Dict[str, Any], task_text: str = "") -> List[str]:
    """Return resolved, de-duplicated material paths for this case."""
    roots = _candidate_roots(case)
    collected: List[str] = []

    # 1) Structured keys first.
    for key in MATERIAL_KEYS:
        if key in case:
            for leaf in _walk_values(case[key]):
                resolved = _resolve(leaf, roots)
                if resolved and resolved not in collected:
                    collected.append(resolved)

    # 2) Any document-looking string anywhere in the case object.
    if not collected:
        for leaf in _walk_values(case):
            resolved = _resolve(leaf, roots)
            if resolved and resolved not in collected:
                collected.append(resolved)

    # 3) Paths mentioned in task.md.
    if not collected and task_text:
        for token in re.findall(r"[A-Za-z0-9_./\\-]+\.(?:pdf|docx|tex|bib|md|csv|txt)",
                                task_text, re.IGNORECASE):
            resolved = _resolve(token, roots)
            if resolved and resolved not in collected:
                collected.append(resolved)

    # 4) Last resort: scan the input roots, skipping our own outputs.
    if not collected:
        for path in extract.find_task_materials(roots):
            base = os.path.basename(path).lower()
            if base in ("case.json", "task.md", "task.txt", "result.json"):
                continue
            if "/output/" in path.replace("\\", "/") or "/work/" in path.replace("\\", "/"):
                continue
            if path not in collected:
                collected.append(path)

    return collected


def load_materials(
    case: Dict[str, Any],
    task_text: str = "",
    limit: int = 8,
) -> List[extract.Document]:
    """Extract up to `limit` materials into Document objects."""
    docs: List[extract.Document] = []
    for path in material_paths(case, task_text)[:limit]:
        docs.append(extract.extract_document(path))
    return docs


def primary_document(docs: List[extract.Document]) -> Optional[extract.Document]:
    """Pick the richest document as the main source."""
    if not docs:
        return None
    def score(doc: extract.Document) -> tuple:
        chars = sum(len(b.text) for b in doc.all_blocks())
        return (chars, doc.page_count)
    return max(docs, key=score)


def describe_materials(docs: List[extract.Document]) -> List[Dict[str, Any]]:
    """Compact inventory used in result payloads and logs."""
    inventory: List[Dict[str, Any]] = []
    for doc in docs:
        stats = doc.stats()
        inventory.append({
            "name": doc.name,
            "backend": stats["backend"],
            "pages": stats["pages"],
            "blocks": stats["blocks"],
            "chars": stats["chars"],
            "multi_column_pages": stats["multi_column_pages"],
            "warnings": stats["warnings"],
        })
    return inventory


def case_notes(case: Dict[str, Any]) -> Dict[str, Any]:
    """Flatten free-form case instructions a pipeline may need to honour."""
    notes: Dict[str, Any] = {}
    for key in ("notes", "instructions", "requirements", "constraints", "options",
                "params", "parameters", "settings", "config"):
        if key in case and case[key] not in (None, "", [], {}):
            notes[key] = case[key]
    return notes


def dump_case(case: Dict[str, Any], path: str) -> str:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(case, fh, ensure_ascii=False, indent=2)
    return path
