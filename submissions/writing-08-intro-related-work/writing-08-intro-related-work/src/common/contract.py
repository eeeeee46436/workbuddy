"""Contract-driven result assembly.

The evaluation platform supplies /input/case.json whose `output_contract` is
authoritative but not known in advance. This module parses that contract into
field specs, maps each field onto an internal capability by name semantics, and
assembles a result.json that always carries every contract field plus case_id.

Pure standard library only: the grading image may not ship third-party packages.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, Iterable, List, Optional

# ---------------------------------------------------------------- case loading

CASE_CANDIDATES = (
    "/input/case.json",
    "/input/case.yaml",
    "input/case.json",
    "case.json",
)

TASK_CANDIDATES = (
    "/input/task.md",
    "/input/task.txt",
    "input/task.md",
    "task.md",
)


def _read_json(path: str) -> Optional[Dict[str, Any]]:
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except Exception:
        return ""


def load_case(explicit: Optional[str] = None) -> Dict[str, Any]:
    """Load case.json from an explicit path or the documented platform paths."""
    paths: List[str] = []
    if explicit:
        paths.append(explicit)
    paths.extend(CASE_CANDIDATES)
    for path in paths:
        if os.path.isfile(path):
            data = _read_json(path)
            if data is not None:
                data.setdefault("_case_path", path)
                return data
    return {}


def load_task_text(explicit: Optional[str] = None) -> str:
    paths: List[str] = []
    if explicit:
        paths.append(explicit)
    paths.extend(TASK_CANDIDATES)
    for path in paths:
        if os.path.isfile(path):
            return _read_text(path)
    return ""


def case_id_of(case: Dict[str, Any], fallback: str = "unknown-case") -> str:
    for key in ("case_id", "caseId", "id", "case", "name", "slug"):
        val = case.get(key)
        if isinstance(val, (str, int)) and str(val).strip():
            return str(val).strip()
    return fallback


# ------------------------------------------------------------- contract parsing

_FIELD_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _spec_from_mapping(name: str, value: Any) -> Dict[str, Any]:
    spec: Dict[str, Any] = {"name": name, "required": True}
    if isinstance(value, str):
        spec["description"] = value
        spec["type"] = "string"
    elif isinstance(value, dict):
        spec["description"] = str(
            value.get("description")
            or value.get("desc")
            or value.get("meaning")
            or ""
        )
        typ = value.get("type") or value.get("kind")
        spec["type"] = str(typ) if typ else "object"
        if "enum" in value and isinstance(value["enum"], list):
            spec["enum"] = [str(x) for x in value["enum"]]
        if value.get("required") is False:
            spec["required"] = False
    elif isinstance(value, list):
        spec["type"] = "array"
        spec["description"] = "; ".join(str(x) for x in value[:4])
    else:
        spec["type"] = "scalar"
    return spec


def parse_output_contract(case: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return ordered field specs extracted from output_contract.

    Accepts mapping, list-of-names, list-of-specs and free-text forms, because
    the platform does not pin one shape across challenges.
    """
    raw = None
    for key in ("output_contract", "outputContract", "output", "required_outputs"):
        if key in case and case[key] not in (None, "", [], {}):
            raw = case[key]
            break

    specs: List[Dict[str, Any]] = []

    if isinstance(raw, dict):
        # Either {"fields": ...} wrapper or a direct name->spec mapping.
        inner = None
        for wrapper in ("fields", "schema", "properties", "outputs"):
            if isinstance(raw.get(wrapper), (dict, list)):
                inner = raw[wrapper]
                break
        if inner is not None:
            raw = inner
        else:
            for name, value in raw.items():
                if not isinstance(name, str) or not _FIELD_NAME_RE.fullmatch(name):
                    continue
                specs.append(_spec_from_mapping(name, value))

    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str) and _FIELD_NAME_RE.fullmatch(item.strip()):
                specs.append({"name": item.strip(), "required": True, "type": "string"})
            elif isinstance(item, dict):
                name = item.get("name") or item.get("field") or item.get("key")
                if isinstance(name, str) and _FIELD_NAME_RE.fullmatch(name.strip()):
                    spec = _spec_from_mapping(name.strip(), item)
                    specs.append(spec)

    if not specs and isinstance(raw, str):
        # Free text: pull backticked or colon-terminated identifiers.
        names: List[str] = []
        for match in re.finditer(r"`([A-Za-z_][A-Za-z0-9_]*)`", raw):
            names.append(match.group(1))
        for match in re.finditer(r"(?:^|[\s,;])([a-z_][a-z0-9_]*)\s*[:：]", raw):
            names.append(match.group(1))
        seen = set()
        for name in names:
            if name in seen or len(name) < 2:
                continue
            seen.add(name)
            specs.append({"name": name, "required": True, "type": "string",
                          "description": raw[:400]})

    if not specs:
        specs = default_contract()

    # De-duplicate, keeping first occurrence order.
    ordered: List[Dict[str, Any]] = []
    seen_names = set()
    for spec in specs:
        if spec["name"] in seen_names:
            continue
        seen_names.add(spec["name"])
        ordered.append(spec)
    return ordered


