# Thesis Mode v1 LangGraph workflow

This is the execution design behind
[`AssetThesisService`](../app/workflows/asset_thesis/service.py) and the
[`StockAssetThesis`](../app/domain/schemas/asset_thesis.py) contract.
[`app/workflows/asset_thesis/graph.py`](../app/workflows/asset_thesis/graph.py) runs
the topology below end to end, and the endpoint returns the validated thesis.
Its final node persists it. Checkpointing is not implemented yet;
see [Implementation gaps](#implementation-gaps).

The audience is retail investors who want to understand what they are investing
in and where the stock currently stands. The workflow turns a small local model
into a disciplined analyst through staged, evidence-bound tasks. Python owns
every calculation and every check; the LLM judges filing evidence against the
analyst consensus and explains mechanisms, alternative explanations, and what
would change its view.

The headline is a set of **stances against consensus**: for revenue and EPS in
the current and next fiscal year, does the filing evidence point above, in line
with, or below what analysts expect? A stock's price already reflects that
consensus, so a sourced disagreement with it is the useful part of a thesis.
The custom DCF is parked for v2 (branch `feature/v2-valuation`).

## Scope and state

V1 targets US companies reporting under US GAAP in USD. A company without an
analyst consensus on a reported fiscal year (no coverage, or no 10-K yet)
**degrades gracefully**: the workflow still produces the overview, catalysts,
risks, and position, takes no stance, and says why. It does not fail the whole
thesis.

The fixed research boundary is:
- the latest SEC 10-K,
- the latest 10-Q filed after it,
- relevant 8-K filings and HTML exhibits from the preceding 90 days,
- SEC Company Facts for three complete financial years plus required balance-sheet inputs,
- one price source, which also supplies price context, the next scheduled earnings date, and a market benchmark (`THESIS_MARKET_BENCHMARK`, SPY by default),
- one market-expectations snapshot: analyst targets and estimates, ratings, options, and short interest.

SEC filings are the source of truth for catalysts, risks, and guidance; the
expectations snapshot is the source of truth for what the market expects. There
is no news, peer, macro, or general IR/PDF feed. The workflow never predicts a
price or a price reaction.

The parent graph owns one `ThesisState` per research execution: asset identity,
`research_id`, a fixed `as_of`, prepared-data references and versions, bounded
analytical results, and the assembled final response. Large filing text and
embeddings stay in document and index storage. `ThesisState` is distinct from
the public `StockAssetThesis` response and from business persistence records.

| Step / state owner | Explicit input | Output or parent-state update |
| --- | --- | --- |
| `initialize_research` / parent | `AssetThesisRequest` | Asset identity, `research_id`, fixed `as_of`, optional Snapshot context |
| `prepare_data` / `ThesisDataPreparation` | Identity, `as_of`, known artifact versions | Prepared-data references, coverage, data gaps, eligibility |
| `asset_overview` (T1) / subgraph | Prepared data; optional Snapshot context | Asset Overview, exposure map, working hypothesis |
| `market_expectations` (T2) / parent | Prepared expectations, filing corpus | Consensus figures (code) and management guidance (one LLM call) |
| `current_catalysts` (T3) ∥ `thesis_risks_and_invalidation` (T4) | Same baseline, consensus and guidance | Separate catalyst and risk fields |
| `consistency_check` / parent (code only) | T3 and T4 results, evidence registry | Merged duplicates, validated citations, dropped-claim log |
| `current_position` / parent (code only) | Prepared data, consensus, guidance, checked catalysts | Consensus freshness, the `market_expectations` section, position metrics for four readings |
| `short_thesis_overview` (T5) | Checked findings, consensus, computed signals, position metrics | Stances (one call each, checked in code), thesis overview, four reading summaries |
| `assemble_and_validate` (T6) | All results and evidence IDs | Validated `StockAssetThesis` |
| `persist_thesis` / parent (code only) | Validated thesis and run metadata | Saved `thesis_research_artifact` row and its ID |

Complex subgraphs own internal state. They receive explicit parent inputs and
return selected updates through wrapper nodes. Simple nodes read and update
`ThesisState` directly.

## Main graph

```mermaid
flowchart LR
    START --> initialize_research --> prepare_data
    prepare_data --> asset_overview --> market_expectations
    market_expectations --> current_catalysts
    market_expectations --> thesis_risks_and_invalidation
    current_catalysts --> consistency_check
    thesis_risks_and_invalidation --> consistency_check
    consistency_check --> current_position --> short_thesis_overview --> assemble_and_validate --> persist_thesis --> END
```

The order follows the reasoning chain: observation → economic mechanism → scale
and horizon → affected consensus item → signal that would show it happening.
Each stage needs the previous stage's output.

- **`asset_overview` (T1)** builds the shared baseline. Implemented in `app/workflows/asset_thesis/overview/` as `retrieve_baseline` → `generate_overview` → `finalize_overview`.
  - Retrieval (`SectionRetriever`, shared with T3 and T4) runs a fixed, versioned set of questions (segments, the revenue disaggregation note, business description, MD&A drivers, latest-quarter change), interleaves their results by rank, adds the chunk that follows any short lead-in ending with a colon (the table it introduces), and packs everything against the complete T1 prompt.
  - The prompt also carries a Company Facts block with `F` labels and code-computed growth and margins for every period, named by fiscal year (FY2025 vs FY2024), so the model cites figures without doing arithmetic. A request's `snapshot_context` is background only and never cited.
  - One schema-enforced call writes a draft: the business description, drivers, historical context, business lines as printed (amount, scale, period), and one **working hypothesis**: the one material change most likely to make results differ from the consensus, with the sourced facts it rests on, the consensus item IDs it affects and its strongest alternative explanation. The statement and the alternative are marked as inference; without a sourced fact the hypothesis is `untested`.
  - Code finalizes: labels become stable evidence IDs, and each business line's **revenue share** is its scaled amount divided by the Company Facts total revenue for the same 12- or 3-month period. Without a matching total, or when the shares of one breakdown (category, region) and period sum past 100%, the shares are null with a reason.
  - A numeric guard (`numeric_check.py`) requires every percentage in a claim to match a code-computed figure or one printed in a supplied excerpt. Driver and history claims that fail are dropped and recorded in `dropped_claims`; the guard cannot catch a correct number attached to the wrong period.
  - Deferred: reusing a stored SQL Snapshot, and candidate catalysts (T3 owns catalysts in v1).
- **`market_expectations` (T2)** (`app/workflows/asset_thesis/consensus/`), called by the parent node of that name:
  - **Consensus figures (code, `figures.py`):** up to four `ConsensusFigure` items, the **stance items** `revenue_current_year`, `revenue_next_year`, `eps_current_year`, `eps_next_year`. Fiscal years come from the revenue path, which puts analysts' "current year" on the issuer's SEC fiscal calendar; without a reported year there is no calendar and no item. Revenue growth comes from the path; EPS growth uses one source only (the provider's own year-ago EPS, or this year's consensus for next year).
  - **Guidance (one LLM call, `guidance.py`):** three fixed questions retrieve outlook passages; the model copies management's outlook as printed (metric, period, low/high, scale, unit, cited excerpt). Code drops an item without a cited excerpt, drops a result of a period already reported (guidance looks forward), clears low/high when the number is not printed in the cited excerpts, scales amounts, and turns percentages into decimals. For a fiscal-year revenue or EPS outlook it computes `vs_consensus` (EPS only on the basis analysts forecast, GAAP or adjusted, which code finds by comparing their prior-year EPS with the reported one): the midpoint against the consensus average, or for a growth outlook (1 + guided growth) / (1 + consensus growth) − 1. Guidance is evidence for the stances, never a stance of its own; company-specific KPIs belong to Snapshot.
- **`current_catalysts` (T3) and `thesis_risks_and_invalidation` (T4)** run as an all-branch fan-out from `market_expectations`. Both read the same SEC corpus and the same baseline, and neither needs the other's output. Their retrieval focus differs:
  - T3: recent 8-Ks and exhibits, the latest 10-Q MD&A, guidance, and the scheduled earnings date.
  - T4: current Risk Factors, MD&A headwinds, customer concentration, and segment weakness.

  Fan-out is logical; start with inference concurrency limited to one.

  Both are implemented (`app/workflows/asset_thesis/catalysts/`, `risks/`) and follow the T1 pattern: fixed versioned questions through `SectionRetriever`, one schema-enforced draft, then code checks. Shared pieces live in `analysis.py` and `baseline.py`:
  - **Baseline block (background, never cited):** the exposure map with shares and periods, the working hypothesis and its alternative, "what the price reflects" (each consensus figure by item ID with growth, analyst count and range), management guidance with its midpoint against consensus, and the analyst price targets. Its percentages are code-computed, so the numeric guard allows them. The Company Facts block (F labels) gives the denominators for materiality. The prompt explains which events move which item: revenue items by demand, pricing, products, customers, markets, deals and rules; EPS items by those plus costs, margins, legal costs, tax, interest and share count; effects after next fiscal year link no item.
  - **Exposure check (code):** `affected_business_line` must match an exposure-map line (case-insensitive) or becomes null with a note; a match adds the line's evidence. A `material` or `immaterial` judgment needs evidence the model cited in the exposure itself, otherwise it becomes `undetermined`.
  - **T3 checks:** a catalyst without supplied evidence is dropped; `disclosed_on` is the latest filing date among the cited sources (the model does not write it); duplicate item links are removed. Items whose text states an unsupported percentage are dropped.
  - **Earnings-date catalyst (code):** built from the provider's calendar (`MarketCalendarEvidence`, kind `market_calendar`), status `guided`, direction `unclear`, materiality `undetermined`, linked to every consensus item that exists (a results report updates this year's figures and usually the outlook). Calendar evidence is valid only on the `as_of` Eastern day, because calendars have no history.
  - **T4 checks:** a risk without supplied evidence, affected items, or invalidation signals is dropped; thesis gaps may be uncited. Each **invalidation signal** says which way the items would move if seen and where it would first show up (`WatchLocation`: 8-K with its item number, 10-Q, or 10-K). Code clears an item number on a 10-Q or 10-K signal and sets `expected_by` to the next earnings date for an 8-K Item 2.02 signal. The later Thesis watch polls these locations.
  - **T4 evidence request:** the first draft may ask one search question. The answer is retrieved, interleaved by rank with the original excerpts (so it competes for the budget instead of filling what is left), and repacked; the model answers once more with a schema that has no request field. If the search adds no new excerpt to the prompt, the first answer stands. Both outcomes are logged in `dropped_claims`.
