# Thesis RAG evaluation — stages 1–2

This package is invoked explicitly and imports production RAG services; production
code never imports from `evals/`. It does not ingest filings or modify the Thesis
graph. Stage 2 adds source-grounded MA/NVDA/AMZN cases; stage 3 will implement
metric scoring and semantic judges.

`DatasetLoader` reads JSONL cases plus a `.manifest.json`, validates Pydantic
contracts, unique IDs, case count, source-document identity and temporal scope,
and the full SHA-256. The digest is SHA-256 of UTF-8 JSON with sorted keys and
compact separators over `schema_version`, source documents sorted by document ID
and content hash, and cases sorted by case ID. It excludes the manifest's hash and
version fields, run IDs, absolute paths, and run creation times. Publication and
`as_of` timestamps **are included** because they determine evidence eligibility.
The dataset version is `THESIS-RAG-GOLD-` plus the first 16 digest characters;
the manifest retains the full digest. Source anchors identify original SEC
documents, locators, and text; current vector chunk IDs are intentionally not
gold labels. Unit context outside a table has its own original DOM locator.
Anchor IDs include the stable document ID, so the same anchor name can be reused
in a later filing without collision.
An index-specific `RagEvalChunkMapping` keeps anchor-to-chunk IDs separate and
validates them against the dataset checksum and exact ready corpus/index version.
No mapping is published until an isolated eval corpus is indexed and its chunk
associations reviewed. Approved cases are selected by default. Pending cases require
`--include-pending`; rejected cases are never executed.

`EvalRunner` injects the existing `SecFilingRetrievalService`,
`SecFilingContextBuilder`, and `SecFilingAnalyticalGenerator`:

| Mode | Work performed |
| --- | --- |
| `retrieval` | Search the selected ready corpus; record ranked final excerpts. |
| `fixed_context` | Build and generate from source-verified gold passages; skip retrieval. |
| `end_to_end` | Retrieve, pack, and generate with the production components. |

Reference answers and required facts never enter the generation call.
`RunRecorder` writes a run manifest and complete per-case `artifacts.jsonl` with
requests, source excerpts, final retrieval, packed context, citation mapping,
generation result, timing, versions, and safe configuration. The current
retrieval service does not expose the pre-rerank candidate list, so
`candidate_results` is `null`, not a fabricated copy of the final ranking.
`DeterministicChecks` verifies schema, scope, stage versions, publication date,
token budget, and citation IDs when the relevant stage exists.

`RagasEvaluator` isolates the pinned Ragas **0.4.3 collections API** behind one
adapter. The installed API provides `ContextPrecisionWithReference`,
`ContextRecall`, `Faithfulness`, `FactualCorrectness`, and `NoiseSensitivity`.
Inputs retain retrieved and packed contexts separately for later scoring.
`SemanticJudges` reserves only Citation Support and Facts vs Interpretations.
Both `evaluate()` methods raise `NotImplementedError` until stage 3. Reports
mark pending metrics and judges `unimplemented`, with no numeric score;
inapplicable metrics have a distinct status and reason. `ReportWriter` emits
`case_results.jsonl`, `summary.json`, and `summary.md`. It rejects baselines with
different dataset content, corpus, mode, case set, or final `top_k`; any scored
metric deltas remain empty in stage 1.

Install and verify the evaluation dependency and CLI:

```sh
uv sync --group eval
.venv/bin/python -m evals.thesis_rag.run --help
.venv/bin/pytest -q tests/evals/test_thesis_rag_eval_skeleton.py
```

The current stage-two dataset has exactly 30 distinct questions: ten per issuer, 21
`answer`, three `asset_overview`, three `current_catalysts`, and three `risks`.
There are 27 answerable, two insufficient-evidence, and one partial-evidence
case, split into 21 development and nine holdout cases. All are
`pending_manual_review`: source HTML and passages were checked in code, while
human approval of the answer rubrics remains open. See
[`thesis_rag_gold_review.md`](../datasets/thesis_rag_gold_review.md).
Each case lists required facts and, for analytical tasks, acceptable
interpretations. `metric_exclusions` gives a reason when a metric is
inapplicable; metrics absent from that map remain eligible for stage-three
scoring, subject to the mode and available response.

The three original HTML files under `data/sec-filings/` are ignored by Git and
needed for the source check. Each corresponding JSON file under
`evals/datasets/thesis_rag_sources/` contains filing metadata, original-DOM
anchors, and case annotations. The generic builder resolves those anchors
against the original HTML, checks its SHA-256, reads CIK/form/reporting period
from Inline XBRL, and derives document ID and SEC URL. It then fills evidence
text and source metadata. SEC index
pages establish acceptance/publication
times, distinct from reporting periods:
[MA](https://www.sec.gov/Archives/edgar/data/1141391/000114139126000083/0001141391-26-000083-index.htm),
[NVDA](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000075/0001045810-26-000075-index.htm),
[AMZN](https://www.sec.gov/Archives/edgar/data/1018724/000101872426000026/0001018724-26-000026-index.htm).
The builder pins decompressed HTML checksums and emits deterministic JSONL plus
a full-SHA-256 manifest, without local paths.

To add a filing, place its original HTML in `data/sec-filings/`, add one JSON
file in `evals/datasets/thesis_rag_sources/` using an existing file as a
schema example, and run the commands below. `source` needs only the SEC
accession, primary document filename, accepted timestamp and content hash.
`anchors` record original HTML locators and optional unit locators; `cases`
record questions, expected facts, review state and anchor names. No issuer
registry or question list in Python needs editing. The existing SEC inspection
runner can help locate candidate passages. A parser can propose sections and
locators, but a reviewer must still decide whether each question, answer and
evidence set is correct. New cases should start as `pending_manual_review`.

```sh
.venv/bin/python -m evals.thesis_rag.verify_gold_dataset
.venv/bin/pytest -q tests/evals/test_thesis_rag_gold_dataset.py
# Rebuild only after changing the curated cases or source documents:
.venv/bin/python -m evals.thesis_rag.build_gold_dataset
```

Validate the dataset before any model or store is constructed:

```sh
.venv/bin/python -m evals.thesis_rag.run \
  --dataset evals/datasets/thesis_rag_gold.jsonl --validate-only --include-pending
```

Execution additionally requires `--output`, `--db-path`,
`--chroma-path`, `--corpus-id`, and `--index-version`; repeat `--case` to select
IDs and choose a mode with `--mode` (default: `retrieval`). `--judge-model` and
`--judge-base-url` override the separate
`EVAL_JUDGE_MODEL` and `EVAL_JUDGE_BASE_URL` settings. Judge settings are recorded
but not called yet. Use an output parent under `evals/reports/` (gitignored)
and prepared eval stores separate from application data. Stage 2 provides no
metric scores or quality baseline. Stage 3 must prepare isolated eval corpora,
review corpus-specific chunk maps, implement scoring/judges, and keep holdout
cases out of tuning.