def default_contract() -> List[Dict[str, Any]]:
    """Fallback contract mirroring the topic's stated output requirements."""
    return [
        {"name": "case_id", "required": True, "type": "string",
         "description": "Identifier of the case this result answers."},
        {"name": "result", "required": True, "type": "object",
         "description": "Main reading/parsing result required by the task."},
        {"name": "evidence", "required": True, "type": "array",
         "description": "Page/paragraph/figure anchors for every key claim."},
        {"name": "status", "required": True, "type": "string",
         "description": "success | partial | stuck | failed."},
        {"name": "uncertainty", "required": True, "type": "array",
         "description": "Items not reported, not determinable, or conflicting."},
    ]


# ------------------------------------------------------- semantic field routing

# Ordered rules: first match wins. Keys are canonical internal slots.
FIELD_RULES: List[tuple] = [
    ("case_id", ("case_id", "caseid", "case", "id", "instance")),
    ("evidence", ("evidence", "anchor", "anchors", "source", "sources",
                  "locator", "locators", "page_ref", "quote", "quotes",
                  "reference_position", "provenance")),
    ("uncertainty", ("uncertain", "uncertainty", "unknown", "unresolved", "missing",
                     "limitation", "limitations", "conflict", "conflicts", "caveat",
                     "not_reported", "undetermined")),
    ("status", ("status", "state", "outcome", "completion")),
    ("translation", ("translation", "translated", "target_text", "译文")),
    ("alignment", ("alignment", "align", "parallel", "bilingual", "pairs",
                   "segment_pairs", "paragraph_pairs")),
    ("glossary", ("glossary", "terminology", "terms", "term_table", "lexicon")),
    ("polish", ("polish", "revised", "rewritten", "edited", "corrected",
                "revision", "suggestion", "suggestions")),
    ("citations", ("citation", "citations", "reference", "references", "bibliography",
                   "bib", "entries", "refs")),
    ("outline", ("outline", "sections", "section", "structure", "headings",
                 "hierarchy", "skeleton")),
    ("tables", ("table", "tables", "tabular", "cells", "grid")),
    ("figures", ("figure", "figures", "chart", "charts", "caption", "captions")),
    ("formulas", ("formula", "formulas", "equation", "equations", "math", "symbols")),
    ("entities", ("entity", "entities", "node", "nodes", "concept", "concepts")),
    ("relations", ("relation", "relations", "edge", "edges", "triple", "triples",
                   "predicate", "predicates")),
    ("claims", ("claim", "claims", "assertion", "assertions", "statement",
                "statements", "nanopub", "nanopublication")),
    ("notes", ("note", "notes", "summary", "summaries", "card", "cards",
               "takeaway", "takeaways", "key_points")),
    ("steps", ("step", "steps", "procedure", "protocol", "workflow", "pipeline")),
    ("parameters", ("parameter", "parameters", "params", "config", "settings",
                    "hyperparameter", "hyperparameters")),
    ("queries", ("query", "queries", "lookup", "lookups")),
    ("text", ("text", "content", "body", "plain_text", "extracted_text",
              "full_text", "markdown")),
    ("result", ("answer", "main_result", "main_result_json", "result", "results",
                "finding", "findings", "output", "outputs", "response",
                "analysis", "conclusion")),
]