- **`consistency_check`** is deterministic code and makes no LLM call. It merges events that both branches cite (same evidence ID or event key) and validates citations as described below.
- **`current_position`** (code only) runs after the consistency check, because it needs the checked catalysts:
  - **Consensus freshness (`freshness.py`):** has the price, and the consensus, caught up with recent events? Material events are the checked catalysts disclosed in the last `THESIS_FRESHNESS_LOOKBACK_DAYS` (not the scheduled earnings date, not `immaterial` ones) plus the latest earnings release. They form one window starting at the earliest event. `reaction` = (stock return − benchmark return since the close before the window) ÷ (the typical daily market-adjusted move over `THESIS_FRESHNESS_VOLATILITY_DAYS` × √trading days). `firms_updated_share` is the share of covering firms whose latest target is dated inside the window. Labels: `priced_in` (|reaction| ≥ `THESIS_FRESHNESS_MIN_REACTION` and at least `THESIS_FRESHNESS_CAUGHT_UP_SHARE` of firms updated), `catching_up` (reacted, consensus not updated), `mixed` (small net move, events in both directions), `no_reaction`, `no_recent_events`, `unknown` (not enough price history). Thresholds are starting values for the evals to tune. A per-stance staleness check needs saved snapshot history and waits for the daily snapshot job.
  - **`market_expectations` section:** reference price, target summary, revenue path, consensus figures, the code readings, guidance, freshness, and gaps.
  - **Metrics (`position.py`)** for the four readings: business health (latest fiscal year growth, operating and free-cash-flow margins, net debt and net debt ÷ operating income; dilution is reported as unavailable), expectations (price, median target, and each expectations reading with the fiscal years it compares), recent changes (latest quarter vs the same quarter a year earlier), and price context (52-week closing range, drawdown, trailing dividends and yield).
