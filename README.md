# workbuddy — product-arena skills

Ten agent skills submitted to the Bohrium product-arena challenges. Each one lives
in its own directory under `submissions/`, and the platform submission for each
challenge points back here through that directory's `GITHUB_URL.txt`.

Ten agent skills built for the Bohrium product-arena challenges. Each directory is
one self-contained submission: a `SKILL.md` that tells an agent when and how to
call it, a runnable entrypoint, and the ARM bundle metadata the platform validates.

Every skill shares one runtime (`src/common/`) and differs only in `src/domain.py`,
which is where the challenge's actual method lives. That split is deliberate: the
contract, extraction, evidence and trace handling is identical across the series, so
fixing a defect in it fixes all ten at once.

## What each skill does

| Directory | Challenge | The problem it solves |
|---|---|---|
| `reading-01-document-parsing` | 阅读08 | Parse a PDF into sections, tables, formulas, figures and references without losing reading order |
| `reading-03-literature-translation` | 阅读01 | Translate a paper while proving numbers, citations, negation and hedges survived |
| `reading-10-structured-notes` | 阅读10 | Turn a paper into section-aligned notes, a comparable paper card and atomic knowledge points |
| `reading-14-nanopublication` | 阅读14 | Split claims into atomic assertions with typed evidence, exportable as JSON and N-Quads |
| `reading-15-knowledge-graph` | 阅读15 | Build an evidence-bound entity/relation graph that answers real queries |
| `writing-02-academic-polish` | 写作02 | Polish academic English without changing claim strength, with a semantic diff to prove it |
| `writing-04-citation-management` | 写作03 | Reconcile in-text citations with bibliography entries and convert between GB/T 7714 and APA |
| `writing-08-intro-related-work` | 写作04 | Audit an introduction: background chain, grouped related work, gaps, contribution support |
| `writing-09-methods-chapter` | 写作05 | Turn a methods section into executable steps and a parameter table, and audit reproducibility |
| `writing-13-latex-build` | 写作13 | Audit a LaTeX project and triage compile logs down to the first real cause |

## Design rules the whole series follows

1. **The contract decides the output shape.** A case ships an `output_contract` whose
   fields are not known in advance, so field names are routed to internal capabilities
   semantically and every declared field is emitted explicitly.
2. **Missing is not invented.** A field the text does not report becomes
   `not_reported` with a reason, or a `_placeholder` object naming the field. Nothing
   is filled in from convention.
3. **Every claim carries a location.** Page, block id and a verbatim quote travel with
   each assertion, so a reviewer can check it against the source.
4. **Degrade, do not crash.** Document backends are probed at runtime
   (PyMuPDF → pdfplumber → pypdf → `pdftotext`), and with none of them installed the
   pipeline still emits a partial result that says what is missing.

## Running a skill

```bash
cd reading-10-structured-notes
CASE_PATH=/path/to/case.json OUTPUT_DIR=/tmp/out python3 src/reproduce.py
```

The entrypoint reads `/input/case.json` and `task.md` by default, works under
`/app/work`, and writes `result.json`, `run.log` and `trace/trace.jsonl`.

Standard library only. Optional accelerators (`pymupdf`, `pdfplumber`, `pypdf`,
`python-docx`) are used when present.

## Verification

`results/result.json` and `trace/trace.jsonl` inside each directory come from a local
self-test on a synthetic fixture supplied with the repository. They are execution
evidence for the ARM bundle, not answers to any graded case, and every file says so
in its `self_test` block.
