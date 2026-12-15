# Thesis Mode v1 LangGraph workflow

This is the execution design behind
[`AssetThesisService`](../app/services/asset_thesis_service.py) and the
[`StockAssetThesis`](../app/domain/schemas/asset_thesis.py) contract.
[`app/agents/asset_thesis/graph.py`](../app/agents/asset_thesis/graph.py) runs
the topology below end to end, and the endpoint returns the validated thesis.
Its final node persists it. Checkpointing is not implemented yet;
see [Implementation gaps](#implementation-gaps).

The audience is retail investors who want to understand what they are investing
in and where the stock currently stands. The workflow turns a small local model
into a disciplined analyst through staged, evidence-bound tasks. Python owns
every calculation and every label; the LLM explains mechanisms, alternative
explanations, and what would change the conclusion.

## Scope and state

V1 valuation targets US nonfinancial companies reporting under US GAAP in USD,
with positive, reasonably stable cash flows and simple capital structures. Banks,
insurers, REITs, loss-making businesses, and complex turnarounds **degrade
gracefully**: the workflow still produces the overview, catalysts, and risks, and
marks valuation as not applicable with a stated reason. It does not fail the
whole thesis.

The fixed research boundary is:
- the latest SEC 10-K,
- the latest 10-Q filed after it,
- relevant 8-K filings and HTML exhibits from the preceding 90 days,
- SEC Company Facts for three complete financial years plus required balance-sheet inputs,
- one price source, which also supplies price context and the next scheduled earnings date.

SEC filings are the source of truth for catalysts and risks. There is no news,
peer, analyst-estimate, macro, or general IR/PDF feed. Without consensus
estimates the workflow cannot know what the market already prices in, so it
never predicts price reactions.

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
| `valuation` (T2) / parent | Baseline, financials, quote, versioned policy | Chosen scenarios, Python DCF range, price-implied view, `valuation_conclusion` |
| `current_catalysts` (T3) ∥ `thesis_risks_and_invalidation` (T4) | Same baseline and valuation result | Separate catalyst and risk fields |
| `consistency_check` / parent (code only) | T3 and T4 results, evidence registry | Merged duplicates, validated citations, dropped-claim log |
| `current_position` / parent (code only) | Prepared data, valuation | Position metrics for four readings |
| `short_thesis_overview` (T5) | Checked findings, position metrics, label | Thesis overview and the four reading summaries |
| `assemble_and_validate` (T6) | All results and evidence IDs | Validated `StockAssetThesis` |
| `persist_thesis` / parent (code only) | Validated thesis and run metadata | Saved `thesis_research_artifact` row and its ID |

Complex subgraphs own internal state. They receive explicit parent inputs and
return selected updates through wrapper nodes. Simple nodes read and update
`ThesisState` directly.

## Main graph

```mermaid
flowchart LR
    START --> initialize_research --> prepare_data
    prepare_data --> asset_overview --> valuation
    valuation --> current_catalysts
    valuation --> thesis_risks_and_invalidation
    current_catalysts --> consistency_check
    thesis_risks_and_invalidation --> consistency_check
    consistency_check --> current_position --> short_thesis_overview --> assemble_and_validate --> persist_thesis --> END
```

The order follows the reasoning chain: observation → economic mechanism → scale
and horizon → affected assumption → signal for revisiting the thesis. Each stage
needs the previous stage's output.

- **`asset_overview` (T1)** builds the shared baseline. Implemented in `app/agents/asset_thesis/overview/` as `retrieve_baseline` → `generate_overview` → `finalize_overview`.
  - Retrieval (`SectionRetriever`, shared with T3 and T4) runs a fixed, versioned set of questions (segments, the revenue disaggregation note, business description, MD&A drivers, latest-quarter change), interleaves their results by rank, adds the chunk that follows any short lead-in ending with a colon (the table it introduces), and packs everything against the complete T1 prompt.
  - The prompt also carries a Company Facts block with `F` labels and code-computed growth and margins for every period, named by fiscal year (FY2025 vs FY2024), so the model cites figures without doing arithmetic. A request's `snapshot_context` is background only and never cited.
  - One schema-enforced call writes a draft: the business description, drivers, historical context, business lines as printed (amount, scale, period), and one **working hypothesis** with assumption IDs and its strongest alternative explanation.
  - Code finalizes: labels become stable evidence IDs, and each business line's **revenue share** is its scaled amount divided by the Company Facts total revenue for the same 12- or 3-month period. Without a matching total, or when the shares of one breakdown (category, region) and period sum past 100%, the shares are null with a reason.
  - A numeric guard (`numeric_check.py`) requires every percentage in a claim to match a code-computed figure or one printed in a supplied excerpt. Driver and history claims that fail are dropped and recorded in `dropped_claims`; the guard cannot catch a correct number attached to the wrong period.
  - Deferred: reusing a stored SQL Snapshot, and candidate catalysts (T3 owns catalysts in v1).
- **`valuation` (T2)**: implemented as `ThesisValuationService` (`app/agents/asset_thesis/valuation/`), called by the parent `valuation` node.
  - **Base assumptions (code, `thesis-dcf-v1`):** revenue growth starts at the two-year CAGR (clamped to policy bounds) and fades linearly toward terminal growth; operating margin, D&A and capex ratios are three-year averages; tax is the average effective rate; the working-capital ratio is the average change in operating working capital over revenue (clamped). Fallbacks and clamps are recorded as limitations.
  - **Scenarios (one LLM call):** for each assumption the working hypothesis affects (except the policy-owned discount rate and terminal growth), the model picks low, base or high from a table of supplied values, with a cited rationale. A rationale stating a percentage that neither code nor the table supports reverts that choice to base. No affected assumption, or an ineligible company, means no model call.
  - **Python runs:** the five-year FCFF DCF plus terminal value with one configured WACC (9%) and terminal growth (2.5%); the enterprise value → equity → per-share bridge from the latest reported debt, cash and shares; low/high operating cases from the company's weakest/strongest reported growth and lowest/highest margin over up to eight fiscal years (policy steps when fewer than four); a 3×3 sensitivity grid (rate ±1pp, growth ±0.5pp) for each case, whose 27 values' minimum and maximum form the **model range**; a reverse DCF solving the constant five-year growth the price implies; and P/E, EV/EBIT and EV/revenue against their own monthly history.
  - **Label (code):** price below the range → undervalued, within → fairly valued, above → overvalued; no price or range → uncertain; ineligible → not applicable. It is stored as `valuation_conclusion` for T5 to copy.
  - Candidate catalysts are not applied before the DCF in v1.
- **`current_catalysts` (T3) and `thesis_risks_and_invalidation` (T4)** run as an all-branch fan-out from `valuation`. Both read the same SEC corpus and the same baseline, and neither needs the other's output. Their retrieval focus differs:
  - T3: recent 8-Ks and exhibits, the latest 10-Q MD&A, guidance, and the scheduled earnings date.
  - T4: current Risk Factors, MD&A headwinds, customer concentration, and segment weakness.

  Fan-out is logical; start with inference concurrency limited to one.

  Both are implemented (`app/agents/asset_thesis/catalysts/`, `risks/`) and follow the T1 pattern: fixed versioned questions through `SectionRetriever`, one schema-enforced draft, then code checks. Shared pieces live in `analysis.py` and `baseline.py`:
  - **Baseline block (background, never cited):** the exposure map with shares and periods, the working hypothesis and its alternative, and the valuation baseline (yearly growth and margin, discount rate, terminal growth, scenario choices, model range, price, price-implied growth). Its percentages are code-computed, so the numeric guard allows them. The Company Facts block (F labels) gives the denominators for materiality.
  - **Exposure check (code):** `affected_business_line` must match an exposure-map line (case-insensitive) or becomes null with a note; a match adds the line's evidence. A `material` or `immaterial` judgment needs evidence the model cited in the exposure itself, otherwise it becomes `undetermined`.
  - **T3 checks:** a catalyst without supplied evidence is dropped; `disclosed_on` is the latest filing date among the cited sources (the model does not write it); duplicate assumption links are removed. Items whose text states an unsupported percentage are dropped.
  - **Earnings-date catalyst (code):** built from the provider's calendar (`MarketCalendarEvidence`, kind `market_calendar`), status `guided`, direction `unclear`, materiality `undetermined`, linked to revenue growth, operating margin, and the hypothesis's operating assumptions (never the discount rate or terminal growth, which a company report does not reveal). Calendar evidence is valid only on the `as_of` Eastern day, because calendars have no history.
  - **T4 checks:** a risk without supplied evidence, affected assumptions, or reassessment signals is dropped; thesis gaps may be uncited.
  - **T4 evidence request:** the first draft may ask one search question. The answer is retrieved, interleaved by rank with the original excerpts (so it competes for the budget instead of filling what is left), and repacked; the model answers once more with a schema that has no request field. If the search adds no new excerpt to the prompt, the first answer stands. Both outcomes are logged in `dropped_claims`.
- **`consistency_check`** is deterministic code and makes no LLM call. It merges events that both branches cite (same evidence ID or event key) and validates citations as described below.
- **`current_position`** (code, `position.py`) computes the metrics behind the four readings: business health (latest fiscal year growth, operating and free-cash-flow margins, net debt and net debt ÷ operating income; dilution is reported as unavailable), valuation (price, model range, base value, price-implied vs historical growth), recent changes (latest quarter vs the same quarter a year earlier), and price context (52-week closing range, drawdown, trailing dividends and yield).
- **`short_thesis_overview` (T5)** (`synthesis/`) is one structured call that writes the thesis overview, the valuation rationale, up to four limitations, and one summary per reading, from the checked findings and the labeled position figures. The label is copied from code. A claim with an unsupported percentage or a different valuation label is replaced by a code-written sentence, or dropped if optional, and logged in `dropped_claims`.
- **`assemble_and_validate` (T6)** builds Sources / Evidence deterministically from the cited IDs and validates the full response; a failure is a pipeline bug (`ServiceError`, no retry).
- **`persist_thesis`** saves one `thesis_research_artifact` row (the response, `research_id`, `corpus_id`, the valuation policy version, the stage prompt versions, and the dropped-claim log) through an injected `ThesisArtifactWriter`. A save failure is a `ServiceError`. `AssetThesisService` returns the thesis only when the run result carries the saved artifact ID.

There is no LLM reconciliation stage that re-evaluates claims, and no separate
Risk Discovery stage.

### Catalysts and risks: materiality against the baseline

A **catalyst** is a dated event, positive or negative, that could change or
reveal a valuation input. A **thesis risk** is a condition that could invalidate
an assumption. Both are matched against the baseline with the same fields:

| Field | Meaning |
| --- | --- |
| Event or condition | What the filing discloses, with dates and evidence IDs |
| Affected line | The business line from the exposure map |
| Exposure | Numerator and comparable denominator, plus charges, impairments, and purchase or other commitments |
| Linked assumption | The valuation assumption ID it confirms, changes, or leaves untouched |
| Horizon | Realized, guided, or conditional, and for how long |
| Gaps | Undisclosed amounts or unresolved mappings |

Rules for judging an event:

- **Judge materiality against the thesis assumptions, not only current revenue.** A product with no revenue today still matters if valuation growth depends on it or if it caused charges.
- **Missing disclosure is not zero exposure.**
- **Conclusions describe the economics only.** Example: a failed launch in a new market, with no reported charge and revenue concentrated in the core network, "doesn't change the drivers behind the valuation". Short-term price reactions are not modeled.

### Current position and wording

The "current position" is a set of separate readings, mostly computed in code.
It is never a single buy/sell-like verdict:

| Reading | Basis |
| --- | --- |
| Business health | Growth, margins, FCF, leverage, dilution |
| Valuation | DCF range and price-implied growth vs the `as_of` price |
| What changed recently | Latest comparable quarter vs prior-year quarter |
| Price context | 52-week range, drawdown, dividend |

The DCF is shown as a range, never as a price target. The label
(`undervalued / fairly_valued / overvalued / uncertain`) is phrased as "price
below / within / above the model range under stated assumptions", with a
not-financial-advice notice. `uncertain` still presents what is known and what
is missing.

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
| Counterevidence breaks a key scenario | One DCF recompute, or mark the result `uncertain` |

Every retry and dropped claim is recorded in run metadata. V1 is a fixed graph
with no autonomous agent loops. Add one only when evals show a specific failure
that the loop fixes. Likewise, merge stages (for example T3 and T4 in one call)
until evals show that splitting helps.

## Data preparation subgraph

Implemented in `app/agents/asset_thesis/data_preparation/`.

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
- **Market data**: `MarketDataTool` prepares the yfinance daily history (closes and dividends), a quote, and the next earnings date. The quote is the close of the last finished one-minute bar at or before `as_of` while the market is open, or the last session close when it is closed, so the price is never newer than `as_of`.
- **Expectations** (`prepare_expectations`, after the three branches): `ExpectationsTool` stores one yfinance snapshot of what other market participants expect (`app/market_data/yfinance_expectations.py`). It covers analyst target changes, estimates and their revisions, rating counts, at-the-money straddles bracketing the next earnings date, short interest, and the dated split history. `app/agents/asset_thesis/data_preparation/expectations.py` turns the snapshot into `PreparedExpectations` in code:
  - each firm's latest target from the last 365 days, with bear/median/bull quartiles only from 8 firms. Targets announced before a split are divided by its ratio, so they are in the same share units as the split-adjusted price feed;
  - a **revenue path** on the issuer's SEC fiscal calendar: the last three reported years, then the consensus current and next year. Analysts' prior-year revenue must match a reported year within `THESIS_EXPECTATIONS_REVENUE_BASE_TOLERANCE`. Otherwise the path is marked `mismatch` (for example after a divestiture or restatement, or with a year not yet filed), and no growth is computed across the two sources;
  - the options-implied earnings move, with ordinary volatility removed using the expiry before earnings;
  - the mean absolute move after past 8-K Item 2.02 releases;
  - the `readings` the Thesis is framed against: median upside, bull–bear spread, consensus vs reported revenue growth, two-year average revenue growth, growth acceleration (each with the fiscal years it compares), EPS revision balance, implied vs typical move, and short share of float.

  Each reading has evidence IDs (prefix `X` for `market_expectations` records), or a reason when it is unavailable. Target changes and past moves work for any `as_of`. Estimates, ratings, options and short interest have no history, so they apply only on the snapshot's day. Options are a supporting view: claims that the Thesis can be checked on for past dates rely on the views with history.

`validate_data_readiness` builds `PreparedThesisData`: issuer identity, the corpus reference, normalized financials, market data, coverage, explicit gaps, and **eligibility** (code rules: SIC 6000–6799 excluded, US-GAAP USD facts, three fiscal years, positive operating income and free cash flow). Ineligible companies continue without valuation instead of failing. The subgraph also returns the Company Facts and price evidence records.

**Reuse.** Market data, expectation snapshots and normalized Company Facts are stored as immutable rows in `source_data_record` (migrations `004`, `006`). A run reuses the newest row observed at or before its `as_of` that passes that kind's rule for that `as_of` (`freshness.py`):

| Kind | Fresh when |
| --- | --- |
| Quote | Market open: at most `THESIS_MARKET_QUOTE_MAX_AGE_MINUTES` old. Closed: from the last close |
| Daily history | Includes the last completed session |
| Earnings date | Retrieved the same ET day and not yet past (no historical view) |
| Company Facts | No newer 10-K/10-Q or amendment is available by `as_of` |
| Expectations | Observed within `THESIS_EXPECTATIONS_MAX_AGE_MINUTES` of `as_of`; a past `as_of` reuses the newest snapshot for its target history only |

NYSE hours are approximated as weekdays 09:30–16:00 ET; a holiday costs one extra fetch, and an early-close day's close is labeled 16:00. Filing corpora are reused across runs whenever the selected document versions are unchanged: the corpus ID excludes the research `as_of`, and retrieval checks that the corpus and each document were published by the run's `as_of`. Run `uv run python -m tests.rag.thesis_prepare_cli --asset MA` to prepare an issuer live, or `uv run python -m tests.rag.thesis_expectations_cli --asset MA` to print only the expectations baseline (no indexing, no model calls).

## Execution and recovery

Resume uses a persistent parent checkpointer and a stable research `thread_id`;
nested subgraphs inherit checkpointing. Freeze the `as_of`, the selected source
and artifact versions, and the assumption configuration so a resume cannot mix
newer filings or prices into prior results. Document, chunk, index, and artifact
writes are idempotent under stable source and version keys. Technical failures,
unavailable evidence, and a completed `uncertain` thesis are reported separately.
Checkpoints recover progress; business persistence stores the validated thesis.
The two have different lifecycles. Historical `as_of` replay serves evals; live
runs do not need archive tooling.

## Implementation gaps

The topology and contract match this design. What exists:

- **Assumption IDs**: `ValuationAssumptionId` is the set of DCF input names. The working hypothesis, catalysts, risks, and the price-implied view link to these IDs.
- **Baseline**: `ThesisAssetOverview` carries `exposure_map` (`BusinessLineExposure`) and `working_hypothesis`.
- **Valuation**: `ThesisValuation` carries `applicability` with `not_applicable_reason`, `price_implied_view`, and `historical_multiples`. `valuation_conclusion` gains `not_applicable`, which is valid exactly when valuation is not applicable.
- **Catalysts and risks**: both carry a `ThesisExposure`. A materiality judgment other than `undetermined` requires evidence. Catalysts add `status`, `direction`, `linked_assumptions`, and `horizon`.
- **Current position**: `StockAssetThesis.current_position` holds the four readings; code computes the metrics and T5 writes the summaries.
- **Eligibility**: `PreparedThesisData.valuation_eligibility` records whether the company is in the valuation scope, with a required reason when it is not.
- **Evidence flow**: subgraphs return cited evidence beside their result, and the `evidence` state field merges it by ID across the parallel branches.
- **`consistency_check`**: drops claims that cite unknown or post-`as_of` evidence and records them in `dropped_claims`. It merges duplicates within each section: catalysts with the same normalized title, `disclosed_on` and evidence-ID set (the title is part of the key because distinct events often cite the same filing excerpts), and risks with the same normalized text and evidence-ID set. A catalyst and a risk citing the same event both stay, because they answer different questions.

Remaining work:

- Checkpointing and resume (described above) are not implemented; a failed run starts over.
- The endpoint is synchronous and takes minutes; a background job with status polling would suit a UI better.
- Dilution needs a share-count history that the Company Facts normalizer does not keep yet.
- User-facing claim types (reported fact / management view / our analysis) are not yet a `ThesisClaim` field.
- The citation check does not yet verify issuer or reporting period; filing evidence carries no CIK.