- **`short_thesis_overview` (T5)** (`synthesis/`) takes one **stance** per consensus item, then writes the investment thesis as four sourced sentences and one summary per reading. **Code computes the evidence and caps the confidence; the model argues both sides, weighs them, and commits.**
  - **One call per figure:** revenue first, then EPS with our view on revenue for the same year in its inputs. Each prompt holds only that figure's computed signals, the business figures, and the catalysts and risks linked to it. With all four figures in one prompt, the 14B model reused one point everywhere and waved away evidence against its view. A last call explains the stances already taken.
  - **Computed signals (`consensus/signals.py`):** `results_so_far` (the comparison below), `last_quarter_needed` (EPS amounts, context only), `company_guidance`, `growth_trend` (the revenue growth a forecast assumes against growth so far and in the latest quarter), `margin_support` (whether the operating margin trend fits EPS growing faster or slower than sales), and `estimate_revisions` (analysts raising or cutting this EPS in 30 days). Each has a `reading` (`above`, `in_line`, `below`, or none) for itself alone. Code puts them on their side, so the model cannot file one under the wrong side. Thresholds are the `THESIS_SIGNAL_*` settings.
  - **What the model writes:** `case_above` and `case_below` (one or two business points each: a fact with its sources, its effect, and a `light` or `heavy` weight), the weighing, the stance, its confidence, and what would prove it wrong. It cannot answer `unclear`: a close call is a stance with low confidence, which the outcome eval can still grade.
  - **Confidence:** the model's level is capped by the signals: `high` needs two that agree and none against, `medium` more for than against, otherwise `low`.
  - **Like-for-like comparison (`consensus/comparison.py`):** a quarter says nothing by itself about a full-year consensus, so code computes the growth the remaining months need: (consensus − reported so far) ÷ (last year − the same months of last year) − 1, for the average and the analysts' range, and reads the growth so far as `ahead`, `on_pace` or `behind`. It gives a reason instead of a verdict when no quarter of the year is reported, the EPS bases differ, last year's months were restated (a business was sold), the base is too small, or the two rates are too far apart to measure the same thing.
  - **Plain wording and limitations in code:** `metric_text.py` words every figure with its period, `claim_text.py` removes evidence labels and internal names from prose (a label found only in the text still counts as a citation), and `limitations.py` writes what is missing from the known data gaps.
  - **Announcement dates and costs:** a catalyst that "will" happen on a date no later than the filing that announces it loses that date (`catalysts/graph.py`); charges, fines and accruals are not offered as revenue arguments (`synthesis/inputs.py`); net income growth driven by items outside operations gets no growth rate (`overview/facts.py`).
  - **Adjusted EPS (`comparison.py`):** an EPS consensus whose highest estimate is already passed by the reported months is treated as adjusted: analysts left a one-off gain out. SEC figures are GAAP, so they cannot be compared with an adjusted EPS consensus. When nine months are reported and no figure was restated, code derives the months so far on the analysts' own basis (their full year minus their last quarter, this year and last), marks the comparison `implied_by_estimates`, and shows GAAP EPS growth next to it. "Ahead" means the result comes in above unless growth slows; the model judges whether a slowdown is likely.
  - **Points:** a claim about what could happen is allowed, labelled `inference`, and always `light`. Code drops a point that repeats a computed signal, cites no source, uses a one-off item against adjusted EPS, states a move the wrong way round, or has a percentage or dollar figure the inputs do not print.
  - **Stance checks:** Code then checks every stance (`stances.py`) and makes it `unclear` only when fewer than `THESIS_STANCE_MIN_ANALYSTS` cover the figure (the model is not asked), when neither a computed signal nor a sourced fact is on its side, when its reasoning fails the numeric check, or when the company's own guidance points the other way by more than `THESIS_STANCE_GUIDANCE_TOLERANCE`. The prompts carry no example: in a live run the model copied the example as a fact about the company. A `catching_up` freshness adds a note, not a change. Each stance names the report that will grade it (`resolves_on`, the fiscal year's 10-K) for the outcome eval. A claim with an unsupported percentage or a valuation word (undervalued, overvalued, fairly valued) is replaced by a code-written sentence, or dropped if optional; every replacement and downgrade is logged in `dropped_claims`.