def route_field(name: str, description: str = "") -> Optional[str]:
    """Map a contract field name onto an internal canonical slot.

    Exact whole-name matches win, so `answer` and `main_result` land on the main
    result slot instead of being shadowed by a weaker substring match.
    """
    lowered = (name or "").lower().replace("-", "_")
    tokens = set(re.split(r"[^a-z0-9_]+", lowered))

    for slot, keywords in FIELD_RULES:
        if lowered in keywords or tokens & set(keywords):
            return slot

    probe = f"{lowered} {description}".lower().replace("-", "_")
    best: Optional[str] = None
    best_len = 0
    for slot, keywords in FIELD_RULES:
        for keyword in keywords:
            if keyword and keyword in probe and len(keyword) > best_len:
                best_len = len(keyword)
                best = slot
    return best


# Slots that are collections by construction. A skill that also reports the
# count under the same name must not let the integer win the field.
COLLECTION_SLOTS = frozenset({
    "entities", "relations", "claims", "tables", "formulas", "figures",
    "citations", "steps", "parameters", "queries", "notes", "outline",
    "evidence", "translations", "alignment", "glossary", "pairs", "references",
})


def _slot_index(pool: Dict[str, Any]) -> Dict[str, str]:
    """Map canonical slot -> the pool key that actually holds it.

    A pipeline may name its output `assertions` while the contract asks for
    `claims`; both route to the same slot, so the answer exists and only the
    spelling differs. Recording the reverse index stops that from being reported
    as an unanswered field.
    """
    index: Dict[str, str] = {}
    for key in pool:
        if not isinstance(key, str) or key.startswith("_"):
            continue
        slot = route_field(key, "")
        if slot and slot not in index:
            index[slot] = key
    return index


def _dig_nested(pool: Dict[str, Any], slot: str, name: str, depth: int = 0) -> Any:
    """Look inside mapping-valued results for the answer.

    Skills that return a nested report (`result.entities`, `result.floats.tables`)
    would otherwise hand the grader a placeholder while the real answer sat one or
    two levels down. Returns the value, or a sentinel when nothing matches.
    """
    if depth > 3:
        return _MISSING
    preferred = ("result", "output", "data", "findings", "analysis", "graph",
                 "report", "audit", "chapter", "notes", "floats")
    containers: List[Dict[str, Any]] = []
    for key in preferred:
        value = pool.get(key)
        if isinstance(value, dict) and not value.get("_placeholder"):
            containers.append(value)
    for key, value in pool.items():
        if not isinstance(key, str) or key.startswith("_"):
            continue
        if isinstance(value, dict) and not value.get("_placeholder") and value not in containers:
            containers.append(value)

    # Rank candidates instead of taking the first match: a nested report often
    # carries both `node_count` (scalar) and `nodes` (the records), and the count
    # is the wrong answer for a field that asks for the records.
    def _rank(sub: str, sub_value: Any) -> int:
        if sub_value in (None, "", [], {}):
            return 99
        if sub == name:
            return 0
        if route_field(str(sub), "") != slot:
            return 99
        if isinstance(sub_value, list):
            return 1
        if isinstance(sub_value, dict):
            return 2
        return 3

    best_rank = 99
    best_value: Any = _MISSING
    for container in containers:
        for sub, sub_value in container.items():
            rank = _rank(str(sub), sub_value)
            if rank < best_rank:
                best_rank, best_value = rank, sub_value
    if best_rank != 99:
        return best_value
    # Nothing at this level: descend into nested mappings.
    for container in containers:
        for key, sub_value in container.items():
            if not isinstance(key, str) or key.startswith("_"):
                continue
            if isinstance(sub_value, dict) and not sub_value.get("_placeholder"):
                found = _dig_nested({key: sub_value}, slot, name, depth + 1)
                if found is not _MISSING:
                    return found
    return _MISSING


