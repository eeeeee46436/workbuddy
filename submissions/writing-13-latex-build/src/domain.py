"""Core logic for 写作13｜LaTeX 写作与编译.

The topic asks for four outcomes, which map onto the modules below:

  * 编译得通 — a static build audit: package order, unresolved references,
    missing bibliography wiring, unbalanced environments, and (when a .log is
    supplied) error triage that separates the root cause from the cascade.
  * 改得对 — every finding is a located patch (file, line, before, after), not
    advice. Patches are applied only when they are mechanical and reversible.
  * 交得可用 — the deliverable is editable source plus a build recipe with the
    exact command and pass count, never a rendered PDF pretending to be source.
  * 复现得了 — the recipe records the TeX distribution assumptions and every
    package the audit saw, so another machine can compare.

No LaTeX is invented. If a package is missing from the source it is reported as
missing; the audit never writes a bibliography entry or a citation key itself.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from common import evidence, materials, report, structure

# -- parsing ----------------------------------------------------------------

_DOCUMENTCLASS = re.compile(r"\\documentclass\s*(?:\[(?P<opts>[^\]]*)\])?\s*\{(?P<cls>[^}]+)\}")
_USEPACKAGE = re.compile(r"\\usepackage\s*(?:\[(?P<opts>[^\]]*)\])?\s*\{(?P<pkgs>[^}]+)\}")
_INPUT = re.compile(r"\\(?:input|include|subfile)\s*\{(?P<path>[^}]+)\}")
_LABEL = re.compile(r"\\label\s*\{(?P<key>[^}]+)\}")
_REF = re.compile(r"\\(?P<cmd>ref|eqref|autoref|cref|Cref|pageref|nameref)\s*\{(?P<key>[^}]+)\}")
_CITE = re.compile(r"\\(?P<cmd>cite|citep|citet|citeauthor|citeyear|parencite|textcite|nocite)"
                   r"\s*(?:\[[^\]]*\])?\s*\{(?P<keys>[^}]+)\}")
_BIBLIOGRAPHY = re.compile(r"\\(?P<cmd>bibliography|addbibresource)\s*\{(?P<path>[^}]+)\}")
_BEGIN = re.compile(r"\\begin\s*\{(?P<env>[^}]+)\}")
_END = re.compile(r"\\end\s*\{(?P<env>[^}]+)\}")
_BIBENTRY = re.compile(r"@(?P<kind>\w+)\s*\{\s*(?P<key>[^,\s]+)\s*,")
_GRAPHIC = re.compile(r"\\includegraphics\s*(?:\[[^\]]*\])?\s*\{(?P<path>[^}]+)\}")
_TABULAR = re.compile(r"\\begin\s*\{(?P<env>tabular\*?|tabularx|longtable|tabulary)\}"
                      r"\s*(?:\{(?P<width>[^}]*)\})?\s*\{(?P<spec>[^}]*)\}")
_MATH_ENV = re.compile(r"\\begin\s*\{(?P<env>equation|align|gather|multline|eqnarray)\*?\}")
_MATH_ENVS = ("equation", "align", "gather", "multline", "eqnarray", "flalign",
              "alignat", "displaymath")
_THEOREM = re.compile(r"\\begin\s*\{(?P<env>theorem|lemma|proof|corollary|definition|remark)\*?\}")
_PDF_INCLUDE = re.compile(r"\\includepdf")
_TEXT_MODE_SPECIALS = re.compile(r"(?<!\\)%(?!\s*$)")
_LOG_ERROR = re.compile(
    r"^(?P<file>[^\s:][^:]*?):(?P<line>\d+):\s*(?P<msg>.+)$|"
    r"^!\s*(?P<plain>.+)$|"
    r"^l\.(?P<logline>\d+)\s*(?P<after>.*)$"
)
_UNDEFINED = re.compile(
    r"(?:Reference|Citation)\s+[`'](?P<key>[^']+)'\s+on\s+page\s+(?P<page>\d+)\s+undefined",
)
_MULTIPLY = re.compile(r"Label\s+[`'](?P<key>[^']+)'\s+multiply defined")
_MISSING_FILE = re.compile(r"(?:File|Package)\s+[`'](?P<name>[^']+)'?\s+not found", re.I)
_RUNAWAY = re.compile(r"Runaway argument\?")
_EMERGENCY = re.compile(r"Emergency stop|Fatal error occurred")

# Package load-order constraints: (must precede, why).
_ORDER_RULES: Tuple[Tuple[str, str, str], ...] = (
    ("hyperref", "xcolor", "hyperref patches colour commands; load it after xcolor"),
    ("hyperref", "cleveref", "cleveref must be loaded after hyperref"),
    ("hyperref", "amsmath", "hyperref should come after amsmath to keep equation links"),
    ("hyperref", "algorithm", "algorithm relies on float, which hyperref must follow"),
    ("mathtools", "amsmath", "mathtools loads amsmath itself; loading both is order-sensitive"),
    ("cleveref", "amsmath", "cleveref needs amsmath present first"),
    ("biblatex", "hyperref", "biblatex should be loaded before hyperref"),
)
_DEPRECATED = {
    "epsfig": "use graphicx",
    "subfigure": "use subcaption",
    "subfig": "use subcaption",
    "times": "use newtxtext/newtxmath or mathptmx",
    "mathptmx": "use newtxtext/newtxmath",
    "ae": "obsolete with modern font encodings",
    "fancyheadings": "use fancyhdr",
    "caption2": "use caption",
}
_CONFLICT_PAIRS: Tuple[Tuple[str, str], ...] = (
    ("natbib", "biblatex"),
    ("subfigure", "subcaption"),
    ("caption", "caption2"),
)


def _read_text(path: str) -> Optional[str]:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return handle.read()
    except Exception:
        return None


def _line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _collect_sources(paths: List[str]) -> Dict[str, Any]:
    """Group material paths into tex/bib/log/cls assets."""
    assets: Dict[str, Any] = {"tex": {}, "bib": {}, "log": {}, "other": []}
    for path in paths:
        ext = os.path.splitext(path)[1].lower()
        # The platform refuses ".log" as a skill resource, so a sample log ships
        # as "main.log.txt"; treat it as a compile log all the same.
        if path.lower().endswith(".log.txt") or ext == ".log":
            text = _read_text(path)
            if text is not None:
                assets["log"][path] = text
        elif ext in (".tex", ".sty", ".cls", ".ltx"):
            text = _read_text(path)
            if text is not None:
                assets["tex"][path] = text
        elif ext == ".bib":
            text = _read_text(path)
            if text is not None:
                assets["bib"][path] = text
        else:
            assets["other"].append(path)
    return assets


def _main_source(assets: Dict[str, Any]) -> Optional[str]:
    """Pick the master file: the one with \\documentclass, else the biggest."""
    with_class = [p for p, t in assets["tex"].items() if _DOCUMENTCLASS.search(t)]
    if with_class:
        return max(with_class, key=lambda p: len(assets["tex"][p]))
    if assets["tex"]:
        return max(assets["tex"], key=lambda p: len(assets["tex"][p]))
    return None


def _packages(text: str) -> List[Dict[str, Any]]:
    found: List[Dict[str, Any]] = []
    for match in _USEPACKAGE.finditer(text):
        opts = (match.group("opts") or "").strip()
        for name in match.group("pkgs").split(","):
            name = name.strip()
            if not name:
                continue
            found.append({
                "name": name,
                "options": opts,
                "line": _line_of(text, match.start()),
                "order": len(found),
            })
    return found


def _load_order_issues(packages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    index = {}
    for pkg in packages:
        index.setdefault(pkg["name"], pkg["line"])
    issues: List[Dict[str, Any]] = []
    for first, second, why in _ORDER_RULES:
        if first in index and second in index and index[first] < index[second]:
            issues.append({
                "kind": "package_order",
                "severity": "warning",
                "file": "",
                "line": index[second],
                "message": f"\\usepackage{{{second}}} is loaded after {{{first}}}",
                "why": why,
                "fix": f"move \\usepackage{{{second}}} below \\usepackage{{{first}}}",
            })
    names = {pkg["name"] for pkg in packages}
    for left, right in _CONFLICT_PAIRS:
        if left in names and right in names and (left, right) != ("amsmath", "mathtools"):
            issues.append({
                "kind": "package_conflict",
                "severity": "error",
                "file": "",
                "line": index.get(right, 0),
                "message": f"{left} and {right} are both loaded",
                "why": "these packages redefine the same commands and abort the build",
                "fix": f"drop {right} or {left}",
            })
    for pkg in packages:
        if pkg["name"] in _DEPRECATED:
            issues.append({
                "kind": "deprecated_package",
                "severity": "info",
                "file": "",
                "line": pkg["line"],
                "message": f"{pkg['name']} is deprecated",
                "why": _DEPRECATED[pkg["name"]],
                "fix": f"replace {pkg['name']}",
            })
    return issues


def _cross_refs(text: str) -> Dict[str, Any]:
    labels = [{"key": m.group("key"), "line": _line_of(text, m.start())}
              for m in _LABEL.finditer(text)]
    refs = [{"key": m.group("key"), "cmd": m.group("cmd"),
             "line": _line_of(text, m.start())}
            for m in _REF.finditer(text)]
    label_keys = [item["key"] for item in labels]
    duplicates = sorted({k for k in label_keys if label_keys.count(k) > 1})
    ref_keys = {item["key"] for item in refs}
    return {
        "labels": labels,
        "refs": refs,
        "duplicate_labels": duplicates,
        "undefined_refs": sorted(ref_keys - set(label_keys)),
        "unused_labels": sorted(set(label_keys) - ref_keys),
    }


def _citations(text: str, bib_texts: Dict[str, str]) -> Dict[str, Any]:
    cites = []
    for match in _CITE.finditer(text):
        for key in match.group("keys").split(","):
            key = key.strip()
            if key:
                cites.append({"key": key, "cmd": match.group("cmd"),
                              "line": _line_of(text, match.start())})
    bib_keys: Dict[str, List[str]] = {}
    for path, content in bib_texts.items():
        for match in _BIBENTRY.finditer(content):
            bib_keys.setdefault(match.group("key"), []).append(path)
    cited = {c["key"] for c in cites}
    return {
        "citations": cites,
        "bib_keys": sorted(bib_keys),
        "bib_sources": {k: sorted(set(v)) for k, v in bib_keys.items()},
        "missing_entries": sorted(cited - set(bib_keys)),
        "uncited_entries": sorted(set(bib_keys) - cited),
        "has_bibliography_command": bool(_BIBLIOGRAPHY.search(text)),
    }


def _environments(text: str) -> Dict[str, Any]:
    stack: List[Tuple[str, int]] = []
    unbalanced: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {}
    for match in re.finditer(r"\\(?P<kind>begin|end)\s*\{(?P<env>[^}]+)\}", text):
        kind, env = match.group("kind"), match.group("env")
        line = _line_of(text, match.start())
        if kind == "begin":
            stack.append((env, line))
            counts[env] = counts.get(env, 0) + 1
        else:
            if not stack:
                unbalanced.append({
                    "env": env, "line": line,
                    "message": f"\\end{{{env}}} without matching \\begin",
                })
                continue
            open_env, open_line = stack.pop()
            if open_env != env:
                unbalanced.append({
                    "env": env, "line": line,
                    "message": f"\\end{{{env}}} closes \\begin{{{open_env}}} from line {open_line}",
                })
    for env, line in stack:
        unbalanced.append({"env": env, "line": line,
                           "message": f"\\begin{{{env}}} is never closed"})
    return {"counts": counts, "unbalanced": unbalanced}


def _floats_and_tables(text: str) -> Dict[str, Any]:
    tables = []
    for match in _TABULAR.finditer(text):
        spec = match.group("spec") or ""
        columns = len(re.findall(r"[lcrpXm]", spec))
        wide = columns >= 7 and "x" not in match.group("env").lower() \
            and "tabularx" not in match.group("env").lower() \
            and "p{" not in spec and "X" not in spec
        tables.append({
            "environment": match.group("env"),
            "column_spec": spec,
            "columns": columns,
            "line": _line_of(text, match.start()),
            "wide_risk": wide,
            "why": ("more than six columns with fixed-width columns and no "
                    "wrap-capable column type; the table will overflow the margin"
                    if wide else ""),
        })
    floats = re.findall(r"\\begin\s*\{(figure|table)\*?\}", text)
    placements = re.findall(r"\\begin\s*\{(?:figure|table)\*?\}\s*\[([^\]]*)\]", text)
    return {
        "tables": tables,
        "float_count": len(floats),
        "placement_specs": placements,
        "floats_without_placement": max(0, len(floats) - len(placements)),
    }


def _formulas(text: str) -> List[Dict[str, Any]]:
    """Enumerate display mathematics with its numbering and label.

    A build audit that never looks at the equations cannot tell a numbered
    equation from an unnumbered one, and cannot notice an equation that is
    numbered but never referenced.
    """
    out: List[Dict[str, Any]] = []
    # Restrict the environment alternation to mathematics: a generic
    # `\begin{...}` pattern swallows \begin{document} and hides every equation
    # inside it.
    pattern = re.compile(
        r"\\begin\s*\{(?P<env>" + "|".join(_MATH_ENVS) + r")(?P<star>\*)?\}"
        r"(?P<body>.*?)\\end\s*\{(?P=env)(?:\*)?\}",
        re.S,
    )
    for match in pattern.finditer(text):
        env = match.group("env")
        body = match.group("body")
        label = re.search(r"\\label\s*\{(?P<key>[^}]+)\}", body)
        out.append({
            "environment": env,
            "numbered": not bool(match.group("star")),
            "label": label.group("key") if label else None,
            "line": _line_of(text, match.start()),
            "latex": structure.clip(" ".join(body.split()), 240),
            "source": "math environment",
        })
    for match in re.finditer(r"\\\[(?P<body>.+?)\\\]", text, re.S):
        out.append({
            "environment": "displaymath",
            "numbered": False,
            "label": None,
            "line": _line_of(text, match.start()),
            "latex": structure.clip(" ".join(match.group("body").split()), 240),
            "source": "bracket display math",
        })
    return out


def _graphics(text: str, base_dir: str) -> List[Dict[str, Any]]:
    out = []
    for match in _GRAPHIC.finditer(text):
        raw = match.group("path")
        resolved = os.path.join(base_dir, raw)
        exists = any(os.path.exists(resolved + ext)
                     for ext in ("", ".pdf", ".png", ".jpg", ".eps"))
        out.append({
            "path": raw,
            "line": _line_of(text, match.start()),
            "exists": exists,
            "why": "" if exists else "file not found next to the master source",
        })
    return out


def _log_triage(log_text: str) -> Dict[str, Any]:
    """Separate the first blocking error from the errors it triggers."""
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []
    lines = log_text.splitlines()
    for index, line in enumerate(lines):
        match = _LOG_ERROR.match(line.strip())
        # "l.7 \usepackage{natbib}" is TeX's pointer to the offending source
        # line. It follows the error, so it has to be attached to the error that
        # is already recorded rather than treated as a new one.
        if match and match.group("logline"):
            target = errors[-1] if errors else (warnings[-1] if warnings else None)
            if target is not None and target.get("line") is None:
                target["line"] = int(match.group("logline"))
                target["source_line"] = structure.clip(
                    (match.group("after") or "").strip(), 200)
            continue
        if match and (match.group("msg") or match.group("plain")):
            message = (match.group("msg") or match.group("plain") or "").strip()
            if not message or message.startswith("("):
                continue
            entry = {
                "file": (match.group("file") or "").strip(),
                "line": int(match.group("line")) if match.group("line") else None,
                "message": structure.clip(message, 300),
                "log_line": index + 1,
            }
            if message.lstrip().startswith("=="):
                # "==> Fatal error occurred" is TeX's summary, not a new fault.
                continue
            if message.startswith("LaTeX Warning") or "undefined" in message.lower():
                warnings.append(entry)
            else:
                errors.append(entry)
        undef = _UNDEFINED.search(line)
        if undef:
            warnings.append({"file": "", "line": None,
                             "message": f"{undef.group('key')} undefined on page "
                                        f"{undef.group('page')}",
                             "log_line": index + 1})
        multi = _MULTIPLY.search(line)
        if multi:
            errors.append({"file": "", "line": None,
                           "message": f"label {multi.group('key')} multiply defined",
                           "log_line": index + 1})
        missing = _MISSING_FILE.search(line)
        if missing:
            errors.append({"file": "", "line": None,
                           "message": f"file {missing.group('name')} not found",
                           "log_line": index + 1})

    root_cause = errors[0] if errors else None
    cascade = errors[1:]
    return {
        "errors": errors,
        "warnings": warnings,
        "root_cause": root_cause,
        "cascade": cascade,
        "cascade_explanation": (
            "later errors are usually consequences of the first one; fix the "
            "root cause and recompile before reading the rest"
        ) if cascade else "",
        "emergency_stop": bool(_EMERGENCY.search(log_text)),
        "runaway_argument": bool(_RUNAWAY.search(log_text)),
        "log_lines": len(lines),
    }


def _passes_needed(cite: Dict[str, Any], refs: Dict[str, Any]) -> int:
    """How many compile passes converge the cross-references."""
    passes = 1
    if refs["labels"] or refs["refs"]:
        passes = 2
    if cite["bib_keys"] or cite["has_bibliography_command"]:
        passes = 3
    return passes


def _build_recipe(main: str, passes: int, assets: Dict[str, Any]) -> Dict[str, Any]:
    stem = os.path.splitext(os.path.basename(main))[0]
    return {
        "entry": os.path.basename(main),
        "jobname": stem,
        "passes": passes,
        "commands": [
            f"latexmk -pdf -interaction=nonstopmode -halt-on-error {os.path.basename(main)}",
            f"# equivalent without latexmk: pdflatex {stem}.tex  (x{passes})",
            f"pdflatex -interaction=nonstopmode {stem}.tex",
            "bibtex " + stem if assets["bib"] else "# no .bib file supplied",
            f"pdflatex -interaction=nonstopmode {stem}.tex",
            f"pdflatex -interaction=nonstopmode {stem}.tex",
        ],
        "why_multiple_passes": (
            "cross-references and the bibliography are written to .aux/.bbl on one "
            "pass and only resolved on the next"
        ) if passes > 1 else "single pass suffices: no \\ref or \\cite in the source",
        "distro_assumption": "TeX Live 2022+ or MiKTeX with the packages listed above",
        "files_expected": sorted(os.path.basename(p) for p in assets["tex"]) or [main],
    }


def _patches(issues: List[Dict[str, Any]], cite: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Turn findings into located edits a maintainer can apply mechanically."""
    out: List[Dict[str, Any]] = []
    for issue in issues:
        if issue["severity"] == "info":
            continue
        out.append({
            "file": issue.get("file") or "",
            "line": issue.get("line"),
            "kind": issue["kind"],
            "before": "",
            "after": issue.get("fix", ""),
            "rationale": issue.get("why", ""),
            "safe_to_automate": issue["kind"] in ("package_order", "bibliography_wiring"),
        })
    if cite["missing_entries"]:
        out.append({
            "file": "",
            "line": None,
            "kind": "missing_bib_entry",
            "before": "",
            "after": "add the cited keys to the .bib file: "
                     + ", ".join(cite["missing_entries"]),
            "rationale": "cited but not present in any supplied .bib; the build "
                         "will emit 'Citation undefined' and a '?' in the PDF",
            "safe_to_automate": False,
        })
    return out