- **`assemble_and_validate` (T6)** builds Sources / Evidence deterministically from the cited IDs and validates the full response; a failure is a pipeline bug (`ServiceError`, no retry).
- **`persist_thesis`** saves one `thesis_research_artifact` row (the response, `research_id`, `corpus_id`, the method version (stored in the legacy `valuation_policy_version` column), the stage prompt versions, and the dropped-claim log) through an injected `ThesisArtifactWriter`. A save failure is a `ServiceError`. `AssetThesisService` returns the thesis only when the run result carries the saved artifact ID.

There is no LLM reconciliation stage that re-evaluates claims, and no separate
Risk Discovery stage.

### Catalysts and risks: materiality against the baseline

A **catalyst** is a dated event, positive or negative, that could push results
above or below the consensus. A **thesis risk** is a condition that could push
them below it or prove the working hypothesis wrong. Both are matched against
the baseline with the same fields:

| Field | Meaning |
| --- | --- |
| Event or condition | What the filing discloses, with dates and evidence IDs |
| Affected line | The business line from the exposure map |
| Exposure | Numerator and comparable denominator, plus charges, impairments, and purchase or other commitments |
| Linked items | The consensus items (revenue/EPS, this or next fiscal year) it could move |
| Horizon | Realized, guided, or conditional, and for how long |
| Gaps | Undisclosed amounts or unresolved mappings |

