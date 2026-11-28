"""Editable deliverables written next to result.json.

Every topic in this series asks for a usable artifact — a reconstructed document,
a revised manuscript, a formatted bibliography, a chapter draft — not only a JSON
summary. This module materialises those artifacts and records them in the result
so a reviewer can open them directly.

Pure standard library only. Writing must never abort the run: the JSON result is
the contract, the artifact is the deliverable, and a read-only output directory
should degrade to a recorded warning rather than a crash.
"""

from __future__ import annotations

import hashlib
import os
from typing import Any, Dict, List


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write(
    out_root: str,
    filename: str,
    text: str,
    kind: str = "document",
    description: str = "",
) -> Dict[str, Any]:
    """Write one deliverable and return its record.

    The record carries a digest so a reviewer can confirm the file they opened is
    the file this run produced.
    """
    text = text if text.endswith("\n") else text + "\n"
    record: Dict[str, Any] = {
        "path": filename,
        "kind": kind,
        "description": description,
        "bytes": len(text.encode("utf-8")),
        "lines": text.count("\n"),
        "sha256": _sha256(text),
        "written": False,
    }
    try:
        os.makedirs(out_root, exist_ok=True)
        full = os.path.join(out_root, filename)
        parent = os.path.dirname(full)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(full, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        record["written"] = True
    except OSError as exc:
        record["error"] = str(exc)
    return record


def table_to_markdown(header: List[str], rows: List[List[str]], caption: str = "") -> str:
    """Render a table as a pipe table, padding ragged rows rather than dropping."""
    header = [str(cell or "").replace("|", "\\|").strip() for cell in (header or [])]
    width = max([len(header)] + [len(row) for row in rows]) if (header or rows) else 0
    if width == 0:
        return ""
    if not header:
        header = ["" for _ in range(width)]
    lines = []
    if caption:
        lines.append(f"**{caption.strip()}**")
        lines.append("")
    lines.append("| " + " | ".join(header + [""] * (width - len(header))) + " |")
    lines.append("|" + "|".join(["---"] * width) + "|")
    for row in rows:
        cells = [str(cell or "").replace("|", "\\|").strip() for cell in row]
        cells += [""] * (width - len(cells))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def join_sections(blocks: List[str]) -> str:
    """Join markdown blocks with exactly one blank line between them."""
    cleaned = [block.strip("\n") for block in blocks if block and block.strip()]
    return "\n\n".join(cleaned) + "\n"
