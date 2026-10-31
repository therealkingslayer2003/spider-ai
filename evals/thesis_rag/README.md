# Thesis RAG evaluation — stages 1–3

This package is invoked explicitly and imports production RAG services; production
code never imports from `evals/`. It does not modify the Thesis graph. Stage 2
adds source-grounded MA/NVDA/AMZN cases; stage 3 adds opt-in scoring and a
separate corpus-preparation command.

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
| `retrieval` | Search the selected ready corpus; record dense candidates and final excerpts. |
| `fixed_context` | Build and generate from source-verified gold passages; skip retrieval. |
| `end_to_end` | Retrieve, pack, and generate with the production components. |

Reference answers and required facts never enter the generation call.
`RunRecorder` writes a run manifest and complete per-case `artifacts.jsonl` with
requests, source excerpts, final retrieval, packed context, citation mapping,
generation result, timing, versions, and safe configuration. The retrieval
service exposes dense candidates from the same search call used for reranking.
`DeterministicChecks` verifies schema, scope, stage versions, publication date,
token budget, and citation IDs when the relevant stage exists.

`RagasEvaluator` isolates the pinned Ragas **0.4.3 collections API** behind one
adapter. It scores reference-based Context Precision, Context Recall,
Faithfulness, Factual Correctness (`f1`), and Noise Sensitivity (`irrelevant`,
lower is better). Context Precision/Recall use final retrieved excerpts;
Faithfulness and Noise Sensitivity use only the excerpts packed for generation.
Plain Python scores Hit@k/MRR for dense candidates and final results using
reviewed anchor-to-chunk maps. These ID scores are distinct from Ragas Context
Precision and Context Recall. `SemanticJudges` runs only Citation Support and
Facts vs Interpretations. Citation Support sees each claim with its own cited
excerpts; the other judge sees every narrative field and the packed context.
Findings have field paths, verdicts, reasons and valid evidence IDs. Missing
maps, judge failures, and genuinely inapplicable metrics retain distinct
statuses and reasons; no undefined result is converted to zero. `ReportWriter` emits
`case_results.jsonl`, `summary.json`, and a human-readable `summary.md` with run
metadata, aggregate scores, per-case retrieval ranks, output, cited evidence
previews, checks, metric statuses, and claim-level judge findings. The CLI prints
the Markdown path.
It rejects baselines with
different dataset content, corpus, mode, case set, final `top_k`, judge model,
Ragas version or rubric. The config records metric modes and judge rubric version.

Install and verify the evaluation dependency and CLI:

```sh
uv sync --group eval
.venv/bin/python -m evals.thesis_rag.run --help
.venv/bin/pytest -q tests/evals/test_thesis_rag_eval_skeleton.py tests/evals/test_thesis_rag_stage3.py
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

The low-level `run.py` command still accepts `--output`, `--db-path`,
`--chroma-path`, `--corpus-id`, and `--index-version` for debugging a specific
corpus. The normal command is `run_all.py`: it reads these defaults from the
generated `corpora.json` and selects a ticker with `--asset` or the whole catalog
with `--all`. `--judge-model` and `--judge-base-url` override the separate
`EVAL_THESIS_RAG_MODEL` and `EVAL_THESIS_RAG_BASE_URL` settings. The Thesis RAG
base URL defaults to `OLLAMA_BASE_URL` when its override is empty. Snapshot's
`EVAL_JUDGE_*` settings do not affect Thesis RAG. Pending cases remain
provisional and must not be treated as a trusted baseline; keep holdout cases
out of tuning.

## Stage 3 operations

Prepare reusable, versioned corpora once from the checksum-pinned local SEC HTML.
This writes separate SQL, Chroma and raw-file stores under
`EVAL_RAG_CORPORA_ROOT` (default: `evals/reports/thesis_rag_corpora`). The
generated `corpora.json` contains the dataset path, shared SQL/Chroma paths,
default run output, and each ticker's issuer, `as_of`, corpus ID and index
version. A later filing gets another scope entry; no Python issuer list needs
editing. You may add a reviewed `chunk_mapping` path to an entry. Paths written
by preparation are absolute; relative paths edited into the catalog resolve
from the catalog's directory. Subsequent runs do not redownload or re-embed.
Preparation reuses a ready corpus when processing versions match.

```sh
.venv/bin/python -m evals.thesis_rag.prepare
```

Review corpus-specific anchor mappings before using Hit@k/MRR. The suggestion
command reports text-overlap candidates and locators; it does **not** certify
semantic equivalence. Inspect original HTML and indexed chunk text, then write
`evals/reports/maps/<asset>.json` using `RagEvalChunkMapping`. Include reviewed
equivalent chunks elsewhere in the same filing when they independently support
the same metric, period and units. Every anchor selected for a run needs at
least one actual chunk ID. The run CLI validates the
dataset hash, ready index, document identity, and parser/splitter versions
against SQL. Missing maps yield metric errors instead of fabricated scores.

```sh
.venv/bin/python -m evals.thesis_rag.suggest_mapping \
  --corpora-catalog evals/reports/thesis_rag_corpora/corpora.json \
  --output evals/reports/thesis_rag_mapping_suggestions.json
