"""Shared runtime for the product-arena skill series.

Modules:
    contract   -- contract-driven result assembly
    evidence   -- page/block anchors and honest uncertainty records
    extract    -- document extraction with backend probing and degradation
    materials  -- case material discovery and loading
    structure  -- section/paragraph/sentence helpers for reading tasks
    trace      -- ARM-compatible trace recording
    report     -- run orchestration, logging and result emission
"""

__all__ = ["contract", "evidence", "extract", "materials", "structure",
           "trace", "report"]
__version__ = "1.0.0"