Rules for judging an event:

- **Judge materiality against the consensus figures, not only current revenue.** A product with no revenue today still matters if expected growth depends on it or if it caused charges.
- **Missing disclosure is not zero exposure.**
- **Conclusions describe the economics only.** Example: a failed launch in a new market, with no reported charge and revenue concentrated in the core network, "doesn't move this or next year's consensus figures". Short-term price reactions are not predicted; consensus freshness only measures whether one already happened.

### Current position and wording

The "current position" is a set of separate readings, mostly computed in code.
It is never a single buy/sell-like verdict:

| Reading | Basis |
| --- | --- |
| Business health | Growth, margins, FCF, leverage, dilution |
| Expectations | Price vs analyst targets; consensus growth vs reported growth; revisions; short interest |
| What changed recently | Latest comparable quarter vs prior-year quarter |
| Price context | 52-week range, drawdown, dividend |

The thesis never calls the stock cheap or expensive and never sets a price
target. A stance says only whether filing evidence points to results above,
in line with, or below the consensus, with a not-financial-advice notice.
Uncertainty shows as low confidence. `unclear` is written only by code, when a
check rejects the stance, with the reason.

User-facing claims use three types: reported fact, management view or guidance,
and our analysis. Calculations stay internal with their inputs and definitions.

### Validation and retries

Retries are bounded, and each retry must add a diagnostic or new evidence.
Re-asking the same question does not fix a small model's mistake.

| Failure | Handling |
| --- | --- |
| Ollama timeout or connection error | 1–2 retries with backoff, then a technical error |
| Schema or validation failure | One retry with the validation error, then a controlled error |
| Cited ID does not exist | Drop the claim or mark it unsupported; optionally one retry listing the valid IDs |
| ID with the wrong issuer or period, or published after `as_of` | Pipeline bug: log it, drop the claim, fix the code |
| Claim the cited evidence does not support | Caught by evals, not at runtime |
| T4 evidence request | One extra retrieval round; the only analytical loop in v1 |
| Stance fails a code check | Downgraded to `unclear` with the reason; no retry |

Every retry and dropped claim is recorded in run metadata. V1 is a fixed graph
with no autonomous agent loops. Add one only when evals show a specific failure
that the loop fixes. Likewise, merge stages (for example T3 and T4 in one call)
until evals show that splitting helps.

## Data preparation subgraph

Implemented in `app/workflows/asset_thesis/data_preparation/`.

```mermaid
flowchart LR
    START --> resolve_issuer
    resolve_issuer --> prepare_filings --> prepare_expectations
    resolve_issuer --> prepare_financials --> prepare_expectations
    resolve_issuer --> prepare_market_data --> prepare_expectations
    prepare_expectations --> validate_data_readiness --> END
```