```

Choose one ticker, one question within that ticker, or all prepared tickers.
`retrieval` is the default mode; use `--mode end_to_end` for retrieval plus
generation. The current dataset needs `--include-pending`; remove it after
human approval. `--all` requires a catalog covering every non-rejected dataset
scope, so a partial preparation cannot appear to be a complete evaluation.
Each invocation writes individual corpus reports and `consolidated.json` /
`consolidated.md` under one run directory. Aggregate means weight scored cases,
not corpus averages; unscored cases remain distinct. Missing reviewed chunk
maps leave the four ID metrics marked as errors. Set `EVAL_THESIS_RAG_MODEL` in
`.env`; set `EVAL_THESIS_RAG_BASE_URL` if the judge uses a different Ollama
endpoint, or pass the corresponding CLI overrides.

```sh
.venv/bin/python -m evals.thesis_rag.run_all --asset MA --include-pending
.venv/bin/python -m evals.thesis_rag.run_all --asset MA \
  --case ma_q2_net_revenue --include-pending
.venv/bin/python -m evals.thesis_rag.run_all --all --include-pending
```

Use `--corpora-catalog` to select another prepared catalog, `--output` to
override its run directory, or `--chunk-mapping-root` for existing per-ticker
mapping files. A catalog entry's `chunk_mapping` supports distinct mappings
for multiple filings of the same ticker.

Use `--mode retrieval` for ranking only, or `--mode fixed_context` to isolate
generation with original-source passages. `run.py` runs selected cases against
one corpus and accepts repeatable `--case` arguments. Runs write manifests,
lossless artifacts, per-case JSONL, and JSON/Markdown summaries with metric
status, issuer/task means, timing, estimated tokens, and compatible baseline
deltas. The manifest records dataset/corpus/index identity, Git revision,
model/Ragas versions, rubric and metric modes; artifacts preserve prompt
versions and packed evidence. In-memory scoring cache keys exact inputs and
versions. `EVAL_RAG_TIMEOUT_SECONDS`, `EVAL_RAG_RETRIES`, and
`EVAL_RAG_CONCURRENCY` bound judge work.

Three curated answerable cases have clean/noisy variants. Each noisy context
adds a real same-filing distracting passage, retains the required gold
passages, and must fit the generation budget. Run the pairs with `run.py`,
`--mode fixed_context`, `--include-pending`, and
`--noise-variants evals/datasets/thesis_rag_noise_variants.json` plus the usual
corpus/store arguments. The summary's noisy-minus-clean deltas are separate
from Ragas Noise Sensitivity.

Rescore a saved run without retrieval, embeddings or generation:

```sh
.venv/bin/python -m evals.thesis_rag.rescore \
  --source-run evals/reports/thesis_rag_runs/RUN_ID \
  --dataset evals/datasets/thesis_rag_gold.jsonl \
  --output evals/reports/thesis_rag_rescored \
  --db-path evals/reports/thesis_rag_corpora/eval.sqlite \
  --chunk-mapping evals/reports/maps/ma.json
```

Three manually labelled calibration examples cover a correct reported number,
a wrong cited number, and a reported period wrongly called an assumption.
Run them against the configured judge and inspect disagreements before treating
judge scores as trusted:

```sh
.venv/bin/python -m evals.thesis_rag.calibrate \
  --output evals/reports/thesis_rag_judge_calibration.json
```
