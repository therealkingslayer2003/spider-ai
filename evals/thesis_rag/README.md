# Thesis RAG evaluation — stage 1

This package is invoked explicitly and imports production RAG services; production
code never imports from `evals/`. It does not ingest filings or modify the Thesis
graph. Stage 2 will add verified MA/NVDA/AMZN cases; stage 3 will implement metric
scoring and semantic judges.

`DatasetLoader` reads JSONL cases plus a `.manifest.json`, validates Pydantic
contracts, unique IDs, case count, source-document identity and temporal scope,
and the full SHA-256. The digest is SHA-256 of UTF-8 JSON with sorted keys and
compact separators over `schema_version`, source documents sorted by document ID
and content hash, and cases sorted by case ID. It excludes the manifest's hash and
version fields, run IDs, absolute paths, and run creation times. Publication and
`as_of` timestamps **are included** because they determine evidence eligibility.
The dataset version is `MA-NVDA-AMZN-10-Q-` plus the first 16 digest characters;
the manifest retains the full digest. Source anchors identify original SEC
documents, locators, and text; current vector chunk IDs are intentionally not
gold labels. Approved cases are selected by default. Pending cases require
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

Install and verify the stage-one dependency and CLI:

```sh
uv sync --group eval
.venv/bin/python -m evals.thesis_rag.run --help
.venv/bin/pytest -q tests/evals/test_thesis_rag_eval_skeleton.py
```

When a verified dataset and prepared, isolated SQL/Chroma corpus exist, validate
the dataset before any model or store is constructed:

```sh
.venv/bin/python -m evals.thesis_rag.run \
  --dataset evals/datasets/thesis_rag_gold.jsonl --validate-only
```

Execution additionally requires `--output`, `--db-path`,
`--chroma-path`, `--corpus-id`, and `--index-version`; repeat `--case` to select
IDs and choose a mode with `--mode` (default: `retrieval`). `--judge-model` and
`--judge-base-url` override the separate
`EVAL_JUDGE_MODEL` and `EVAL_JUDGE_BASE_URL` settings. Judge settings are recorded
but not called in stage 1. Use an output parent under `evals/reports/` (gitignored)
and prepared eval stores separate from application data. Stage 1 provides no
verified golden dataset or metric scores, so it cannot establish a quality
baseline yet.
