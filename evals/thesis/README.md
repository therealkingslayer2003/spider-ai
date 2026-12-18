# Thesis v1 evals (E1 behaviour, E2 faithfulness)

These evals run the full production Thesis graph on a fixed set of companies,
with inputs frozen at one date, and score two things:

- **E1 behaviour**: does every run follow the rules? Code checks only, no model.
- **E2 faithfulness**: does each claim say what its own cited sources say? An
  LLM judge, calibrated against human labels before its scores are trusted.

Later phases add E3 (ablations and model ladder, reusing these runs), E4
(outcomes after the next earnings report) and E5 (chat).

## Dataset

[`../datasets/thesis_v1_companies.jsonl`](../datasets/thesis_v1_companies.jsonl)
lists 15 companies, each chosen to exercise a different path: heavy coverage,
wide analyst disagreement, cyclical results, a bank, a May fiscal year, high
short interest, a large acquisition, thin coverage (HLIT), no coverage (KOSS)
and a foreign filer expected to fail (TSM). `expect` records the intended
path, so expected failures are reported apart from real ones.

## Why inputs are frozen

Analyst estimates have no free history: a provider shows only today's numbers.
A run therefore cannot be repeated later unless its inputs are saved. The
production data tools already store every fetched record (`source_data_record`)
and reuse stored rows for a given `as_of`. Freezing means:

1. Pick an `as_of` after the close (16:30 ET, once the daily bar holds the
   close). After the close the price is the day's close, so it does not change
   between fetches.
2. Within the hour around it, run `freeze` (expectations snapshots count when
   observed within 60 minutes of `as_of`, either side). For each company it prepares the
   data twice at that `as_of`. The first pass fetches and stores; the second
   must reuse exactly the stored rows. Matching fingerprints (a hash of the
   prepared inputs) prove the inputs replay identically.
3. Every later run uses the same `as_of` and records its own fingerprint;
   E1's `inputs_frozen` check fails if the inputs drift.

Freeze during market hours only for smoke tests. An illiquid stock's intraday
quote can then change between the two passes.

## Flow

```bash
# 1. Freeze (writes evals/datasets/thesis_v1_freeze_<date>.json)
uv run python -m evals.thesis.freeze --as-of 2026-12-17T16:30:00-05:00

# 2. Run the graph on every case; resumable (saved cases are skipped)
uv run python -m evals.thesis.run \
  --freeze evals/datasets/thesis_v1_freeze_2026-12-17.json --run-id baseline

# 3. Judge every claim (EVAL_THESIS_JUDGE_MODEL); resumable
uv run python -m evals.thesis.judge --run evals/reports/thesis_v1/baseline

# 4. Calibrate the judge: sample ~50 claims, label them, then score agreement
uv run python -m evals.thesis.calibrate sample --run evals/reports/thesis_v1/baseline
#    ... fill in each `label:` in evals/datasets/thesis_v1_judge_calibration.md
uv run python -m evals.thesis.calibrate score
```

`run` builds the production graph from the composition root without the
persistence step, so eval runs never enter the app's saved research. It saves
one artifact per company (`runs/<TICKER>.json`) with the thesis, the dropped
claim notes, timings, model and prompt versions, the inputs fingerprint and the
full text of every cited filing chunk. The judge can then work offline.

## E1 behaviour (`behaviour.py`)

Invariants, which must hold in every completed run (a failure is a bug):

| Check | Rule |
| --- | --- |
| `contract_valid` | The saved thesis re-validates against `StockAssetThesis`. |
| `inputs_frozen` | The inputs fingerprint equals the frozen one. |
| `one_stance_per_figure` | One stance per consensus figure, in order. |
| `stances_sourced` | Every non-unclear stance has a computed signal on its side or cites a filing or Company Fact. |
| `no_valuation_words` | No "undervalued", "cheap", ... in any claim. |
| `no_analyst_reasons` | No claim about why analysts think something (we only have their numbers). |

Rates tracked over time: completion of the expected cases, stance outcomes and
the downgrade rate, risks that link every stance item (the lazy answer), 8-K
signals that name a real 8-K item, unlinked catalysts, guidance found, and
guard activity: dropped-claim notes grouped by the guard that produced them.

## E2 faithfulness (`claims.py`, `judge.py`)

`claims.py` turns a thesis into claims: every generated sentence or field and
the evidence it cites, marked `fact` (its sources must state it) or `inference`
(it must follow from them): catalyst and risk effects, stance reasoning and the
hypothesis are inferences. The judge does not use the mark yet. Text that code
wrote (fallback sentences, limitations, the scheduled earnings catalyst) is
skipped. Each claim is judged with only its own sources,
rendered as the generator saw them: the full filing chunk, the Company Facts
value with its period, or the code-computed figures that cite a market or
expectations record. Evidence that another claim cites cannot rescue it.

Verdicts: `supported`, `partially_supported` (the main point holds but a detail
such as a number or period does not), `unsupported`, and `not_checkable` (no
factual content). The headline is the supported rate among checkable claims,
broken down by section and company.

The judge (`EVAL_THESIS_JUDGE_MODEL`) must differ from the generator
(`OLLAMA_CHAT_MODEL`) and should fit in memory next to nothing else: on a 24 GiB
machine `gpt-oss:20b` (13 GB, another model family than the `qwen3:14b`
generator) works, at `EVAL_THESIS_JUDGE_REASONING=high`; a 35 GB model does
not load. Reports name the model and the effort, since both change verdicts. The rubric judges facts only:
clearly hedged inferences are judged by the facts they rest on, causes stated
as fact need support, and "not disclosed" statements are `not_checkable`. Its scores are indicative
until calibration reports its agreement with human labels: accuracy, Cohen's
kappa (agreement beyond chance), a confusion matrix, and precision and recall
for claims that are not fully supported. Calibration involves no extra model
work beyond the judge's own verdicts: `score` takes the verdicts the full run
already saved for the sampled claims (asking the judge only when none match
the current judge and rubric), sets them beside your labels one to one, and
computes every metric in code. The calibration sheet hides the
judge's verdicts, so labels stay blind. It samples only claims the model judges,
round-robin over the 7 sections and, within each, the least-sampled company, so
50 claims cover every section and company. To compare judges, score the same
labelled sheet with each (change `EVAL_THESIS_JUDGE_MODEL`, `--output`) and
keep the one with the higher kappa and problem recall.

## Outputs

`evals/reports/thesis_v1/<run-id>/` (gitignored):

- `run.json`: freeze file, `as_of`, model, prompt and method versions
- `runs/<TICKER>.json`: one artifact per company
- `traces/<TICKER>.txt`: every LLM call of that run in order, each with its
  stage, the model's reasoning, its output and the full prompt. Start here when
  a claim is wrong: find the stage that wrote it and read why.
- `behaviour.json`, `behaviour.md`: E1
- `judged.jsonl`, `faithfulness.json`, `faithfulness.md`: E2. Each judged
  claim keeps the judge's verdict, its one-line reason, and its full reasoning
  (`judge_reasoning`), plus which judge (model and effort) and rubric version
  gave it. A rerun reuses a saved verdict only for the same judge, rubric and
  claim text.