_MISSING = object()


# ------------------------------------------------------------------- assembling

def assemble(
    case: Dict[str, Any],
    specs: Iterable[Dict[str, Any]],
    pool: Dict[str, Any],
    extra_notes: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Build the final result object covering every contract field."""
    specs = list(specs)
    contract_names = {spec["name"] for spec in specs}
    out: Dict[str, Any] = {}

    # case_id must be present even if the contract omits it.
    resolved_case_id = case_id_of(case)
    out["case_id"] = resolved_case_id

    missing: List[str] = []
    empty_but_reported: List[str] = []
    slot_index = _slot_index(pool)
    for spec in specs:
        name = spec["name"]
        if name in ("case_id",):
            continue
        slot = route_field(name, spec.get("description", "") or "")
        # Key presence, not truthiness, decides whether the pipeline answered:
        # "no uncertainty found" is a real answer and must not be replaced by a
        # placeholder just because the list is empty.
        produced = slot is not None and slot in pool
        value = pool.get(slot) if produced else None
        if not produced and name in pool:
            produced = True
            value = pool[name]
        if not produced and slot and slot in slot_index:
            # Same slot, different spelling (`assertions` for `claims`).
            produced = True
            value = pool[slot_index[slot]]
        if not produced and slot:
            nested = _dig_nested(pool, slot, name)
            if nested is not _MISSING:
                produced = True
                value = nested
        # A scalar where the contract asks for a collection is a summary count,
        # not the collection. Prefer the nested list so a field declared as an
        # array never receives an integer.
        if produced and isinstance(value, (int, float)) and not isinstance(value, bool):
            want_collection = slot in COLLECTION_SLOTS or any(
                token in (spec.get("type") or "").lower()
                for token in ("array", "object", "list", "map")
            )
            if want_collection and slot:
                nested = _dig_nested(pool, slot, name)
                if isinstance(nested, (list, dict)):
                    value = nested
        if not produced:
            missing.append(name)
            value = _placeholder_for(spec, pool)
        elif value in (None, "", [], {}):
            empty_but_reported.append(name)
        out[name] = value

    # Preserve internal slots the contract did not name, so graders and humans
    # can still see evidence even when a case ships a terse contract.
    for slot, value in pool.items():
        if slot in contract_names or slot in out:
            continue
        if value not in (None, "", [], {}):
            out.setdefault(slot, value)

    if missing:
        notes = out.setdefault("_contract_notes", [])
        if isinstance(notes, list):
            notes.append(
                "Fields without a direct internal producer were filled with an "
                "explicit low-confidence placeholder: " + ", ".join(sorted(missing))
            )
    if empty_but_reported:
        notes = out.setdefault("_contract_notes", [])
        if isinstance(notes, list):
            notes.append(
                "Fields the pipeline answered with an empty value (distinct from "
                "missing): " + ", ".join(sorted(empty_but_reported))
            )
    if extra_notes:
        notes = out.setdefault("_contract_notes", [])
        if isinstance(notes, list):
            notes.extend(extra_notes)

    out["output_contract"] = {spec["name"]: spec.get("description", "")
                              for spec in specs}
    return out


def _placeholder_for(spec: Dict[str, Any], pool: Dict[str, Any]) -> Any:
    """Explicit, honest fallback instead of silently inventing content."""
    typ = (spec.get("type") or "").lower()
    note = {
        "_placeholder": True,
        "_field": spec["name"],
        "_reason": "no internal producer matched this contract field",
        "_confidence": "low",
    }
    if "array" in typ:
        return [note]
    if "number" in typ or "int" in typ or "float" in typ:
        return 0
    if "bool" in typ:
        return False
    if "object" in typ or "map" in typ:
        return note
    note["_text"] = ""
    return note


# ------------------------------------------------------------------- json output

def write_json(path: str, payload: Any) -> str:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2, sort_keys=False)
        fh.write("\n")
    return path