- **`resolve_issuer`** resolves the CIK and reads the SEC submissions feed once: issuer identity (name, SIC, fiscal year end) and the filings accepted by `as_of`. Both the filings and financials branches need that list.
- **Filings**: `SecFilingCorpusSelector` selects the latest 10-K, the latest later 10-Q, and 8-Ks with HTML exhibits from the 90 days before `as_of`, fetches them, and indexes them through `ingest_documents`. The corpus ID is idempotent, so a repeated selection reuses the ready corpus.
- **Financials**: `CompanyFactsTool` normalizes SEC Company Facts (`app/market_data/sec_company_facts.py`): ordered concept fallbacks, latest-filed values for restated periods, only facts from filings available by `as_of`, missing values as null with a reason.
- **Market data**: `MarketDataTool` prepares the yfinance daily history (closes and dividends), a quote, the next earnings date, and the benchmark's daily history for market-adjusted moves. The quote is the close of the last finished one-minute bar at or before `as_of` while the market is open, or the last session close when it is closed, so the price is never newer than `as_of`.
- **Expectations** (`prepare_expectations`, after the three branches): `ExpectationsTool` stores one yfinance snapshot of what other market participants expect (`app/market_data/yfinance_expectations.py`). It covers analyst target changes, estimates and their revisions, rating counts, at-the-money straddles bracketing the next earnings date, short interest, and the dated split history. `app/workflows/asset_thesis/data_preparation/expectations.py` turns the snapshot into `PreparedExpectations` in code:
  - each firm's latest target from the last 365 days, with bear/median/bull quartiles only from 8 firms. Targets announced before a split are divided by its ratio, so they are in the same share units as the split-adjusted price feed;
  - a **revenue path** on the issuer's SEC fiscal calendar: the last three reported years, then the consensus current and next year. Analysts' prior-year revenue must match a reported year within `THESIS_EXPECTATIONS_REVENUE_BASE_TOLERANCE`. Otherwise the path is marked `mismatch` (for example after a divestiture or restatement, or with a year not yet filed), and no growth is computed across the two sources;
  - the options-implied earnings move, with ordinary volatility removed using the expiry before earnings;
  - the mean absolute move after past 8-K Item 2.02 releases;
  - the `readings` the Thesis is framed against: median upside, bull–bear spread, consensus vs reported revenue growth, two-year average revenue growth, growth acceleration (each with the fiscal years it compares), EPS revision balance, implied vs typical move, and short share of float.

  Each reading has evidence IDs (prefix `X` for `market_expectations` records), or a reason when it is unavailable. Target changes and past moves work for any `as_of`. Estimates, ratings, options and short interest have no history, so they apply only on the snapshot's day. Options are a supporting view: claims that the Thesis can be checked on for past dates rely on the views with history.

`validate_data_readiness` builds `PreparedThesisData`: issuer identity, the corpus reference, normalized financials, market data, coverage, explicit gaps, and **eligibility** (code rules: SIC 6000–6799 excluded, US-GAAP USD facts, three fiscal years, positive operating income and free cash flow). Eligibility is recorded for the parked v2 valuation; the v1 stages do not depend on it. The subgraph also returns the Company Facts and price evidence records.

**Reuse.** Market data, expectation snapshots and normalized Company Facts are stored as immutable rows in `source_data_record` (migrations `004`, `006`). A run reuses the newest row observed at or before its `as_of` that passes that kind's rule for that `as_of` (`freshness.py`):

| Kind | Fresh when |
| --- | --- |
| Quote | Market open: at most `THESIS_MARKET_QUOTE_MAX_AGE_MINUTES` old. Closed: from the last close |
| Daily history | Includes the last completed session |
| Earnings date | Retrieved the same ET day as `as_of`, by `as_of`, and not yet past (no historical view) |
| Company Facts | No newer 10-K/10-Q or amendment is available by `as_of` |
| Expectations | Observed within `THESIS_EXPECTATIONS_MAX_AGE_MINUTES` of `as_of`, found even behind later snapshots; otherwise a past `as_of` reuses the newest snapshot for its target history only |

NYSE hours are approximated as weekdays 09:30–16:00 ET; a holiday costs one extra fetch, and an early-close day's close is labeled 16:00. Filing corpora are reused across runs whenever the selected document versions are unchanged: the corpus ID excludes the research `as_of`, and retrieval checks that the corpus and each document were published by the run's `as_of`. Because a replay of the same `as_of` reuses exactly these rows, the Thesis v1 evals freeze their inputs this way (`evals/thesis/README.md`). Run `uv run python -m tests.thesis.rag.thesis_prepare_cli --asset MA` to prepare an issuer live, or `uv run python -m tests.thesis.rag.thesis_expectations_cli --asset MA` to print only the expectations baseline (no indexing, no model calls).

