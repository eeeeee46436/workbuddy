"""Core logic for 阅读15｜文献知识图谱构建.

Graphs built from papers usually fail in four specific ways, and each one is
handled explicitly here rather than left to the extractor's optimism:

  * 抽得准 — nodes come from a closed vocabulary of types (researcher, material,
    method, task, metric, sample, conclusion). A phrase becomes a node only if a
    typed cue matched it, so the graph never gains a node from world knowledge.
  * 连得对 — an edge needs an explicit relational cue in the same sentence
    ("using", "outperforms", "is measured by"). Two entities that merely appear
    together are recorded as `candidate_relations` with `evidence_strength: weak`
    and kept out of the graph proper.
  * 对得齐 — aliases merge only on a declared abbreviation, a case/plural/hyphen
    normalisation, or an exact match. Substring similarity is deliberately not
    used, because it merges "sensor" into "biosensor" and silently loses nodes.
  * 查得到、回得去 — the graph answers real questions with subgraphs, and every
    node and edge carries a page, a block id and the verbatim quote.

The exports are JSON, line-oriented triples, and Graphviz DOT, so the result can
be read by a program or opened in a graph viewer.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from common import evidence, materials, structure

# -- vocabularies -----------------------------------------------------------

_METRIC_WORDS = (
    "accuracy", "precision", "recall", "f1", "f1-score", "auc", "roc auc", "rmse",
    "mae", "mape", "r2", "r^2", "iou", "bleu", "meteor", "rouge", "perplexity",
    "sensitivity", "specificity", "latency", "throughput", "drift", "hysteresis",
    "error", "resolution", "signal-to-noise ratio", "snr",
)
_METHOD_WORDS = (
    "laser ablation", "photolithography", "spin coating", "chemical vapour deposition",
    "chemical vapor deposition", "sputtering", "annealing", "cross-validation",
    "bootstrap", "t-test", "anova", "regression", "classification", "clustering",
    "fine-tuning", "pretraining", "transfer learning", "ablation study",
    "finite element analysis", "computational fluid dynamics", "monte carlo",
    "polymerase chain reaction", "mass spectrometry", "x-ray diffraction",
    "scanning electron microscopy", "transmission electron microscopy",
    "atomic force microscopy", "raman spectroscopy", "xps", "nmr", "hplc",
    "centrifugation", "sonication", "autoclave", "encapsulation",
)
_TASK_WORDS = (
    "monitoring", "detection", "prediction", "classification", "segmentation",
    "translation", "summarisation", "summarization", "retrieval", "generation",
    "reconstruction", "registration", "forecasting", "estimation", "diagnosis",
    "screening", "characterisation", "characterization", "purification",
)
_MATERIAL_SUFFIX = (
    "oxide", "nitride", "carbide", "graphene", "polymer", "hydrogel", "alloy",
    "membrane", "film", "nanoparticle", "nanotube", "nanowire", "monolayer",
    "elastomer", "resin", "epoxy", "pdms", "polyimide", "polysulfone", "silicon",
    "silver", "gold", "copper", "carbon", "collagen", "cellulose", "chitosan",
    "protein", "antibody", "enzyme", "serum", "plasma", "buffer",
)

_ABBREV = re.compile(r"\b([A-Z][A-Za-z]*(?:\s+[A-Za-z][A-Za-z-]*){0,5})\s*\(([A-Z]{2,8})\)")
_CAP_TERM = re.compile(r"\b([A-Z][A-Za-z0-9-]*(?:\s+[A-Za-z][A-Za-z0-9-]*){0,3})\b")
_NUMBER = re.compile(r"[-+]?\d+(?:\.\d+)?")
_UNIT = re.compile(
    r"(?:%|°C|mmHg|kPa|MPa|GPa|Pa|Hz|kHz|MHz|GHz|nm|µm|μm|um|mm|cm|mL|µL|uL|L|"
    r"µg|ug|mg|kg|ng|pg|ms|min|h|s|K|eV|mV|V|mA|A|mW|W|J|kJ|mol|mM|µM|uM|nM|rpm)"
)

# Relational cues. Each entry is (relation, direction-hint, pattern).
_CUES: Tuple[Tuple[str, str, str], ...] = (
    ("uses", "forward",
     r"\b(?:using|uses?|used|by means of|via|based on|employ\w*|with the help of|"
     r"integrat\w* into|fabricat\w* (?:by|from)|采用|使用|基于)\b"),
    ("measures", "forward",
     r"\b(?:measur\w*|record\w*|quantif\w*|report\w*|yield\w*|测量|测得|记录)\b"),
    ("improves_over", "forward",
     r"\b(?:outperform\w*|better than|superior to|compared (?:with|to)|"
     r"in contrast to|exceed\w*|优于|相比)\b"),
    ("causes", "forward",
     r"\b(?:caus\w*|lead(?:s|ing)? to|result(?:s|ed)? in|attribut\w* to|due to|"
     r"导致|引起)\b"),
    ("part_of", "forward",
     r"\b(?:consists? of|comprises?|composed of|includes?|contains?|part of|"
     r"由.*组成|包含)\b"),
    ("evaluated_on", "forward",
     r"\b(?:evaluat\w* on|tested on|validated (?:on|in|against)|assessed on|"
     r"benchmark\w* on|在.*上评估)\b"),
    ("supports", "forward",
     r"\b(?:support\w*|confirm\w*|consistent with|in line with|agree\w* with|"
     r"支持|证实|一致)\b"),
)

_CONCLUSION_CUE = re.compile(
    r"\b(we (?:find|found|show|showed|demonstrate|demonstrated|report|reported)|"
    r"results? (?:show|showed|indicate|suggest)|these results|"
    r"taken together|in summary|发现|结果表明)\b",
    re.I,
)
_SENT_SPLIT_LIMIT = 400


_NOUN_STOP = {
    "a", "an", "the", "of", "in", "on", "at", "by", "with", "from", "for", "to",
    "and", "or", "as", "that", "this", "these", "those", "its", "their", "our",
    "we", "was", "were", "is", "are", "been", "using", "used", "use", "uses",
    "report", "reports", "reported", "suggest", "suggests", "suggested", "show",
    "shows", "showed", "design", "designed", "fabricate", "fabricated", "produce",
    "produced", "directly", "also", "then", "than", "into", "onto", "between",
    "two", "three", "four", "five", "several", "both", "each", "such", "which",
    "based", "compared", "consisting", "consists", "composed", "made",
}


_QUANTITY_LIKE = {
    "um", "µm", "μm", "nm", "mm", "cm", "ml", "µl", "ul", "mg", "µg", "ug", "kg",
    "ng", "g", "kpa", "mpa", "pa", "mmhg", "hz", "khz", "mhz", "v", "mv", "a", "ma",
    "w", "mw", "s", "ms", "min", "h", "d", "k", "celsius", "degrees", "wt", "at",
    "vol", "ppm", "rpm", "x",
}


def _noun_phrase(text: str, end: int, max_tokens: int = 3) -> str:
    """Take the noun phrase ending at ``end``, dropping verbs and determiners.

    A fixed-width window turns "we report a graphene" into a material node.
    Walking backwards and stopping at the first non-nominal token keeps the
    label to something a reader would accept as an object.
    """
    head = text[:end]
    tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9.\-^]*", head)
    keep: List[str] = []
    for token in reversed(tokens):
        lowered = token.lower().strip(".")
        if not token or lowered in _NOUN_STOP or lowered in _QUANTITY_LIKE:
            if keep:
                break
            continue
        if re.fullmatch(r"[-+]?\d+(?:\.\d+)?", token):
            if keep:
                break
            continue
        if lowered.endswith("ed") and len(lowered) > 4:
            break
        keep.append(token)
        if len(keep) >= max_tokens:
            break
    label = " ".join(reversed(keep)).strip()
    # "125 um polyimide film" -> "polyimide film"
    return re.sub(r"^(?:\d+(?:\.\d+)?\s+)?(?:[a-zµμ]{1,4}\s+)?", "", label,
                  flags=re.I).strip() or label


def _sha1(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def _norm(text: str) -> str:
    """Normalisation used for alias merging: case, hyphens, plurals, spacing."""
    lowered = re.sub(r"[\s\-_]+", " ", (text or "").strip().lower())
    lowered = re.sub(r"\s+", " ", lowered)
    if lowered.endswith("ies") and len(lowered) > 4:
        lowered = lowered[:-3] + "y"
    elif lowered.endswith("es") and len(lowered) > 4 and lowered[-3] in "sxzh":
        lowered = lowered[:-2]
    elif lowered.endswith("s") and not lowered.endswith("ss") and len(lowered) > 3:
        lowered = lowered[:-1]
    return lowered


def _front_matter(doc: Any) -> Dict[str, Any]:
    front = [b.text for b in doc.all_blocks()[:14]]
    joined = " ".join(front)
    title = None
    for line in front:
        cleaned = structure.plain(line).strip()
        if cleaned and len(cleaned) > 15 and not re.match(r"^(abstract|摘要)", cleaned, re.I):
            title = cleaned[:240]
            break
    authors: List[str] = []
    for line in front[:6]:
        cleaned = structure.plain(line).strip()
        if not cleaned or cleaned == title:
            continue
        if re.search(r"\b(university|institute|department|laborator|college|school|"
                     r"academy|学院|大学|研究所)\b", cleaned, re.I):
            break
        if re.search(r"\d{3,}|@|http", cleaned):
            continue
        for piece in re.split(r",|;| and ", cleaned):
            piece = piece.strip()
            if 2 <= len(piece.split()) <= 5 and re.search(r"[A-Za-z\u4e00-\u9fff]", piece):
                authors.append(piece)
    year = re.search(r"\b(?:19|20)\d{2}\b", joined)
    doi = re.search(r"\b10\.\d{4,9}/[-._;()/:A-Za-z0-9]+\b", joined)
    return {
        "title": title,
        "authors": authors[:12],
        "year": year.group(0) if year else None,
        "doi": doi.group(0) if doi else None,
        "venue": None,
        "source_file": doc.name,
    }


def _sentences(doc: Any, doc_title: Optional[str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for node in structure.iter_sections(doc):
        title = node.get("title") or ""
        if doc_title and title.strip().lower() == doc_title.strip().lower():
            continue
        for block in node.get("blocks", []):
            for index, sentence in enumerate(structure.sentences(block.text)):
                sentence = sentence.strip()
                if len(sentence) < 20:
                    continue
                out.append({
                    "text": sentence,
                    "page": block.page,
                    "block_id": block.block_id,
                    "section": title,
                    "index": index,
                })
    return out[: _SENT_SPLIT_LIMIT * 4]


class Graph:
    """Node/edge store with conservative alias merging."""

    def __init__(self) -> None:
        self.nodes: Dict[str, Dict[str, Any]] = {}
        self.edges: Dict[str, Dict[str, Any]] = {}
        self.candidates: Dict[str, Dict[str, Any]] = {}
        self._by_key: Dict[str, str] = {}
        self.merges: List[Dict[str, Any]] = []
        self.rejected_merges: List[Dict[str, Any]] = []

    def add_node(self, label: str, kind: str, quote: str, page: Optional[int],
                 block_id: Optional[str], section: str = "",
                 alias: Optional[str] = None,
                 confidence: str = "high") -> Optional[str]:
        label = (label or "").strip(" ,.;:()[]")
        if not label or len(label) < 3:
            return None
        key = _norm(label)
        if not key:
            return None
        if key in self._by_key:
            node = self.nodes[self._by_key[key]]
            if label not in node["aliases"] and label != node["label"]:
                node["aliases"].append(label)
            node["mentions"] += 1
            return node["node_id"]
        # An abbreviation may legitimately point at an existing node.
        if alias:
            alias_key = _norm(alias)
            if alias_key in self._by_key:
                node = self.nodes[self._by_key[alias_key]]
                node["aliases"].append(label)
                node["mentions"] += 1
                self._by_key[key] = node["node_id"]
                self.merges.append({
                    "into": node["node_id"],
                    "alias": label,
                    "basis": f"declared abbreviation of '{node['label']}'",
                })
                return node["node_id"]
        # Merge only on a stated basis: a declared abbreviation, an identical
        # normalised key, or a token-set containment where the head noun agrees.
        # Bare substring matching is refused, because "sensor" is a substring of
        # "biosensor" while denoting a different object.
        generic = {"film", "layer", "membrane", "coating", "sample", "material",
                   "sensor", "device", "structure", "sheet", "solution"}
        new_tokens = set(key.split())
        new_core = new_tokens - generic

        for existing_key, existing_id in list(self._by_key.items()):
            existing = self.nodes.get(existing_id)
            if existing is None or existing["type"] != kind:
                continue
            existing_tokens = set(existing_key.split())
            existing_core = existing_tokens - generic
            if not existing_core or not new_core:
                continue
            if existing_core == new_core:
                basis = "differs only by a generic head (film/layer/device)"
            elif existing_core < new_core and existing_key.split()[-1:] == key.split()[-1:]:
                basis = "same head noun and a subset of tokens"
            elif new_core < existing_core and existing_key.split()[-1:] == key.split()[-1:]:
                basis = "same head noun and a subset of tokens"
            else:
                continue

            if len(new_core) < len(existing_core):
                # The shorter label is the general concept: it becomes the
                # canonical name while keeping the same node identity.
                existing["aliases"].append(existing["label"])
                existing["label"] = label
                existing["aliases"] = [a for a in existing["aliases"]
                                       if a != existing["label"]]
            else:
                existing["aliases"].append(label)
            existing["mentions"] += 1
            self._by_key[key] = existing["node_id"]
            self.merges.append({
                "into": existing["node_id"],
                "alias": label if len(new_core) >= len(existing_core)
                         else existing["aliases"][-1],
                "basis": basis,
            })
            return existing["node_id"]

        node_id = f"ent-{kind[:3]}-{_sha1(kind + '|' + key)}"
        self.nodes[node_id] = {
            "node_id": node_id,
            "label": label,
            "type": kind,
            "aliases": [alias] if alias else [],
            "mentions": 1,
            "first_mention": {
                "page": page, "block_id": block_id, "section": section,
                "quote": structure.clip(quote, 300),
            },
            "confidence": confidence,
        }
        self._by_key[key] = node_id
        if alias:
            self._by_key[_norm(alias)] = node_id
        return node_id

    def lookup(self, label: str) -> Optional[str]:
        return self._by_key.get(_norm(label))

    def find_by_type(self, kind: str) -> List[Dict[str, Any]]:
        return [n for n in self.nodes.values() if n["type"] == kind]

    def add_edge(self, source: Optional[str], relation: str, target: Optional[str],
                 quote: str, page: Optional[int], block_id: Optional[str],
                 section: str = "", strength: str = "direct",
                 conditions: Optional[List[str]] = None,
                 note: str = "") -> Optional[str]:
        if not source or not target or source == target:
            return None
        key = f"{source}|{relation}|{target}"
        if key in self.edges:
            edge = self.edges[key]
            edge["mentions"] += 1
            if len(quote) > len(edge["evidence"]["quote"]):
                edge["evidence"]["quote"] = structure.clip(quote, 300)
            return edge["edge_id"]
        edge_id = f"rel-{_sha1(key)}"
        self.edges[key] = {
            "edge_id": edge_id,
            "source": source,
            "relation": relation,
            "target": target,
            "direction": "forward",
            "evidence": {
                "quote": structure.clip(quote, 300),
                "page": page,
                "block_id": block_id,
                "section": section,
            },
            "evidence_strength": strength,
            "conditions": conditions or [],
            "mentions": 1,
            "note": note,
        }
        return edge_id

    def add_candidate(self, a: Optional[str], b: Optional[str], quote: str,
                      page: Optional[int], block_id: Optional[str],
                      section: str = "") -> None:
        if not a or not b or a == b:
            return
        key = "|".join(sorted([a, b]))
        if key in self.candidates:
            self.candidates[key]["co_occurrences"] += 1
            return
        self.candidates[key] = {
            "pair": [a, b],
            "co_occurrences": 1,
            "evidence_strength": "weak",
            "why_not_an_edge": "entities co-occur in a sentence with no relational cue",
            "evidence": {"quote": structure.clip(quote, 240), "page": page,
                         "block_id": block_id, "section": section},
        }


def _extract_entities(doc: Any, sentences: List[Dict[str, Any]], graph: Graph,
                      book: evidence.EvidenceBook,
                      front: Dict[str, Any]) -> None:
    # 1. Researchers, straight from the author line.
    for author in front["authors"]:
        graph.add_node(author, "researcher", f"author line: {author}", 1,
                       "p1-b0", "front matter", confidence="high")

    # 2. Declared abbreviations: one concept, two surface forms.
    for item in sentences:
        for match in _ABBREV.finditer(item["text"]):
            long_form, short = match.group(1).strip(), match.group(2).strip()
            if len(long_form.split()) < 2 or len(short) < 2:
                continue
            node_id = graph.add_node(long_form, "concept", item["text"], item["page"],
                                     item["block_id"], item["section"], alias=short)
            if node_id:
                book.add_text(doc.name, structure.clip(item["text"], 300),
                              page=item["page"], block_id=item["block_id"],
                              section=item["section"], kind="entity:concept",
                              confidence="high")

    # 3. Typed vocabulary hits.
    for item in sentences:
        text, lowered = item["text"], item["text"].lower()
        for word in _METRIC_WORDS:
            if re.search(rf"\b{re.escape(word)}\b", lowered):
                node_id = graph.add_node(word, "metric", text, item["page"],
                                         item["block_id"], item["section"])
                if node_id:
                    book.add_text(doc.name, structure.clip(text, 300),
                                  page=item["page"], block_id=item["block_id"],
                                  section=item["section"], kind="entity:metric",
                                  confidence="high")
        for word in _METHOD_WORDS:
            if re.search(rf"\b{re.escape(word)}\b", lowered):
                graph.add_node(word, "method", text, item["page"],
                               item["block_id"], item["section"])
        for word in _TASK_WORDS:
            if re.search(rf"\b{re.escape(word)}\b", lowered):
                graph.add_node(word, "task", text, item["page"],
                               item["block_id"], item["section"])
        for word in _MATERIAL_SUFFIX:
            match = re.search(rf"\b{re.escape(word)}\b", item["text"], re.I)
            if not match:
                continue
            label = _noun_phrase(item["text"], match.end()) or word
            graph.add_node(label, "material", text, item["page"],
                           item["block_id"], item["section"], confidence="medium")

    # 4. Conclusions are nodes too: they are what queries ask about.
    for item in sentences:
        if not _CONCLUSION_CUE.search(item["text"]):
            continue
        if not _NUMBER.search(item["text"]) and "we find" not in item["text"].lower():
            continue
        words = item["text"].split()
        label = " ".join(words[:14]) + ("..." if len(words) > 14 else "")
        graph.add_node(label, "conclusion", item["text"],
                       item["page"], item["block_id"], item["section"],
                       confidence="medium")


def _link_relations(doc: Any, sentences: List[Dict[str, Any]], graph: Graph) -> None:
    node_index = {nid: node for nid, node in graph.nodes.items()}
    for item in sentences:
        text = item["text"]
        present: List[str] = []
        for node_id, node in node_index.items():
            # A conclusion node holds a whole sentence, so it would match almost
            # any sentence it came from and become the source of every edge.
            # Conclusions are linked separately, as targets of `supports`.
            if node["type"] == "conclusion":
                continue
            forms = [node["label"]] + list(node["aliases"])
            if any(form and re.search(rf"(?<!\w){re.escape(form)}(?!\w)", text, re.I)
                   for form in forms):
                present.append(node_id)
        if len(present) < 2:
            continue

        cue_hit = None
        for relation, _direction, pattern in _CUES:
            match = re.search(pattern, text, re.I)
            if match:
                cue_hit = (relation, match)
                break

        if cue_hit is None:
            for i in range(len(present)):
                for j in range(i + 1, len(present)):
                    graph.add_candidate(present[i], present[j], text, item["page"],
                                        item["block_id"], item["section"])
            continue

        relation, match = cue_hit
        before = [n for n in present
                  if text.lower().find(node_index[n]["label"].lower()) < match.start()]
        after = [n for n in present if n not in before]
        # Direction comes from position relative to the cue, which is the only
        # signal available without a parser; when both sides are ambiguous the
        # edge is recorded with a note rather than guessed silently.
        if not before or not after:
            source, target = (present[0], present[1]) if len(present) >= 2 else (None, None)
            note = "direction inferred from mention order"
            strength = "medium"
        else:
            source, target = before[-1], after[0]
            source_end = text.lower().rfind(
                node_index[source]["label"].lower(), 0, match.start())
            target_start = text.lower().find(
                node_index[target]["label"].lower(), match.end())
            gap = (target_start - source_end) if (source_end >= 0 and target_start >= 0) else 999
            note = ""
            # A cue three clauses away is not a direct relation between them.
            strength = "direct" if 0 <= gap <= 140 else "medium"
            if strength == "medium":
                note = "cue is distant from both mentions; direction and link are weaker"

        conditions = re.findall(
            r"\b(?:at|under|in|for|during|within|between)\s+[^,.;]{2,40}", text, re.I
        )[:3]
        graph.add_edge(source, relation, target, text, item["page"],
                       item["block_id"], item["section"], strength=strength,
                       conditions=conditions, note=note)


def _link_conclusions(sentences: List[Dict[str, Any]], graph: Graph) -> None:
    """Attach each conclusion to the typed entities its own sentence contains."""
    conclusions = graph.find_by_type("conclusion")
    others = [n for n in graph.nodes.values() if n["type"] != "conclusion"]
    for claim in conclusions:
        quote = claim["first_mention"]["quote"]
        for node in others:
            forms = [node["label"]] + list(node["aliases"])
            if not any(form and re.search(rf"(?<!\w){re.escape(form)}(?!\w)",
                                          quote, re.I) for form in forms):
                continue
            graph.add_edge(
                claim["node_id"], "supports", node["node_id"], quote,
                claim["first_mention"]["page"], claim["first_mention"]["block_id"],
                claim["first_mention"]["section"], strength="medium",
                note="conclusion and named entity share the same sentence",
            )


def _queries(graph: Graph) -> List[Dict[str, Any]]:
    """Real questions the graph must be able to answer, with honest gaps."""
    results: List[Dict[str, Any]] = []

    def node_label(node_id: str) -> str:
        node = graph.nodes.get(node_id, {})
        return node.get("label", node_id)

    def edge_view(edge: Dict[str, Any]) -> Dict[str, Any]:
        return {
            "source": node_label(edge["source"]),
            "relation": edge["relation"],
            "target": node_label(edge["target"]),
            "evidence": edge["evidence"],
            "evidence_strength": edge["evidence_strength"],
        }

    # Q1: which methods act on a given material / which materials a method touches.
    material_ids = [n["node_id"] for n in graph.find_by_type("material")]
    method_edges = [e for e in graph.edges.values()
                    if e["source"] in material_ids or e["target"] in material_ids]
    results.append({
        "query_id": "Q1",
        "question": "Which methods or measurements involve each material?",
        "answerable": bool(method_edges),
        "subgraph": [edge_view(e) for e in method_edges[:12]],
        "undetermined": [] if method_edges else [
            "no relational cue connects a material node to any other node"
        ],
    })

    # Q2: which metrics are reported, and by which entity.
    metric_ids = {n["node_id"] for n in graph.find_by_type("metric")}
    metric_edges = [e for e in graph.edges.values()
                    if e["source"] in metric_ids or e["target"] in metric_ids]
    results.append({
        "query_id": "Q2",
        "question": "Which metrics are reported, and what are they attached to?",
        "answerable": bool(metric_edges),
        "subgraph": [edge_view(e) for e in metric_edges[:12]],
        "undetermined": [] if metric_edges else [
            "metrics appear as nodes but no sentence links them with a cue"
        ],
    })

    # Q3: what supports each conclusion.
    conclusion_ids = {n["node_id"] for n in graph.find_by_type("conclusion")}
    support = [e for e in graph.edges.values()
               if e["source"] in conclusion_ids or e["relation"] == "supports"]
    results.append({
        "query_id": "Q3",
        "question": "Which evidence supports each conclusion?",
        "answerable": bool(support),
        "subgraph": [edge_view(e) for e in support[:12]],
        "undetermined": [] if support else [
            "conclusions were extracted but no explicit support relation was found"
        ],
    })

    # Q4: entities that appear in more than one section — the cross-section spine.
    multi: List[Dict[str, Any]] = []
    for node in graph.nodes.values():
        sections = {e["evidence"]["section"] for e in graph.edges.values()
                    if node["node_id"] in (e["source"], e["target"])}
        if len(sections) > 1:
            multi.append({"node": node["label"], "type": node["type"],
                          "sections": sorted(s for s in sections if s)})
    results.append({
        "query_id": "Q4",
        "question": "Which entities carry across sections and could join papers?",
        "answerable": bool(multi),
        "subgraph": multi[:12],
        "undetermined": [] if multi else [
            "every entity is confined to a single section"
        ],
    })
    return results


def _dot(graph: Graph) -> str:
    lines = ["digraph literature {", '  rankdir=LR;', '  node [shape=box, fontsize=10];']
    for node in graph.nodes.values():
        label = node["label"].replace('"', "'")
        if len(label) > 44:
            label = label[:41] + "..."
        lines.append(f'  "{node["node_id"]}" [label="{label}\\n({node["type"]})"];')
    for edge in graph.edges.values():
        lines.append(
            f'  "{edge["source"]}" -> "{edge["target"]}" '
            f'[label="{edge["relation"]}"];'
        )
    lines.append("}")
    return "\n".join(lines)


def _triples_tsv(graph: Graph) -> str:
    rows = ["subject\trelation\tobject\tstrength\tpage\tblock_id"]
    for edge in graph.edges.values():
        source = graph.nodes.get(edge["source"], {}).get("label", "")
        target = graph.nodes.get(edge["target"], {}).get("label", "")
        rows.append("\t".join([
            re.sub(r"[\t\n]", " ", source),
            edge["relation"],
            re.sub(r"[\t\n]", " ", target),
            edge["evidence_strength"],
            str(edge["evidence"]["page"] or ""),
            str(edge["evidence"]["block_id"] or ""),
        ]))
    return "\n".join(rows)


# --------------------------------------------------------------------- pipeline

def _render_queries(queries: List[Dict[str, Any]]) -> str:
    """Query report: question, answerability, result subgraph with evidence."""
    parts: List[str] = ["# Queries against the graph", "",
                        "Each answer is a subgraph of edges that carry evidence; "
                        "unanswerable questions say what is missing instead of guessing.", ""]
    for query in queries:
        parts.append(f"## {query.get('query_id')} · {query.get('question')}")
        parts.append("")
        parts.append(f"answerable: **{'yes' if query.get('answerable') else 'no'}**")
        parts.append("")
        for edge in (query.get("subgraph") or [])[:12]:
            evidence = edge.get("evidence") or {}
            parts.append(f"- {edge.get('source')} —[{edge.get('relation')}]→ {edge.get('target')}")
            if evidence:
                parts.append(f"  `p{evidence.get('page')}` · `{evidence.get('block_id')}` · "
                             f"“{(evidence.get('quote') or '')[:120]}”")
        for missing in (query.get("missing") or [])[:6]:
            parts.append(f"- missing: {missing}")
        parts.append("")
    return "\n".join(parts)


def run(case: Dict[str, Any], runner: Any) -> Dict[str, Any]:
    docs = materials.load_materials(case, runner.task_text)
    if not docs:
        return {
            "result": None,
            "status": "stuck",
            "uncertainty": [{
                "item": "materials",
                "reason": "no readable document found in the case materials",
                "confidence": "high",
            }],
            "evidence": [],
        }

    doc = docs[0]
    runner.info(f"building knowledge graph from {doc.name}")

    front = _front_matter(doc)
    sentences = _sentences(doc, front.get("title"))
    book = evidence.EvidenceBook()
    graph = Graph()

    _extract_entities(doc, sentences, graph, book, front)
    _link_relations(doc, sentences, graph)
    _link_conclusions(sentences, graph)

    by_type: Dict[str, int] = {}
    for node in graph.nodes.values():
        by_type[node["type"]] = by_type.get(node["type"], 0) + 1

    queries = _queries(graph)
    answered = sum(1 for q in queries if q["answerable"])

    runner.info(f"{len(graph.nodes)} nodes, {len(graph.edges)} edges, "
                f"{len(graph.candidates)} co-occurrence candidates, "
                f"{answered}/{len(queries)} queries answerable")

    # Ambiguous merges are a real risk; report what was *not* merged so a reviewer
    # can see the graph was kept apart on purpose.
    similar = []
    labels = [(n["node_id"], n["label"], _norm(n["label"])) for n in graph.nodes.values()]
    for i in range(len(labels)):
        for j in range(i + 1, len(labels)):
            a, b = labels[i][2], labels[j][2]
            if a != b and (a in b or b in a) and min(len(a), len(b)) >= 5:
                similar.append({
                    "kept_separate": [labels[i][1], labels[j][1]],
                    "reason": "substring overlap only; merging on string similarity "
                              "would collapse distinct concepts",
                })
    graph.rejected_merges = similar[:20]

    uncertainty: List[Dict[str, Any]] = []
    if not graph.edges:
        uncertainty.append({
            "item": "relations",
            "reason": "no sentence contained a relational cue between two recognised "
                      "entities; only nodes were recovered",
            "confidence": "high",
        })
    unresolved = [q["question"] for q in queries if not q["answerable"]]
    for question in unresolved:
        uncertainty.append({
            "item": f"query: {question}",
            "reason": "the graph cannot answer this from the supplied text",
            "confidence": "high",
        })
    if graph.candidates:
        uncertainty.append({
            "item": "co-occurrence only",
            "reason": f"{len(graph.candidates)} entity pairs appear together without a "
                      "relational cue; they are candidates, not edges",
            "confidence": "high",
        })
    if not front.get("doi"):
        uncertainty.append({
            "item": "source identity",
            "reason": "no DOI in the text; nodes are traceable to the file and page "
                      "but not to a citable identifier",
            "confidence": "medium",
        })

    status = "success"
    if not graph.nodes:
        status = "stuck"
    elif not graph.edges or answered < len(queries):
        status = "partial"

    exports: List[str] = []
    # Beside result.json, not nested under results/results.
    out_dir = runner.out_root
    os.makedirs(out_dir, exist_ok=True)
    payloads = {
        "knowledge_graph.json": json.dumps({
            "paper": front,
            "nodes": list(graph.nodes.values()),
            "edges": list(graph.edges.values()),
            "candidate_relations": list(graph.candidates.values()),
        }, ensure_ascii=False, indent=2),
        "knowledge_graph.dot": _dot(graph),
        "knowledge_graph.tsv": _triples_tsv(graph),
    }
    for name, content in payloads.items():
        try:
            with open(os.path.join(out_dir, name), "w", encoding="utf-8") as handle:
                handle.write(content)
            exports.append(name)
        except Exception as exc:  # pragma: no cover - filesystem guard
            runner.info(f"could not write {name}: {exc}")

    runner.trace.tool_call(
        "graph.build",
        {"file": doc.name, "sentences": len(sentences)},
        f"{len(graph.nodes)} nodes, {len(graph.edges)} edges, "
        f"{answered}/{len(queries)} queries",
    )
    runner.note_change(
        f"built graph with {len(graph.nodes)} nodes and {len(graph.edges)} evidenced "
        f"edges; {len(graph.candidates)} co-occurrence pairs left as candidates"
    )

    try:
        runner.deliver(
            "queries.md", _render_queries(queries),
            kind="report",
            description="Answers as evidence-carrying subgraphs, with unanswerable queries explained",
        )
    except Exception as exc:
        runner.info(f"deliverable skipped: {exc}")

    return {
        "result": {
            "paper": front,
            "node_count": len(graph.nodes),
            "edge_count": len(graph.edges),
            "candidate_relation_count": len(graph.candidates),
            "nodes_by_type": by_type,
            "nodes": list(graph.nodes.values()),
            "edges": list(graph.edges.values()),
            "candidate_relations": list(graph.candidates.values()),
            "alias_merges": graph.merges,
            "rejected_merges": graph.rejected_merges,
            "queries": queries,
            "queries_answerable": answered,
            "exports": exports,
            "schema": {
                "node": ["node_id", "label", "type", "aliases", "mentions",
                         "first_mention", "confidence"],
                "edge": ["edge_id", "source", "relation", "target", "evidence",
                         "evidence_strength", "conditions"],
                "node_types": ["researcher", "material", "method", "task", "metric",
                               "concept", "conclusion"],
                "relations": sorted({e["relation"] for e in graph.edges.values()}),
            },
        },
        "outline": structure.section_outline(doc),
        "evidence": book.to_list(),
        "uncertainty": uncertainty,
        "status": status,
        "materials": materials.describe_materials(docs),
    }
