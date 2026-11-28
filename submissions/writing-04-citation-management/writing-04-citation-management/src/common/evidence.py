"""Evidence anchoring.

Every key claim must be traceable to a page, block, character span or figure in
the source material. This module keeps anchors uniform across all ten skills so
the grader can verify claims the same way regardless of topic.

Pure standard library only.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, Iterable, List, Optional

_SENT_SPLIT = re.compile(r"(?<=[.!?。！？])\s+|\n{2,}")
_WS = re.compile(r"\s+")


def normalize(text: str) -> str:
    """Collapse whitespace so quotes match across line wrapping."""
    return _WS.sub(" ", (text or "").replace("\u00ad", "")).strip()


def short_hash(text: str) -> str:
    return hashlib.sha1(normalize(text).encode("utf-8", "replace")).hexdigest()[:12]


class Anchor:
    """A single verifiable location in the source material."""

    __slots__ = (
        "source_file", "page", "block_id", "section", "char_start", "char_end",
        "quote", "kind", "confidence",
    )

    def __init__(
        self,
        source_file: str,
        page: Optional[int] = None,
        block_id: Optional[str] = None,
        section: Optional[str] = None,
        char_start: Optional[int] = None,
        char_end: Optional[int] = None,
        quote: str = "",
        kind: str = "text",
        confidence: str = "high",
    ) -> None:
        self.source_file = source_file
        self.page = page
        self.block_id = block_id or (f"p{page}" if page else None)
        self.section = section
        self.char_start = char_start
        self.char_end = char_end
        self.quote = normalize(quote)[:500]
        self.kind = kind
        self.confidence = confidence

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "source": self.source_file,
            "kind": self.kind,
            "confidence": self.confidence,
        }
        if self.page is not None:
            data["page"] = self.page
        if self.block_id:
            data["block_id"] = self.block_id
        if self.section:
            data["section"] = self.section
        if self.char_start is not None:
            data["char_start"] = self.char_start
        if self.char_end is not None:
            data["char_end"] = self.char_end
        if self.quote:
            data["quote"] = self.quote
            data["quote_hash"] = short_hash(self.quote)
        return data


class EvidenceBook:
    """Collects anchors, de-duplicates them, and reports coverage gaps."""

    def __init__(self) -> None:
        self._anchors: List[Anchor] = []
        self._seen: set = set()
        self._missing: List[Dict[str, str]] = []

    def add(self, anchor: Anchor) -> Anchor:
        key = (
            anchor.source_file,
            anchor.page,
            anchor.block_id,
            anchor.quote[:120] if anchor.quote else "",
        )
        if key in self._seen:
            return anchor
        self._seen.add(key)
        self._anchors.append(anchor)
        return anchor

    def add_text(
        self,
        source_file: str,
        text: str,
        page: Optional[int] = None,
        section: Optional[str] = None,
        block_id: Optional[str] = None,
        kind: str = "text",
        confidence: str = "high",
    ) -> Anchor:
        return self.add(
            Anchor(
                source_file=source_file,
                page=page,
                block_id=block_id,
                section=section,
                quote=text,
                kind=kind,
                confidence=confidence,
            )
        )

    def record_missing(self, item: str, reason: str, where: str = "") -> None:
        """Record something the material does not state, instead of guessing."""
        entry = {"item": item, "reason": reason, "confidence": "low"}
        if where:
            entry["location"] = where
        self._missing.append(entry)

    @property
    def missing(self) -> List[Dict[str, str]]:
        return list(self._missing)

    def to_list(self) -> List[Dict[str, Any]]:
        return [a.to_dict() for a in self._anchors]

    def by_page(self) -> Dict[int, int]:
        counts: Dict[int, int] = {}
        for anchor in self._anchors:
            if anchor.page is not None:
                counts[anchor.page] = counts.get(anchor.page, 0) + 1
        return counts

    def stats(self) -> Dict[str, Any]:
        pages = self.by_page()
        return {
            "anchor_count": len(self._anchors),
            "pages_with_anchors": len(pages),
            "page_span": [min(pages), max(pages)] if pages else [],
            "missing_count": len(self._missing),
        }

    def __len__(self) -> int:
        return len(self._anchors)


def split_sentences(text: str) -> List[str]:
    parts = [p.strip() for p in _SENT_SPLIT.split(text or "") if p and p.strip()]
    return parts


def locate(
    haystack: str,
    needle: str,
    window: int = 60,
) -> Optional[Dict[str, Any]]:
    """Find a quote inside a block and return its span plus context."""
    if not needle:
        return None
    normalized_hay = normalize(haystack)
    normalized_needle = normalize(needle)
    pos = normalized_hay.find(normalized_needle)
    if pos < 0:
        # Retry on a trimmed prefix, which survives minor extraction noise.
        for cut in (80, 50, 30, 16):
            if len(normalized_needle) > cut:
                probe = normalized_needle[:cut]
                pos = normalized_hay.find(probe)
                if pos >= 0:
                    normalized_needle = probe
                    break
    if pos < 0:
        return None
    end = pos + len(normalized_needle)
    return {
        "char_start": pos,
        "char_end": end,
        "context": normalized_hay[max(0, pos - window): min(len(normalized_hay), end + window)],
    }


def merge_uncertainty(
    book: EvidenceBook,
    extra: Optional[Iterable[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Combine recorded gaps with caller-supplied uncertainty entries."""
    merged: List[Dict[str, Any]] = list(book.missing)
    for item in extra or []:
        if isinstance(item, dict) and item:
            merged.append(item)
        elif isinstance(item, str) and item.strip():
            merged.append({"item": item.strip(), "reason": "reported by pipeline"})
    # Stable de-duplication by rendered content.
    out: List[Dict[str, Any]] = []
    seen = set()
    for entry in merged:
        key = repr(sorted((str(k), str(v)) for k, v in entry.items()))
        if key in seen:
            continue
        seen.add(key)
        out.append(entry)
    return out
