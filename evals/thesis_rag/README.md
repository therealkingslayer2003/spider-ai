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
An index-specific `RagEvalChunkMapping` keeps original-anchor locations and
question-specific relevant chunk IDs separate from the gold dataset. It validates
them against the dataset checksum and exact ready corpus/index version.
No mapping is published until an isolated eval corpus is indexed and its chunk
associations reviewed. Approved cases are selected by default. Pending cases require
`--include-pending`; rejected cases are never executed.

`EvalRunner` injects the existing `SecFilingRetrievalService`,
`SecFilingContextBuilder`, and `SecFilingAnalyticalGenerator`:

| Mode | Work performed |
| --- | --- |
| `retrieval` | Search the selected ready corpus; record candidate order and final excerpts. |
| `fixed_context` | Build and generate from source-verified gold passages; skip retrieval. |
| `end_to_end` | Retrieve, pack, and generate with the production components. |

Reference answers and required facts never enter the generation call.
`RunRecorder` writes a run manifest and complete per-case `artifacts.jsonl` with
requests, source excerpts, final retrieval, packed context, citation mapping,
generation result, timing, versions, and safe configuration. The retrieval
service exposes candidates from the same search call used for reranking. With
`THESIS_RAG_RETRIEVAL_HYBRID_ENABLED=false` these are the dense baseline; the
default `true` uses rank-fused dense and corpus-wide BM25 candidates. The
hybrid path reads canonical plaintext from SQL for the selected ready corpus,
combines independent candidate lists with reciprocal rank fusion, then applies
the existing final reranker. For numerical questions, that reranker adds the
configured small bonus to table-formatted chunks so repeated period words in
prose do not automatically outrank a relevant data table. The dense-only
baseline keeps this bonus at zero. Quarter shorthand such as `Q2` has reduced
lexical weight while its `three months ended` expansion remains, so table
periods can compete with prose that repeats the fiscal-quarter label. Chroma
distances are retained where available; lexical-only results have no vector
distance. The run manifest records the
candidate mode and tuning settings. When a question joins two topics with
“and”, the optional facet-diversity step places the best candidate for the
second topic early in the final list; the original ranked order otherwise
remains intact. Its setting and ranking version are recorded for comparisons.
For a compound category-and-contribution question, it also retains a matching
numeric category table from the first facet. When a fiscal-quarter question's
lead table uses calendar dates, it can place a same-document summary that
explicitly links that fiscal quarter to the table date beside the lead table.
For a direct "how much ... from A and B" question, the final ranker puts
tables with reported monetary amounts for both named components ahead of
percentage-change tables. It does not apply this rule to growth-driver
questions. A later generic facet promotion cannot displace the period bridge
or the second amount table.
Both selections use candidates already in the selected ready corpus.
This Python BM25 scan loads the selected
corpus into memory per query; a persistent lexical index is a later scaling step.
`DeterministicChecks` verifies schema, scope, stage versions, publication date,
token budget, citation IDs, and the case's expected answer status when the
relevant stage exists. This catches a prior-quarter value substituted for an
unreported future actual even if the answer is otherwise well formed. Direct
monetary fiscal-quarter answers also require an explicit period citation:
generation adds a same-document, same-date fiscal bridge already present in
the packed context or abstains when the period is unestablished. The bridge
check is a provenance guard; it does not prove that every number is assigned
to the correct table column.

