#!/usr/bin/env python3
"""Uniform entrypoint for every skill in the product-arena series.

Reads /input/case.json + /input/task.md, delegates to pipeline.process(), then
writes /app/output/result.json plus execution evidence and a trace.

Environment overrides (all optional):
    CASE_PATH     explicit path to case.json
    OUTPUT_DIR    where result.json and run.log are written
    BUNDLE_ROOT   root used to make trace artifact paths relative
    NO_TRACE      set to 1 to skip trace emission
"""

from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PKG_PARENT = os.path.dirname(HERE)
for path in (HERE, PKG_PARENT):
    if path not in sys.path:
        sys.path.insert(0, path)

from common import report as report_mod  # noqa: E402
from common import trace as trace_mod  # noqa: E402
from pipeline import process  # noqa: E402

SKILL_NAME = os.environ.get("SKILL_NAME") or os.path.basename(PKG_PARENT)


def main() -> int:
    case_path = os.environ.get("CASE_PATH") or None
    out_root = os.environ.get("OUTPUT_DIR") or None
    bundle_root = os.environ.get("BUNDLE_ROOT") or os.getcwd()
    work_root = os.environ.get("WORK_DIR") or None
    want_trace = os.environ.get("NO_TRACE", "0") not in ("1", "true", "True")

    recorder = None
    if want_trace:
        recorder = trace_mod.TraceRecorder(bundle_root=bundle_root, wall_time_s=120.0)
        recorder.thought(
            "Plan the run",
            "Load the case contract, extract the source material, produce evidence-backed output.",
        )

    runner = report_mod.CaseRunner(
        skill_name=SKILL_NAME,
        case_path=case_path,
        out_root=out_root,
        work_root=work_root,
        bundle_root=bundle_root,
        trace_recorder=recorder,
    )

    if recorder is not None:
        recorder.decision(
            "Contract-first assembly",
            "Every output_contract field is emitted explicitly; unmapped fields get a labelled placeholder.",
        )
        recorder.tool_call(
            "contract.parse",
            {"case_id": runner.case_id, "fields": [s["name"] for s in runner.specs]},
            f"parsed {len(runner.specs)} contract fields",
        )

    emitted = runner.execute(process)

    if recorder is not None:
        recorder.observation(
            "Run finished",
            f"status={emitted.get('status')} case={emitted.get('case_id')}",
        )
        trace_dir = os.path.join(bundle_root, "trace")
        os.makedirs(trace_dir, exist_ok=True)
        recorder.finalize(os.path.join(trace_dir, "trace.jsonl"))
        audit = recorder.audit()
        print("[trace] " + ", ".join(f"{k}={v}" for k, v in audit.items()))

    print(f"[done] {os.path.join(report_mod.resolve_output_root(out_root), 'result.json')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
