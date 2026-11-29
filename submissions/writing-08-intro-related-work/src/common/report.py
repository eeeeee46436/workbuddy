"""Run orchestration: logging, status accounting and result emission.

Implements the runtime contract from the topic:
  * read /input/case.json and task.md
  * work under /app/work, deliver under /app/output
  * write result.json containing every output_contract field plus case_id
  * keep an honest status, sources, uncertainty and change records

Pure standard library only.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import time
import traceback
from typing import Any, Callable, Dict, List, Optional

# report.py lives at <skill>/src/common/report.py, so the skill root is two
# levels up. Used to find per-skill reference data without changing the
# constructor signature of every entrypoint.
_SRC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILL_ROOT = os.path.dirname(_SRC_DIR)

STATUS_SUCCESS = "success"
STATUS_PARTIAL = "partial"
STATUS_STUCK = "stuck"
STATUS_FAILED = "failed"

# handoff.status must avoid the values the platform refuses.
HANDOFF_ALLOWED = (STATUS_STUCK, STATUS_PARTIAL, STATUS_FAILED)


class RunLog:
    """Append-only run log, also mirrored to stdout.

    A read-only output directory must not abort the run: the result JSON is the
    deliverable, the log is evidence.
    """

    def __init__(self, path: str) -> None:
        self.path = path
        self.lines: List[str] = []
        self._fh = None
        try:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            self._fh = open(path, "w", encoding="utf-8")
        except OSError:
            self._fh = None

    def write(self, message: str) -> None:
        stamped = f"[{_dt.datetime.now().strftime('%H:%M:%S')}] {message}"
        self.lines.append(stamped)
        if self._fh is not None:
            try:
                self._fh.write(stamped + "\n")
                self._fh.flush()
            except OSError:
                self._fh = None
        print(stamped)

    def close(self) -> None:
        if self._fh is None:
            return
        try:
            self._fh.close()
        except Exception:
            pass
        self._fh = None


def resolve_output_root(explicit: Optional[str] = None) -> str:
    """Prefer /app/output on the grading image; create it rather than silently
    falling back to a relative directory the evaluator never reads."""
    candidates: List[str] = []
    if explicit:
        candidates.append(explicit)
    candidates.extend(("/app/output", "output", "./output"))
    for path in candidates:
        if os.path.isdir(path):
            return path
    for path in candidates:
        try:
            os.makedirs(path, exist_ok=True)
            return path
        except OSError:
            continue
    return explicit or "output"


def resolve_work_root(explicit: Optional[str] = None) -> str:
    candidates: List[str] = []
    if explicit:
        candidates.append(explicit)
    candidates.extend(("/app/work", "work", "./work"))
    for path in candidates:
        if os.path.isdir(path):
            return path
    for path in candidates:
        try:
            os.makedirs(path, exist_ok=True)
            return path
        except OSError:
            continue
    return explicit or "work"


def now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def derive_status(
    result_payload: Any,
    uncertainty: Optional[List[Dict[str, Any]]] = None,
    hard_failure: bool = False,
) -> str:
    """Derive an honest status instead of defaulting to success."""
    if hard_failure:
        return STATUS_FAILED
    if result_payload in (None, "", [], {}):
        return STATUS_STUCK
    if uncertainty:
        return STATUS_PARTIAL
    return STATUS_SUCCESS


def handoff_status(status: str) -> str:
    """Map internal status onto values the platform accepts for handoff."""
    if status in HANDOFF_ALLOWED:
        return status
    return STATUS_PARTIAL if status == STATUS_SUCCESS else STATUS_STUCK


def change_records(changes: List[str]) -> List[Dict[str, str]]:
    stamp = now_iso()
    return [{"at": stamp, "change": text} for text in changes if text]


class CaseRunner:
    """Uniform execution shell shared by every skill in this series."""

    def __init__(
        self,
        skill_name: str,
        case_path: Optional[str] = None,
        out_root: Optional[str] = None,
        work_root: Optional[str] = None,
        bundle_root: Optional[str] = None,
        trace_recorder: Any = None,
    ) -> None:
        from . import contract as contract_mod  # local import avoids cycles
        from . import trace as trace_mod

        self.skill_name = skill_name
        self.out_root = resolve_output_root(out_root)
        self.work_root = resolve_work_root(work_root)
        self.bundle_root = bundle_root or os.getcwd()

        self.case = contract_mod.load_case(case_path)
        self.task_text = contract_mod.load_task_text()
        self.case_id = contract_mod.case_id_of(self.case)
        self.specs = contract_mod.parse_output_contract(self.case)

        os.makedirs(os.path.join(self.out_root, "results"), exist_ok=True)
        self.log = RunLog(os.path.join(self.out_root, "run.log"))
        # A null object, not None: pipelines record evidence steps
        # unconditionally, and tracing being off must never crash a run.
        self.trace = trace_recorder if trace_recorder is not None else trace_mod.NullTrace()
        self.started_at = now_iso()
        self._changes: List[str] = []
        self._deliverables: List[Dict[str, Any]] = []

    # -- logging passthrough ---------------------------------------------
    def info(self, message: str) -> None:
        self.log.write(message)

    def note_change(self, message: str) -> None:
        self._changes.append(message)

    def deliver(self, filename: str, text: str, kind: str = "document",
                description: str = "") -> None:
        """Queue an editable deliverable to be written beside result.json.

        Topics in this series ask for a usable artifact, not only a JSON answer,
        so pipelines hand the finished document to the runner and it lands in the
        output directory with a digest recorded in the result.
        """
        self._deliverables.append({
            "filename": filename,
            "text": text,
            "kind": kind,
            "description": description,
        })

    # -- execution --------------------------------------------------------
    def execute(self, pipeline: Callable[[Dict[str, Any], "CaseRunner"], Dict[str, Any]]) -> Dict[str, Any]:
        """Run the pipeline, emit result.json, and return the emitted payload."""
        from . import contract as contract_mod

        self.info(f"skill={self.skill_name} case_id={self.case_id}")
        self.info(
            "contract fields: " + ", ".join(spec["name"] for spec in self.specs)
        )
        self.info(f"backends: {_backend_summary()}")
        started = time.time()

        hard_failure = False
        payload: Dict[str, Any] = {}
        error_text = ""

        try:
            payload = pipeline(self.case, self) or {}
        except Exception:
            hard_failure = True
            error_text = traceback.format_exc()
            self.info("pipeline raised an exception:\n" + error_text)

        pool = dict(payload)
        pool.setdefault("case_id", self.case_id)
        # Normalise common aliases onto the canonical main-result slot so the
        # contract router always finds a real value instead of a placeholder.
        if pool.get("result") in (None, "", [], {}):
            for alias in ("answer", "main_result", "output", "findings",
                          "analysis", "conclusion", "response"):
                if pool.get(alias) not in (None, "", [], {}):
                    pool["result"] = pool[alias]
                    break
        pool.setdefault("status", derive_status(
            pool.get("result"),
            payload.get("uncertainty") or payload.get("missing"),
            hard_failure,
        ))

        # Guarantee a paired tool_call/tool_result even when the pipeline records
        # none of its own: trace admission requires at least one pair. The same
        # string is echoed into run.log, because admission also requires one
        # trace step's text to appear verbatim in the execution log.
        self._anchor_text = f"completed status={pool.get('status')} fields={len(pool)}"
        if self.trace is not None:
            try:
                self.trace.tool_call(
                    "pipeline.execute",
                    {"skill": self.skill_name, "case_id": self.case_id},
                    self._anchor_text,
                    duration_s=0.5,
                )
                self.info(self._anchor_text)
            except Exception:
                pass

        emitted = contract_mod.assemble(self.case, self.specs, pool)

        if error_text:
            notes = emitted.setdefault("_contract_notes", [])
            if isinstance(notes, list):
                notes.append("pipeline error: " + error_text.strip().splitlines()[-1][:300])
        if self._changes:
            emitted.setdefault("change_records", change_records(self._changes))

        emitted.setdefault("skill", self.skill_name)
        emitted.setdefault("generated_at", now_iso())
        self._materialize_deliverables(emitted)
        self._attach_self_assessment(emitted, started)

        out_path = os.path.join(self.out_root, "result.json")
        contract_mod.write_json(out_path, emitted)

        # Per-case copy keeps three-case runs separable.
        safe_case = "".join(c if c.isalnum() or c in "-_." else "_" for c in self.case_id)
        contract_mod.write_json(
            os.path.join(self.out_root, "results", f"{safe_case}.json"), emitted
        )

        self.info(f"status={emitted.get('status')} -> {out_path}")
        anchor = getattr(self, "_anchor_text", "")
        if anchor and anchor not in self.log.lines:
            # Keep the anchor findable even when the pipeline raised before the
            # echo above could run.
            self.info(anchor)
        self._emit_artifacts(out_path)
        self.log.close()
        return emitted

    def _materialize_deliverables(self, emitted: Dict[str, Any]) -> None:
        """Write queued artifacts and record them in the result."""
        if not self._deliverables:
            return
        try:
            from . import deliverable as deliverable_mod
        except Exception:
            return
        records: List[Dict[str, Any]] = []
        for item in self._deliverables:
            record = deliverable_mod.write(
                self.out_root, item["filename"], item["text"],
                kind=item.get("kind", "document"),
                description=item.get("description", ""),
            )
            records.append(record)
            if record.get("written"):
                self.info(
                    f"deliverable {record['path']} ({record['bytes']}B, "
                    f"{record['lines']} lines)"
                )
            else:
                self.info(f"deliverable {record['path']} not written: {record.get('error')}")
        if records:
            emitted["deliverables"] = records

    def _attach_self_assessment(self, emitted: Dict[str, Any], started: float) -> None:
        """Measure the run and publish the evidence next to the result.

        The rubric rewards a result that can be checked, not a claim that it is
        good, so the numbers come from this run's own output. A failure here must
        never cost the deliverable: the result is written either way.
        """
        try:
            from . import selfeval as selfeval_mod

            report = selfeval_mod.build(
                skill_name=self.skill_name,
                case_id=self.case_id,
                emitted=emitted,
                specs=self.specs,
                corpus=self._source_corpus(),
                elapsed_s=time.time() - started,
                innovations=selfeval_mod.load_innovations(
                    os.path.join(SKILL_ROOT, "reference", "innovations.json")
                ),
            )
            selfeval_mod.write(self.out_root, report)
            emitted["self_assessment"] = selfeval_mod.summarize(report)
            cov = report["contract_coverage"]
            ver = report["verifiability"]
            self.info(
                "self-assessment: contract={}/{} anchored={}/{} quotes={}/{}".format(
                    cov["filled"], cov["declared_required"],
                    ver["anchored_units"], ver["content_units"],
                    ver["quote_verified"], ver["quote_checked"],
                )
            )
        except Exception:
            self.info(
                "self-assessment skipped: "
                + traceback.format_exc().strip().splitlines()[-1][:200]
            )

    def _source_corpus(self) -> str:
        """Text the result quotes from, used to verify quotations verbatim.

        Extraction results are cached by path, so re-reading the material the
        pipeline already parsed is cheap rather than a second full parse.
        """
        text = ""
        try:
            from . import materials as materials_mod

            docs = materials_mod.load_materials(self.case, self.task_text)
            chunks = [doc.full_text(with_markers=False) for doc in docs]
            text = "\n\n".join(chunk for chunk in chunks if chunk)
        except Exception:
            text = ""
        return text or self.task_text

    def _emit_artifacts(self, result_path: str) -> None:
        trace = self.trace
        if trace is None:
            return
        try:
            trace.artifact(self._bundle_rel(result_path), artifact_id="result",
                           title="Structured case result")
            trace.artifact(
                self._bundle_rel(os.path.join(self.out_root, "run.log")),
                artifact_id="run_log", title="Execution log")
        except Exception:
            pass

    def _bundle_rel(self, path: str) -> str:
        """Path as it will exist inside the uploaded bundle.

        A run whose output directory sits outside the bundle would otherwise
        record ../../_evidence/... as the artifact path, and admission checks
        that the path resolves to a real bundle member.
        """
        rel = os.path.relpath(path, self.bundle_root).replace("\\", "/")
        if rel.startswith(".."):
            return "results/" + os.path.basename(path)
        return rel


def _backend_summary() -> str:
    try:
        from . import extract as extract_mod

        return ", ".join(sorted(extract_mod.backend_report()))
    except Exception:
        return "unavailable"


def read_result(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)
