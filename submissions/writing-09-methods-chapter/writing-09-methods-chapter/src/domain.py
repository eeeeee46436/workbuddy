"""Core logic for 写作09｜方法与实验章节写作.

Turns a methods/experimental section into something another group can rerun:

  * ordered steps, each with input / action / output / condition
  * a parameter table with name, value, unit, target object and provenance
  * explicit detection of what the section fails to report (seeds, versions,
    hardware, splits, metrics, commands)

Nothing is filled in from convention: an absent seed is reported as absent,
not defaulted to 42.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from common import evidence, materials, structure

_METHOD_HEADING = re.compile(
    r"(methods?|methodology|experimental|materials and methods|"
    r"implementation details|方法|实验|材料与方法)", re.IGNORECASE
)
_RESULT_HEADING = re.compile(r"(results?|evaluation|结果|评估)", re.IGNORECASE)

_STEP_SEQ = re.compile(
    r"^\s*(?:(?:first|second|third|then|next|finally|afterwards|subsequently)[, ]|"
    r"(?:we|i)\s+(?:then\s+)?(?:first\s+)?)", re.IGNORECASE
)
_ACTION_VERB = re.compile(
    r"\b(prepare|transfer|anneal|deposit|spin|coat|measure|record|compute|train|"
    r"evaluate|optimize|split|normalize|filter|extract|calibrate|incubate|"
    r"centrifuge|dissolve|mix|heat|cool|etch|pattern|characterize|fit|sample|"
    r"配置|训练|测试|采集|测量|制备|处理|计算|评估|划分|归一化|提取)\b",
    re.IGNORECASE,
)

_CONDITION = re.compile(
    r"\b(if|unless|when|while|until|provided that|in case|若|当|如果)\b", re.IGNORECASE
)

_ACTION_STEMS = {
    "prepare", "transfer", "anneal", "deposit", "spin", "coat", "measure", "record",
    "compute", "train", "evaluate", "optimize", "split", "normalize", "filter",
    "extract", "calibrate", "incubate", "centrifuge", "dissolve", "mix", "heat",
    "cool", "etch", "pattern", "characterize", "fit", "sample", "construct", "build",
    "mount", "seal", "cure", "fabricate", "synthesize", "place", "connect", "open",
    "pressurize", "depressurize", "purge", "flush", "collect", "acquire", "align",
    "weigh", "pipette", "dilute", "sonicate", "wash", "dry", "store", "plot",
    "perform", "conduct", "run", "test", "compare", "quantify", "estimate",
    "randomize", "stratify", "tune", "validate", "exclude", "include", "assign",
}
_ACTION_ZH = ("配置", "训练", "测试", "采集", "测量", "制备", "处理", "计算", "评估",
              "划分", "归一化", "提取", "孵育", "离心", "溶解")
_PASSIVE = re.compile(
    r"\b(?:is|are|was|were|has been|have been|been)\s+[a-z]+ed\b", re.IGNORECASE
)

# Units are listed longest-first because Python's alternation is ordered: with
# "h" before "hours", the string "2 hours" would parse as (2, h) and leave the
# "ours" behind.
_UNIT_ATOM = (
    r"(?:degrees?\s+Celsius|degrees?\s+C|kPa\^-?1|Pa\^-?1|mol\s*/\s*L|"
    r"hours?|hrs?|minutes?|mins?|days?|weeks?|months?|years?|"
    r"mmHg|cmH2O|inHg|torr|bar|atm|"
    r"kHz|MHz|GHz|Hz|keV|MeV|eV|kPa|MPa|GPa|hPa|Pa|"
    r"kV|mV|V|mA|µA|uA|A|kW|mW|W|kJ|J|"
    r"nm|µm|μm|um|mm|cm|km|"
    r"nM|µM|μM|uM|mM|M|mol|mmol|µmol|umol|"
    r"nL|µL|μL|uL|mL|cL|L|"
    r"ng|µg|μg|ug|pg|mg|kg|g|"
    r"ms|s|min|h|d|K|°C|℃|rpm|wt%|at%|vol%|ppm|ppb|%|°|x)"
)
# "12 mm/s" and "0.5 kPa/s" are single units. Without the optional "/atom"
# suffix the unit list matches the prefix ("mm") and strands "/s" in the text,
# which then corrupts the next parameter's name.
_UNIT = r"(?:" + _UNIT_ATOM + r"(?:\s*/\s*" + _UNIT_ATOM + r")?)"
_NUM = r"[-+]?\d+(?:\.\d+)?(?:\s*[×xX]\s*10\s*\^?\s*[-+]?\d+)?"
_PARAM_PATTERN = re.compile(
    r"(?P<value>" + _NUM + r")\s*(?P<unit>" + _UNIT + r")(?![A-Za-z0-9/])"
)
# "0 to 40 kPa" is one parameter (a range), not two numbers that then look like
# they conflict with each other.
_RANGE_PATTERN = re.compile(
    r"(?P<lo>" + _NUM + r")\s*(?:to|through|until|[-–—~])\s*"
    r"(?P<hi>" + _NUM + r")\s*(?P<unit>" + _UNIT + r")(?![A-Za-z0-9/])"
)
# "10:1 base-to-curing-agent ratio" carries a ratio, which has no unit class.
_RATIO_PATTERN = re.compile(
    r"(?P<lo>\d+(?:\.\d+)?)\s*:\s*(?P<hi>\d+(?:\.\d+)?)(?![\d:])"
)

_NAME_STOP = {
    "a", "an", "the", "of", "at", "by", "with", "for", "from", "in", "on", "to",
    "and", "or", "was", "were", "is", "are", "been", "being", "than", "as", "per",
    "using", "into", "each", "every", "this", "that", "these", "those", "its",
    "their", "our", "we", "held", "kept", "set", "after", "before", "about",
    "approximately", "roughly", "only", "also", "then", "over", "under", "up",
    "between", "within", "than", "achieved", "reached", "yielded", "produced",
    "each", "every", "subsequently", "respectively", "approximately",
}
_UNIT_WORDS = {
    "nm", "um", "µm", "μm", "mm", "cm", "km", "m", "ml", "cl", "l", "nl", "ul",
    "µl", "μl", "g", "mg", "kg", "ng", "µg", "μg", "ug", "pg", "s", "ms", "min",
    "mins", "h", "hr", "hrs", "hour", "hours", "minute", "minutes", "d", "day",
    "days", "week", "weeks", "month", "months", "year", "years", "k", "c",
    "celsius", "degree", "degrees", "pa", "kpa", "mpa", "gpa", "hz", "khz", "mhz",
    "ghz", "v", "kv", "mv", "a", "ma", "w", "mw", "kw", "j", "kj", "ev", "kev",
    "mev", "rpm", "ppm", "ppb", "wt", "at", "vol", "mol", "mmol", "m", "x",
}


_NUMBER_WORDS = {
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "twenty", "thirty", "forty", "fifty", "hundred",
    "thousand", "half", "quarter", "double", "triple",
}


def _is_numberish(token: str) -> bool:
    if (token or "").lower() in _NUMBER_WORDS:
        return True
    return bool(re.fullmatch(r"[-+]?\d+(?:[.,]\d+)*(?:\^\d+)?", token or ""))


def _tokens(fragment: str) -> List[str]:
    return [t.strip(".,;:()[]") for t in
            re.split(r"[^A-Za-z0-9.\-^]+", fragment or "") if t.strip(".,;:()[]")]


def _usable(token: str) -> bool:
    lowered = token.lower()
    if not token:
        return False
    if _is_numberish(token) or lowered in _UNIT_WORDS or lowered in _NAME_STOP:
        return False
    if lowered.endswith("ed") and len(lowered) > 4:
        return False
    return True


def _param_name(prefix: str, fallback: str = "unlabelled quantity") -> str:
    """Name a quantity by the noun phrase surrounding it.

    A fixed-width window yields labels like "r was produced by CO2 laser
    ablation of a", which cannot be shown to a reader. The name is instead the
    short noun phrase next to the number: first try the words *after* it
    ("4.5 W power", "12 mm/s scan speed", "125 um polyimide film"), then fall
    back to the words before it ("sensitivity of 0.42 kPa^-1").
    """
    tokens = _tokens(prefix)
    keep: List[str] = []
    for token in reversed(tokens):
        lowered = token.lower()
        if _is_numberish(token) or lowered in _UNIT_WORDS:
            if keep:
                break
            continue
        if lowered in _NAME_STOP:
            if keep:
                break
            continue
        keep.append(token)
        if len(keep) >= 4:
            break
    name = " ".join(reversed(keep)).strip()
    return name or fallback


_SENT_EDGE = re.compile(r"(?<=[.!?;:])\s|(?<=[。；：])|\n")


def _postfix_name(tail: str) -> str:
    """Noun phrase immediately following a quantity, if there is one.

    Scanning is cut at the sentence edge: "filtered at 20 Hz. Mean absolute
    error was ..." must not label 20 Hz as "Mean absolute error".
    """
    tail = _SENT_EDGE.split(tail, maxsplit=1)[0] if tail else tail
    keep: List[str] = []
    for token in _tokens(tail)[:4]:
        if not _usable(token):
            break
        keep.append(token)
        if len(keep) >= 3:
            break
    return " ".join(keep)


def _name_around(text: str, start: int, end: int) -> Tuple[str, str]:
    """Return (name, basis) preferring the postfix noun phrase."""
    postfix = _postfix_name(text[end:end + 90])
    if postfix:
        return postfix, "postfix_noun"
    return _param_name(text[max(0, start - 64):start]), "prefix_noun"


_CHECKLIST = (
    ("sample_size",
     r"(\bn\s*=\s*\d+|\b\d+\s+(?:samples?|specimens?|subjects?|replicates?|"
     r"runs?|trials?|mice|rats?|patients?|cells?)\b|样本量|例数)", "general"),
    ("replicates",
     r"\b(replicates?|triplicates?|independent\s+(?:runs?|experiments?)|"
     r"repeat(?:ed)?\s+(?:runs?|measurements?)|重复|平行)", "general"),
    ("statistics",
     r"\b(mean|median|std|standard\s+deviation|confidence\s+interval|"
     r"p[- ]?value|t[- ]test|anova|均值|标准差|置信区间|显著性)", "general"),
    ("preprocessing",
     r"\b(pre-?process|normalis|normaliz|standardis|standardiz|augment|"
     r"filter(?:ed|ing)?|baseline[- ]correct|预处理|归一化|标准化|增强)", "general"),
    ("instrument",
     r"(\b[A-Z][A-Za-z0-9-]{2,}\s+(?:spectrometer|microscope|analyser|analyzer|"
     r"pump|centrifuge|diffractometer|chromatograph)|\b(?:using|with)\s+an?\s+"
     r"[A-Z][\w-]+|仪器|设备|台架)", "general"),
    ("random_seed",
     r"\b(seed|random\s+state|随机种子|随机数)", "compute"),
    ("software_version",
     r"\b(version|v\d+\.\d+|python\s*\d|pytorch|tensorflow|jax|cuda|julia|"
     r"matlab\s*r?\d*|版本|软件)", "compute"),
    ("hardware",
     r"\b(gpu|cpu|a100|v100|h100|rtx|titan|memory|ram|cores?|显卡|处理器|内存)", "compute"),
    ("dataset_split",
     r"\b(train(?:ing)?[/ ]?(?:test|val)|split|hold-?out|cross-?validation|"
     r"划分|训练集|测试集|验证集)", "compute"),
    ("metrics",
     r"\b(accuracy|rmse|mae|auc|f1|precision|recall|iou|bleu|perplexity|"
     r"指标|精度|误差|召回)", "compute"),
    ("command",
     r"(```|python\s+\S+\.py|bash\s|sh\s|--\w+|命令行|命令)", "compute"),
    ("runtime",
     r"\b(runtime|wall[- ]?clock|epochs?|iterations?|运行时间|迭代|轮次)", "compute"),
)

_COMPUTE_SIGNAL = re.compile(
    r"\b(model|neural|network|training|trained|fine-?tun\w*|algorithm|dataset|"
    r"classifier|regression|optimizer|inference|simulation|solver|"
    r"模型|训练|数据集|算法|仿真)\b",
    re.IGNORECASE,
)


def _find_method_section(doc: Any) -> Optional[Dict[str, Any]]:
    group = structure.find_section(doc, _METHOD_HEADING)
    if group is not None and group.get("blocks"):
        return group
    # Fall back to the largest body section when headings are missing.
    return structure.largest_body_section(doc)


def _action_hit(text: str) -> str:
    """Return the action cue found in ``text``, or an empty string.

    Methods prose is overwhelmingly past-tense or passive ("the film was
    annealed", "sensors were pressurized"), so matching only the base form
    throws away most real steps. Stems are de-inflected before comparison.
    """
    for word in re.findall(r"[a-z]{4,}", text.lower()):
        stem = word
        for suffix in ("ing", "ed", "es", "s", "d"):
            if stem.endswith(suffix) and len(stem) - len(suffix) >= 3:
                stem = stem[: -len(suffix)]
                break
        if stem in _ACTION_STEMS or (stem + "e") in _ACTION_STEMS:
            return word
    for cue in _ACTION_ZH:
        if cue in text:
            return cue
    return ""


_NUMBERED_ITEM = re.compile(r"(?:^|\s)(?=\d{1,2}\.\s+[A-Z])")


def _steps(sentences: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Extract executable steps with input/action/output/condition slots.

    Protocol sections are usually written as a numbered list inside one block, so
    a block is split on its numbers before extraction; otherwise steps 2..n vanish
    and the chapter looks complete while missing half the procedure.
    """
    steps: List[Dict[str, Any]] = []
    expanded: List[Dict[str, Any]] = []
    for item in sentences:
        pieces = [piece.strip() for piece in _NUMBERED_ITEM.split(item["text"]) if piece.strip()]
        if len(pieces) > 1:
            for piece in pieces:
                clone = dict(item)
                clone["text"] = piece
                expanded.append(clone)
        else:
            expanded.append(item)

    for item in expanded:
        text = item["text"]
        action = _action_hit(text)
        if not action and re.match(r"^\d{1,2}\.\s+[A-Z][a-z]+", text):
            action = re.sub(r"^\d{1,2}\.\s+", "", text).split()[0]
        passive = _PASSIVE.search(text)
        if not (action or passive or _STEP_SEQ.search(text)):
            continue
        condition = _CONDITION.search(text)
        steps.append({
            "step_id": f"step{len(steps) + 1}",
            "action": (action or (passive.group(0) if passive else "")).lower(),
            "text": structure.clip(text, 400),
            "page": item["page"],
            "block_id": item["block_id"],
            "condition": condition.group(0).lower() if condition else None,
            "has_input": bool(re.search(r"\b(from|using|given|with)\b", text, re.I)),
            "has_output": bool(re.search(r"\b(obtain|yield|produce|result(?:s|ed)? in)\b",
                                         text, re.I)),
            "is_passive": bool(passive),
        })
    return steps


def _parameters(text: str, page: int, block_id: str) -> List[Dict[str, Any]]:
    """Pull every reported quantity, keeping ranges and ratios intact.

    Order matters: ranges and ratios are consumed first so that "0 to 40 kPa"
    does not become two independent values that later look like a conflict, and
    "10:1" does not become a bare "1".
    """
    params: List[Dict[str, Any]] = []
    taken: List[Tuple[int, int]] = []

    def overlaps(start: int, end: int) -> bool:
        return any(start < t_end and t_start < end for t_start, t_end in taken)

    for match in _RANGE_PATTERN.finditer(text):
        taken.append((match.start(), match.end()))
        name, basis = _name_around(text, match.start(), match.end())
        if name == "unlabelled quantity":
            name = "range"
        params.append({
            "name": name,
            "value": f"{match.group('lo')}–{match.group('hi')}",
            "unit": re.sub(r"\s+", " ", match.group("unit")).strip(),
            "kind": "range",
            "_pos": match.start(),
            "page": page,
            "block_id": block_id,
            "provenance": "reported in text",
            "named": name not in ("range", "unlabelled quantity"),
            "name_basis": basis,
            "context": structure.clip(
                text[max(0, match.start() - 60): match.end() + 40], 200),
        })

    for match in _RATIO_PATTERN.finditer(text):
        if overlaps(match.start(), match.end()):
            continue
        taken.append((match.start(), match.end()))
        name, basis = _name_around(text, match.start(), match.end())
        params.append({
            "name": name if name.endswith("ratio") else f"{name} ratio".strip(),
            "value": f"{match.group('lo')}:{match.group('hi')}",
            "unit": "ratio",
            "kind": "ratio",
            "_pos": match.start(),
            "page": page,
            "block_id": block_id,
            "provenance": "reported in text",
            "named": name not in ("ratio", "unlabelled quantity"),
            "name_basis": basis,
            "context": structure.clip(
                text[max(0, match.start() - 60): match.end() + 40], 200),
        })

    for match in _PARAM_PATTERN.finditer(text):
        if overlaps(match.start(), match.end()):
            continue
        taken.append((match.start(), match.end()))
        name, basis = _name_around(text, match.start(), match.end())
        params.append({
            "name": name,
            "value": match.group("value").strip(),
            "unit": re.sub(r"\s+", " ", match.group("unit")).strip(),
            "kind": "value",
            "_pos": match.start(),
            "page": page,
            "block_id": block_id,
            "provenance": "reported in text",
            "named": name != "unlabelled quantity",
            "name_basis": basis,
            "context": structure.clip(
                text[max(0, match.start() - 60): match.end() + 40], 200),
        })

    params.sort(key=lambda item: item.get("_pos", 0))
    for item in params:
        item.pop("_pos", None)
    return params


def _dedupe_params(params: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for item in params:
        key = (item["name"].lower(), item["value"], item["unit"])
        if key in seen:
            seen[key]["occurrences"] = seen[key].get("occurrences", 1) + 1
            continue
        item["occurrences"] = 1
        seen[key] = item
    return list(seen.values())


def _checklist_coverage(text: str) -> List[Dict[str, Any]]:
    """Audit reproducibility reporting, keeping applicability explicit.

    ``present`` says whether the item is reported; ``applicable`` says whether
    the item could reasonably be expected for this kind of study. Scoring only
    counts applicable items, and non-applicable ones stay visible as such
    rather than being silently dropped or counted as failures.
    """
    computational = bool(_COMPUTE_SIGNAL.search(text))
    out: List[Dict[str, Any]] = []
    for name, pattern, domain in _CHECKLIST:
        match = re.compile(pattern, re.IGNORECASE).search(text)
        applicable = domain == "general" or computational
        out.append({
            "item": name,
            "domain": domain,
            "applicable": applicable,
            "present": bool(match),
            "evidence": structure.clip(match.group(0), 80) if match else None,
            "status": ("reported" if match
                       else ("missing" if applicable else "not_applicable")),
        })
    return out


def _conflicts(params: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Flag a quantity reported twice with the same unit but different values.

    Comparing names alone produces noise: "syringe pump / 0.5 kPa" and
    "syringe pump / 0-40 kPa" share a name but describe different quantities.
    A real inconsistency keeps both the name and the unit and changes the
    number, which is what this checks.
    """
    by_key: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for item in params:
        key = (item["name"].lower().strip(), item["unit"].lower().strip())
        by_key.setdefault(key, []).append(item)

    conflicts: List[Dict[str, Any]] = []
    for (name, unit), items in by_key.items():
        values = {i["value"] for i in items}
        if len(values) > 1:
            conflicts.append({
                "parameter": name,
                "unit": unit,
                "values": [{"value": i["value"], "page": i["page"],
                            "block_id": i["block_id"]} for i in items],
                "reason": "same parameter and unit reported with different values",
                "confidence": "medium",
            })
    return conflicts


# --------------------------------------------------------------------- pipeline

def _render_methods(section_title: str, steps: List[Dict[str, Any]],
                    params: List[Dict[str, Any]], checklist: List[Dict[str, Any]],
                    missing: List[Dict[str, Any]], conflicts: List[Dict[str, Any]]) -> str:
    """Executable methods chapter: ordered steps, parameter table, gaps."""
    from common import deliverable as dv

    parts: List[str] = [f"# {section_title or 'Methods'}", "",
                        "Assembled from the manuscript's own procedure sentences. Every step "
                        "and value keeps the page and block it came from; nothing was filled "
                        "in from general practice.", ""]

    parts.append("## Procedure")
    for index, step in enumerate(steps, start=1):
        action = (step.get("action") or "").strip()
        text = (step.get("text") or "").strip()
        parts.append(f"{index}. **{action}** — {text}")
        parts.append(f"   `p{step.get('page')}` · `{step.get('block_id')}`")

    parts.append("")
    parts.append("## Parameters")
    rows = []
    for param in params:
        rows.append([param.get("name") or "", str(param.get("value") or ""),
                     param.get("unit") or "", param.get("kind") or "",
                     str(param.get("page") or ""), param.get("provenance") or ""])
    parts.append(dv.table_to_markdown(
        ["名称", "取值", "单位", "类型", "页码", "来源"], rows,
        "参数表：取值与来源逐条对应"))

    open_items = [c for c in checklist if c.get("status") == "missing"]
    if open_items:
        parts.append("## Gaps to confirm with the author")
        for item in open_items:
            parts.append(f"- {item.get('item')}: {item.get('note') or 'not stated in the material'}")

    if conflicts:
        parts.append("## Conflicts")
        for conflict in conflicts:
            parts.append(f"- {json.dumps(conflict, ensure_ascii=False)[:300]}")

    if missing:
        parts.append("## Missing elements")
        for item in missing:
            parts.append(f"- {item.get('item') if isinstance(item, dict) else item}")

    return "\n".join(parts) + "\n"


def _render_repro(checklist: List[Dict[str, Any]], completeness: Dict[str, Any]) -> str:
    from common import deliverable as dv

    rows = []
    for item in checklist:
        state = "present" if item.get("status") == "present" else (
            "not applicable" if not item.get("applicable") else "missing")
        rows.append([item.get("item") or "", state, item.get("note") or ""])
    table = dv.table_to_markdown(["复现要素", "状态", "说明"], rows,
                                 "可复现性清单：只有 present 才算材料已给出")
    if isinstance(completeness, dict):
        score = f"{completeness.get('present')} / {completeness.get('total')}"
    else:
        score = f"{completeness}"
    head = ["# Reproducibility checklist", "",
            f"Completeness: **{score}** applicable items are stated in the material.", ""]
    return "\n".join(head) + table + "\n"


def run(case: Dict[str, Any], runner: Any) -> Dict[str, Any]:
    docs = materials.load_materials(case, runner.task_text)
    if not docs:
        return {
            "result": None, "status": "stuck", "evidence": [],
            "uncertainty": [{"item": "input material", "confidence": "high",
                             "reason": "no supported document found"}],
        }

    doc = materials.primary_document(docs) or docs[0]
    runner.info(f"auditing methods section of {doc.name}")

    section = _find_method_section(doc)
    if section is None:
        return {
            "result": None, "status": "stuck", "evidence": [],
            "uncertainty": [{"item": "methods section",
                             "reason": "no methods/experimental section detected",
                             "confidence": "medium"}],
        }

    sentences: List[Dict[str, Any]] = []
    params: List[Dict[str, Any]] = []
    for block in section["blocks"]:
        for index, sentence in enumerate(structure.sentences(block.text)):
            sentences.append({"text": sentence, "page": block.page,
                              "block_id": block.block_id, "index": index})
        params.extend(_parameters(block.text, block.page, block.block_id))

    section_text = " ".join(b.text for b in section["blocks"])
    steps = _steps(sentences)
    params = _dedupe_params(params)
    checklist = _checklist_coverage(section_text)
    conflicts = _conflicts(params)

    runner.info(f"section='{section['title']}' steps={len(steps)} "
                f"params={len(params)}")

    missing = [c for c in checklist if c["applicable"] and not c["present"]]

    book = evidence.EvidenceBook()
    for step in steps[:200]:
        book.add_text(doc.name, step["text"][:300], page=step["page"],
                      block_id=step["block_id"], kind="step")
    for param in params[:200]:
        book.add_text(doc.name, param["context"], page=param["page"],
                      block_id=param["block_id"], kind="parameter",
                      confidence="high")

    uncertainty: List[Dict[str, Any]] = []
    for item in missing:
        uncertainty.append({
            "item": f"reproducibility:{item['item']}",
            "reason": "not reported in the methods section",
            "confidence": "high",
        })
    for conflict in conflicts:
        uncertainty.append({
            "item": f"parameter conflict:{conflict['parameter']}",
            "reason": conflict["reason"],
            "confidence": "medium",
        })
    passive_only = [s for s in steps if s["is_passive"] and not s["has_input"]]
    if passive_only:
        uncertainty.append({
            "item": "step clarity",
            "reason": f"{len(passive_only)} steps are passive and name no input",
            "confidence": "medium",
        })

    applicable = [c for c in checklist if c["applicable"]]
    completeness = round(
        sum(1 for c in applicable if c["present"]) / max(len(applicable), 1), 3
    )
    status = "success" if steps and completeness >= 0.6 else "partial"

    runner.trace.tool_call(
        "methods.audit",
        {"section": section["title"]},
        f"{len(steps)} steps, {len(params)} parameters, "
        f"checklist {int(completeness * 100)}%",
    )
    runner.note_change(
        f"serialised {len(steps)} steps and {len(params)} parameters; "
        f"{len(missing)} checklist items missing"
    )

    try:
        runner.deliver(
            "methods.md",
            _render_methods(section.get("title"), steps, params, checklist,
                            missing, conflicts),
            kind="chapter",
            description="Executable methods chapter with ordered steps and an anchored parameter table",
        )
        runner.deliver(
            "repro-checklist.md", _render_repro(checklist, completeness),
            kind="checklist",
            description="Reproducibility items with present/missing status",
        )
    except Exception as exc:
        runner.info(f"deliverables skipped: {exc}")

    return {
        "result": {
            "section": section["title"],
            "step_count": len(steps),
            "parameter_count": len(params),
            "steps": steps,
            "parameters": params,
            "reproducibility_checklist": checklist,
            "completeness": completeness,
            "applicable_items": [c["item"] for c in applicable],
            "not_applicable_items": [c["item"] for c in checklist
                                     if not c["applicable"]],
            "conflicts": conflicts,
            "missing_items": [c["item"] for c in missing],
        },
        "steps": steps,
        "parameters": params,
        "outline": structure.section_outline(doc),
        "evidence": book.to_list(),
        "uncertainty": uncertainty,
        "status": status,
        "materials": materials.describe_materials(docs),
    }