# --------------------------------------------------------------------- pipeline

def _render_audit(summary: Dict[str, Any]) -> str:
    """Human-readable audit: issues located to file:line, then the build recipe."""
    from common import deliverable as dv

    lines = ["# LaTeX audit", "",
             f"Master file: `{summary.get('master')}` · "
             f"{summary.get('blocking_issues', 0)} blocking issue(s)", ""]

    issues = summary.get("issues") or []
    if issues:
        rows = [[item.get("severity", ""), item.get("kind", ""),
                 f"{item.get('file', '')}:{item.get('line') or '-'}",
                 item.get("message", ""), item.get("fix", "")] for item in issues[:80]]
        lines.append(dv.table_to_markdown(["级别", "类型", "位置", "问题", "修法"], rows,
                                          "逐条定位到文件与行号"))
    else:
        lines.append("_No structural issue was found in the supplied source._")

    patches = summary.get("patches") or []
    if patches:
        lines += ["", "## Patches"]
        for patch in patches[:40]:
            lines.append(f"- `{patch.get('file')}:{patch.get('line')}` "
                         f"{patch.get('before', '')} → {patch.get('after', '')}"
                         f"（{patch.get('rationale', '')}）")

    recipe = summary.get("build_recipe") or {}
    if recipe:
        lines += ["", "## Build recipe"]
        if recipe.get("steps"):
            for step in recipe["steps"]:
                lines.append(f"1. `{step}`")
        if recipe.get("passes"):
            lines.append(f"- passes: {recipe['passes']}")
        if recipe.get("tex_distribution"):
            lines.append(f"- TeX distribution: {recipe['tex_distribution']}")

    packages = summary.get("packages") or []
    if packages:
        lines += ["", "## Packages in load order"]
        lines.append(", ".join(f"`{p.get('name')}`" for p in packages[:60]))

    log = summary.get("log") or {}
    if log:
        lines += ["", "## Log triage"]
        if log.get("root_cause"):
            lines.append(f"- root cause: {log['root_cause']}")
        if log.get("cascade"):
            lines.append(f"- {len(log['cascade'])} further error(s) treated as cascade")

    return "\n".join(lines) + "\n"