## Execution and recovery

Set `LLM_TRACE_DIR` to write one plain-text trace per Thesis run (`thesis_<ASSET>_<start>.txt`): every LLM call with its stage, timing, the model's reasoning, output and prompt. `OLLAMA_CHAT_REASONING=true` makes a thinking model such as qwen3 return its reasoning (it reasons either way); leave it empty for non-thinking models. The trace file and stage label are context variables set by the runner and by `generate_section`, so parallel stages share one file without new parameters. The Thesis v1 evals always write traces next to each run.

`OLLAMA_NUM_PREDICT` caps the tokens one call may generate, reasoning included, and must stay below `OLLAMA_NUM_CTX`. The filing packer leaves that many tokens free, so a prompt and its longest answer fit the window together. Without it a thinking model can loop until its reasoning pushes the prompt out of the context window: in the first baseline a guidance call reasoned for two hours, and an overview call ended up describing an unrelated company. A cut-off answer fails validation and gets the stage's one schema retry.

Resume uses a persistent parent checkpointer and a stable research `thread_id`;
nested subgraphs inherit checkpointing. Freeze the `as_of`, the selected source
and artifact versions, and the policy configuration so a resume cannot mix
newer filings or prices into prior results. Document, chunk, index, and artifact
writes are idempotent under stable source and version keys. Technical failures,
unavailable evidence, and a completed `uncertain` thesis are reported separately.
Checkpoints recover progress; business persistence stores the validated thesis.
The two have different lifecycles. Historical `as_of` replay serves evals; live
runs do not need archive tooling.

## Implementation gaps

The topology and contract match this design. What exists:

- **Stance items**: `StanceItemId` is the set of consensus items. The working hypothesis, catalysts, risks, and stances link to these IDs.
- **Baseline**: `ThesisAssetOverview` carries `exposure_map` (`BusinessLineExposure`) and `working_hypothesis`.
- **Market expectations**: `ThesisMarketExpectations` carries the reference price, target summary, revenue path, `ConsensusFigure` items, readings, `GuidanceItem` items, and `ConsensusFreshness`. `ShortThesisOverview.stances` holds one `ExpectationStance` per consensus figure, each with its `ConsensusSignal` items, the `StancePoint` items of both cases, its confidence, its `StanceComparison`, and its `StanceCheck`. Catalysts and risks keep the disclosed fact (`disclosed_event`, `observable_risk`) apart from the inferred effect (`potential_business_impact`, `potential_impact`).
- **Catalysts and risks**: both carry a `ThesisExposure`. A materiality judgment other than `undetermined` requires evidence. Catalysts add `status`, `direction`, `linked_items`, and `horizon`; risks carry `affected_items` and `InvalidationSignal` items with a `WatchLocation`.
- **Current position**: `StockAssetThesis.current_position` holds the four readings; code computes the metrics and T5 writes the summaries.
- **Eligibility**: `PreparedThesisData.valuation_eligibility` records whether the company is in the (parked) valuation scope, with a required reason when it is not.
- **Evidence flow**: subgraphs return cited evidence beside their result, and the `evidence` state field merges it by ID across the parallel branches.
- **`consistency_check`**: drops claims that cite unknown or post-`as_of` evidence and records them in `dropped_claims`. It merges duplicates within each section: catalysts with the same normalized title, `disclosed_on` and evidence-ID set (the title is part of the key because distinct events often cite the same filing excerpts), and risks with the same normalized text and evidence-ID set. A catalyst and a risk citing the same event both stay, because they answer different questions.

Remaining work:

- Checkpointing and resume (described above) are not implemented; a failed run starts over.
- The endpoint is synchronous and takes minutes; a background job with status polling would suit a UI better.
- Dilution needs a share-count history that the Company Facts normalizer does not keep yet.
- User-facing claim types (reported fact / management view / our analysis) are not yet a `ThesisClaim` field.
- Consensus freshness is per thesis, not per stance; a per-stance check needs saved snapshot history.
- The Thesis watch (poll new 8-Ks against the saved invalidation signals) is planned after the E1–E2 evals.
- The citation check does not yet verify issuer or reporting period; filing evidence carries no CIK.