`RagasEvaluator` isolates the pinned Ragas **0.4.3 collections API** behind one
adapter. It scores reference-based Context Precision, Context Recall,
Faithfulness, and Factual Correctness (`f1`). The metric set is recorded with each
run so reports from earlier sets are not used as directly comparable baselines.
Context Precision/Recall use final retrieved excerpts; the versioned Context
Precision projection uses the complete required-fact
reference, including metric and period, rather than a terse answer. Its
instruction counts a chunk as useful when it supports any one required part
of a multi-part answer and checks table row and column labels. The Ragas ranked
average-precision calculation remains unchanged.
Faithfulness uses only the excerpts packed for generation.
Context Recall compares those excerpts with the full `required_facts` list for
each case, so a hit on only one fact does not count as complete coverage.
The reference facts are also passed as the Ragas `user_input` for this metric:
the original question can ask for a fiscal label absent from a gold fact that
names only an explicit calendar date. Its versioned instruction checks the
reference statement's table cell and dated period directly; a table's calendar
date is not automatically the issuer's fiscal-year label.
Factual Correctness receives the question before both the generated narrative
and the short reference answer. This gives the claim-comparison judge the metric
and period omitted by terse reference fragments; the projection is versioned in
each run. A targeted live calibration scored the matching Mastercard net revenue
value 1.0 and a one-unit wrong value 0.0 with this projection. It is a control
pair, not proof of broader metric reliability.
Its versioned claim-decomposition instruction asks for concise JSON claims and
preserves reported metric names, units, and periods. This avoids the default
generic examples causing the local reasoning judge to spend its output budget
without returning a structured claim list. Ragas still performs its own NLI
comparisons and F1 calculation.
Faithfulness uses a concise, versioned statement-extraction
instruction for the same structured-output reliability reason; its Ragas
entailment and score calculations are unchanged. A small adapter aligns NLI
verdicts to the exact input statements before scoring. It ignores extra judge
statements only when every requested statement has one clear verdict; missing,
rewritten, or non-binary verdicts fail explicitly. The adapter version is
recorded with each run.
Plain Python scores Hit@k/MRR for the configured candidate mode and final results using
reviewed question-specific chunk labels. These ID scores are distinct from Ragas Context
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
Citation Support receives each claim and its own cited excerpts, without the
original question. This prevents the judge from adding a fiscal-year label to a
claim that only states a calendar table date. Facts vs Interpretations still
receives the question and full packed context. For direct monetary claims
labeled with a fiscal quarter, the semantic judges
first require that a cited excerpt explicitly names that fiscal quarter.
Calendar years printed above table columns are not treated as fiscal-year
labels. Other period, amount, and interpretation judgments remain with the
configured judge model. The labeled calibration set includes prior-period
substitution and missing fiscal-bridge controls.

Install and verify the evaluation dependency and CLI:

```sh
uv sync --group eval
.venv/bin/python -m evals.thesis_rag.run --help
.venv/bin/pytest -q tests/thesis/evals/test_thesis_rag_eval_skeleton.py tests/thesis/evals/test_thesis_rag_stage3.py
```

The current stage-two dataset has exactly 30 distinct questions: ten per issuer, 21
`answer`, three `asset_overview`, three `current_catalysts`, and three `risks`.
There are 27 answerable, two insufficient-evidence, and one partial-evidence
case, split into 21 development and nine holdout cases. All are `approved` at
the dataset owner's request; source HTML and passages were checked in code. See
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
.venv/bin/pytest -q tests/thesis/evals/test_thesis_rag_gold_dataset.py
# Rebuild only after changing the curated cases or source documents:
.venv/bin/python -m evals.thesis_rag.build_gold_dataset
```

Validate the dataset before any model or store is constructed:

```sh
.venv/bin/python -m evals.thesis_rag.run \
  --dataset evals/datasets/thesis_rag_gold.jsonl --validate-only