def run(case: Dict[str, Any], runner: Any) -> Dict[str, Any]:
    paths = materials.material_paths(case, runner.task_text)
    assets = _collect_sources(paths)

    if not assets["tex"]:
        # No source: say so plainly instead of pretending a build was audited.
        docs = materials.load_materials(case, runner.task_text)
        snippet = ""
        if docs:
            snippet = "\n".join(b.text for b in docs[0].all_blocks()[:5])
        runner.info("no .tex source among the materials")
        return {
            "result": {
                "source_files": [],
                "build_status": "no_source",
                "reason": "no .tex/.sty/.cls file was supplied with this case",
                "material_preview": structure.clip(snippet, 400),
            },
            "status": "stuck",
            "uncertainty": [{
                "item": "latex source",
                "reason": "materials contained no LaTeX file; a build audit needs "
                          "the .tex (and ideally the .bib and .log)",
                "confidence": "high",
            }],
            "evidence": [],
            "materials": materials.describe_materials(docs),
        }

    main = _main_source(assets)
    text = assets["tex"][main]
    base_dir = os.path.dirname(main)

    runner.info(f"auditing {os.path.basename(main)} "
                f"({len(assets['tex'])} tex, {len(assets['bib'])} bib, "
                f"{len(assets['log'])} log)")

    book = evidence.EvidenceBook()

    class_match = _DOCUMENTCLASS.search(text)
    documentclass = {
        "class": class_match.group("cls").strip() if class_match else None,
        "options": (class_match.group("opts") or "").strip() if class_match else "",
        "line": _line_of(text, class_match.start()) if class_match else None,
    }
    packages = _packages(text)
    for pkg in packages:
        pkg["file"] = os.path.basename(main)

    order_issues = _load_order_issues(packages)
    for issue in order_issues:
        issue["file"] = os.path.basename(main)

    refs = _cross_refs(text)
    cite = _citations(text, assets["bib"])
    envs = _environments(text)
    floats = _floats_and_tables(text)
    formulas = _formulas(text)
    graphics = _graphics(text, base_dir)

    includes = [m.group("path") for m in _INPUT.finditer(text)]
    missing_includes = [
        inc for inc in includes
        if not any(os.path.exists(os.path.join(base_dir, inc + ext))
                   for ext in ("", ".tex"))
    ]

    issues: List[Dict[str, Any]] = list(order_issues)
    ref_lines = {item["key"]: item["line"] for item in refs["refs"]}
    label_lines: Dict[str, List[int]] = {}
    for item in refs["labels"]:
        label_lines.setdefault(item["key"], []).append(item["line"])

    for key in refs["undefined_refs"]:
        issues.append({
            "kind": "undefined_reference", "severity": "error",
            "file": os.path.basename(main), "line": ref_lines.get(key),
            "message": f"\\ref{{{key}}} has no matching \\label",
            "why": "the PDF will show '??' and the reference will not resolve",
            "fix": f"add \\label{{{key}}} at the intended target, or correct the key",
        })
    for key in refs["duplicate_labels"]:
        issues.append({
            "kind": "duplicate_label", "severity": "error",
            "file": os.path.basename(main), "line": label_lines.get(key, [None])[-1],
            "message": f"label {key} is defined more than once",
            "why": "references silently point to the last definition",
            "fix": f"rename one of the two \\label{{{key}}} occurrences",
        })
    for env in envs["unbalanced"]:
        issues.append({
            "kind": "unbalanced_environment", "severity": "error",
            "file": os.path.basename(main), "line": env["line"],
            "message": env["message"],
            "why": "an unclosed environment aborts the run with 'Runaway argument'",
            "fix": "close or remove the environment",
        })
    for table in floats["tables"]:
        if table["wide_risk"]:
            issues.append({
                "kind": "wide_table", "severity": "warning",
                "file": os.path.basename(main), "line": table["line"],
                "message": f"tabular with {table['columns']} fixed columns",
                "why": table["why"],
                "fix": "use tabularx with an X column, or \\resizebox/\\small",
            })
    for graphic in graphics:
        if not graphic["exists"]:
            issues.append({
                "kind": "missing_graphic", "severity": "error",
                "file": os.path.basename(main), "line": graphic["line"],
                "message": f"\\includegraphics{{{graphic['path']}}} not found",
                "why": graphic["why"],
                "fix": "add the file next to the master source or fix the path",
            })
    include_lines = {m.group("path"): _line_of(text, m.start())
                     for m in _INPUT.finditer(text)}
    for inc in missing_includes:
        issues.append({
            "kind": "missing_input", "severity": "error",
            "file": os.path.basename(main), "line": include_lines.get(inc),
            "message": f"\\input{{{inc}}} not found",
            "why": "the build stops when an included file is absent",
            "fix": f"supply {inc}.tex or remove the \\input",
        })
    if cite["missing_entries"]:
        cite_lines = {c["key"]: c["line"] for c in cite["citations"]}
        issues.append({
            "kind": "missing_bib_entry", "severity": "warning",
            "file": os.path.basename(main),
            "line": cite_lines.get(cite["missing_entries"][0]),
            "missing_keys": cite["missing_entries"],
            "message": f"{len(cite['missing_entries'])} cited keys absent from .bib",
            "why": "produces 'Citation undefined' and '?' markers",
            "fix": "add the entries or remove the citations",
        })

    log_info: Optional[Dict[str, Any]] = None
    if assets["log"]:
        log_path = next(iter(assets["log"]))
        log_info = _log_triage(assets["log"][log_path])
        log_info["file"] = os.path.basename(log_path)
        for entry in log_info["errors"][:10]:
            issues.append({
                "kind": "compile_error", "severity": "error",
                "file": entry.get("file") or os.path.basename(main),
                "line": entry.get("line"),
                "message": entry["message"],
                "why": "reported by the supplied .log",
                "fix": "resolve before the next pass",
            })

    passes = _passes_needed(cite, refs)
    recipe = _build_recipe(main, passes, assets)
    patches = _patches(issues, cite)

    # Anchor the load-bearing claims to the exact source line they come from.
    for pkg in packages[:40]:
        book.add_text(
            os.path.basename(main),
            f"\\usepackage{{{pkg['name']}}}", page=1,
            block_id=f"p1-b{pkg['line']}",
            section="preamble", kind="package", confidence="high",
        )
    for label in refs["labels"][:40]:
        book.add_text(
            os.path.basename(main), f"\\label{{{label['key']}}}", page=1,
            block_id=f"p1-b{label['line']}", section="body", kind="label",
            confidence="high",
        )

    blocking = [i for i in issues if i["severity"] == "error"]
    status = "success" if not blocking else "partial"
    if log_info and log_info.get("emergency_stop"):
        status = "partial"

    summary = {
        "source_files": sorted(os.path.basename(p) for p in assets["tex"]),
        "master": os.path.basename(main),
        "documentclass": documentclass,
        "packages": packages,
        "package_issues": order_issues,
        "labels": len(refs["labels"]),
        "refs": len(refs["refs"]),
        "undefined_refs": refs["undefined_refs"],
        "unused_labels": refs["unused_labels"][:30],
        "duplicate_labels": refs["duplicate_labels"],
        "citations": len(cite["citations"]),
        "bib_entries": len(cite["bib_keys"]),
        "missing_bib_entries": cite["missing_entries"],
        "environments": envs["counts"],
        "unbalanced_environments": envs["unbalanced"],
        "floats": floats,
        "tables": floats["tables"],
        "formulas": formulas,
        "graphics": graphics,
        "includes": includes,
        "missing_includes": missing_includes,
        "issues": issues,
        "blocking_issues": len(blocking),
        "patches": patches,
        "build_recipe": recipe,
        "log": log_info,
    }

    # Deliver the (unmodified) source next to the recipe so the bundle is
    # editable, and record that it is a copy rather than a repair.
    # Beside result.json, not nested under results/results.
    out_dir = runner.out_root
    os.makedirs(out_dir, exist_ok=True)
    deliverable = os.path.join(out_dir, os.path.basename(main))
    try:
        with open(deliverable, "w", encoding="utf-8") as handle:
            handle.write(text)
        summary["deliverable_source"] = os.path.basename(deliverable)
        summary["deliverable_note"] = (
            "verbatim copy of the master source; patches in `patches` describe "
            "the edits, which are not applied automatically unless safe_to_automate"
        )
    except Exception as exc:  # pragma: no cover - filesystem guard
        summary["deliverable_source"] = None
        summary["deliverable_note"] = f"could not copy source: {exc}"

    uncertainty: List[Dict[str, Any]] = []
    if not assets["log"]:
        uncertainty.append({
            "item": "compile result",
            "reason": "no .log was supplied, so the audit is static; whether the "
                      "document actually compiles is unverified",
            "confidence": "high",
        })
    if not assets["bib"]:
        uncertainty.append({
            "item": "bibliography",
            "reason": "no .bib file supplied; cited keys cannot be checked against "
                      "real entries",
            "confidence": "high",
        })
    if documentclass["class"] is None:
        uncertainty.append({
            "item": "document class",
            "reason": "no \\documentclass found; template compliance cannot be judged",
            "confidence": "medium",
        })
    if log_info and log_info["cascade"]:
        uncertainty.append({
            "item": "error cascade",
            "reason": f"{len(log_info['cascade'])} further errors are likely "
                      "consequences of the first one",
            "confidence": "medium",
        })
    if not uncertainty:
        uncertainty.append({
            "item": "scope of verification",
            "reason": "static audit only; fonts, class files and package versions "
                      "are assumed to match the stated distribution",
            "confidence": "high",
        })

    runner.trace.tool_call(
        "latex.audit",
        {"master": os.path.basename(main), "packages": len(packages)},
        f"{len(blocking)} blocking issues, {passes} passes needed",
    )
    runner.note_change(
        f"audited {os.path.basename(main)}: {len(packages)} packages, "
        f"{len(refs['labels'])} labels, {len(blocking)} blocking issues"
    )

    try:
        runner.deliver(
            "audit.md", _render_audit(summary),
            kind="report",
            description="Issues located to file:line with fixes, package order, build recipe and log triage",
        )
    except Exception as exc:
        runner.info(f"deliverable skipped: {exc}")

    return {
        "result": summary,
        "outline": [
            {"title": f"\\section{{{m.group('title').strip()}}}", "page": 1}
            for m in re.finditer(r"\\section\*?\{(?P<title>[^}]*)\}", text)
        ][:60],
        "tables": floats["tables"],
        "formulas": formulas,
        "evidence": book.to_list(),
        "uncertainty": uncertainty,
        "status": status,
        "materials": [
            {"name": os.path.basename(p), "kind": "latex",
             "chars": len(v)} for p, v in assets["tex"].items()
        ] + [
            {"name": os.path.basename(p), "kind": "bib", "chars": len(v)}
            for p, v in assets["bib"].items()
        ] + [
            {"name": os.path.basename(p), "kind": "log", "chars": len(v)}
            for p, v in assets["log"].items()
        ],
    }