```

The low-level `run.py` command still accepts `--output`, `--db-path`,
`--chroma-path`, `--corpus-id`, and `--index-version` for debugging a specific
corpus. The normal command is `run_all.py`: it reads these defaults from the
generated `corpora.json` and selects a ticker with `--asset` or the whole catalog
with `--all`. `--judge-model` and `--judge-base-url` override the separate
`EVAL_THESIS_RAG_MODEL` and `EVAL_THESIS_RAG_BASE_URL` settings. The Thesis RAG
base URL defaults to `OLLAMA_BASE_URL` when its override is empty. Snapshot's
`EVAL_JUDGE_*` settings do not affect Thesis RAG. Keep holdout cases out of
tuning. Case approval establishes gold-label status; score coverage and judge
calibration remain separate baseline gates.
The NVIDIA export/commitment case is in the development split after its
question was clarified to request the H200 charge and the separate commitment
risk already present in its reviewed reference. It no longer counts as a
holdout check.
`EVAL_THESIS_RAG_NUM_CTX` sets the judge's Ollama context window (default
16,384 tokens) and is recorded in run and calibration output. It is separate
from the generation model's `OLLAMA_NUM_CTX` and
from the 2,048-token `EVAL_THESIS_RAG_NUM_PREDICT` output cap.
`EVAL_THESIS_RAG_REASONING=false` asks supported Ollama judge models to produce
the structured verdict without a reasoning trace. Both settings are recorded
in run and calibration output. A truncated structured answer remains an
explicit metric error rather than a score.
Context Precision makes a judge call for each retrieved chunk. Its total
timeout is the larger of `EVAL_RAG_TIMEOUT_SECONDS` and the chunk count times
`EVAL_RAG_CONTEXT_PRECISION_PER_CHUNK_TIMEOUT_SECONDS`; Faithfulness and
Context Recall use the base timeout. Factual Correctness uses
`EVAL_RAG_FACTUAL_TIMEOUT_SECONDS` because it decomposes and compares claims.
Per-metric latency and timeout errors are saved in artifacts
and aggregated in the Markdown report.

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

Review corpus-specific mappings before using Hit@k/MRR. The suggestion
command reports text-overlap candidates and locators; it does **not** certify
semantic equivalence. Inspect original HTML and indexed chunk text, then write
`evals/datasets/thesis_rag_chunk_maps/<asset>.json` using `RagEvalChunkMapping`.
The current AMZN, MA, and NVDA maps are pinned to the prepared dataset and
index versions; `corpora.json` points to them. If preparation changes the index
version, review and update the map before scoring. `anchor_chunk_ids` records
where each original passage landed; `case_relevant_chunk_ids` records
reviewed chunks that support a given question, including equivalent disclosures
outside the original anchor. This avoids sharing relevance labels between
different questions that cite the same large table. Every selected answerable
case needs relevant IDs and every selected anchor needs its source chunk IDs.
The run CLI validates the dataset hash, ready index, case/document identity,
parser/splitter versions, and indexed IDs against SQL. It records the mapping
checksum in the run manifest and rejects baseline comparisons across different
maps. Missing maps yield metric errors instead of fabricated scores. Hit@k and
MRR still find the first relevant chunk for a case: one hit does not prove that
every required fact or an adjacent unit label was retrieved. Use the
source-grounded and judge metrics to assess answer completeness separately.
The mapping review notes are next to the map files. Several indexed Amazon
table chunks omit a nearby unit label, which remains a separate ingestion
limitation even though the source anchor and table values are mapped.

```sh
.venv/bin/python -m evals.thesis_rag.suggest_mapping \
  --corpora-catalog evals/reports/thesis_rag_corpora/corpora.json \
  --output evals/reports/thesis_rag_mapping_suggestions.json
```

Choose one ticker, one question within that ticker, or all prepared tickers.
`retrieval` is the default mode; use `--mode end_to_end` for retrieval plus
generation. The current dataset is approved; `--include-pending` remains for
future provisional additions. `--all` requires a catalog covering every non-rejected dataset
scope, so a partial preparation cannot appear to be a complete evaluation.
Each invocation writes individual corpus reports and `consolidated.json` /
`consolidated.md` under one run directory. Aggregate means weight scored cases,
not corpus averages; unscored cases remain distinct. Missing reviewed chunk
maps leave the four ID metrics marked as errors. Set `EVAL_THESIS_RAG_MODEL` in
`.env`; set `EVAL_THESIS_RAG_BASE_URL` if the judge uses a different Ollama
endpoint, or pass the corresponding CLI overrides.

```sh
.venv/bin/python -m evals.thesis_rag.run_all --asset MA
.venv/bin/python -m evals.thesis_rag.run_all --asset MA \
  --case ma_q2_net_revenue
.venv/bin/python -m evals.thesis_rag.run_all --all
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
`--mode fixed_context`, and
`--noise-variants evals/datasets/thesis_rag_noise_variants.json` plus the usual
corpus/store arguments. The summary reports noisy-minus-clean deltas.

Rescore a saved run without retrieval, embeddings or generation:

```sh
.venv/bin/python -m evals.thesis_rag.rescore \
  --source-run evals/reports/thesis_rag_corpora/runs/GROUP_ID/RUN_ID \
  --dataset evals/datasets/thesis_rag_gold.jsonl \
  --output evals/reports/thesis_rag_rescored \
  --db-path evals/reports/thesis_rag_corpora/eval.sqlite \
  --chunk-mapping evals/datasets/thesis_rag_chunk_maps/ma.json
```

Twelve manually labelled calibration examples cover correct and wrong numbers,
periods, table columns, category breakdowns, and reported facts presented as
assumptions.
Run them against the configured judge and inspect disagreements before treating
judge scores as trusted:

The citation and fact judges first check direct monetary claims against cited
table cells when the period, year, and column are clear. Ambiguous tables and
derived calculations remain with the model judge. Calibration includes
counterexamples for wrong values and swapped periods; a passing calibration
set does not establish accuracy on every filing layout.

```sh
.venv/bin/python -m evals.thesis_rag.calibrate \
  --output evals/reports/thesis_rag_judge_calibration.json
```
