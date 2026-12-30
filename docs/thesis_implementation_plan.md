# Thesis subgraph implementation plan

## Context

The Thesis graph topology and contract now match the agreed v1 design (commit `8a21fd9`), but every analytical step is a stub, so `POST /api/v1/asset/thesis` returns 501. This plan fills in the stubs in dependency order, reusing what already exists:
- **SEC client.** `SecEdgarClient` and `select_filings` in `app/market_data/sec_edgar_provider.py`.
- **RAG services.** Storage, explicit-document ingestion, retrieval and context packing in `app/filings/`.
- **LLM client.** `BaseChatModelClient.generate(..., response_schema=...)`.
- **Persistence pattern.** The Snapshot persistence pattern in `app/workflows/asset_snapshot/persistence.py`.

When all phases are done, the endpoint returns a validated `StockAssetThesis`.

Each phase is one reviewable commit with its own tests. This is the approved plan (2026-11-29); [the workflow design](thesis_langgraph_workflow.md) remains the source for stage semantics.

**Status:** Phases 0–5 are implemented and tested; the endpoint returns a validated thesis. Checkpointing and Thesis evals remain.

Implementation notes for Phases 0–1 (where the code differs from the text below):
- `SecFilingContextBuilder.build(..., task=...)` is unchanged; the new `pack(..., prompt=...)` takes any `PackablePrompt`.
- `generate_section` removes unsupplied citation labels after its one retry (`PromptEvidence.resolve`) and records a note; section code decides whether an item survives without them. `ThesisState.dropped_claims` now accumulates across nodes.
- `SecFilingIngestionService.ingest` was removed rather than delegated: the selector depends on the ingestion service, so delegation would be circular. `SecFilingCorpusSelector.prepare` is the automatic entry point.
- Market data kinds are `quote`, `daily_history` (five years of daily closes and dividends, so 52-week context, dividends, and monthly multiples come from one record), and `earnings_date`. The quote comes from minute or daily bars so it is never newer than `as_of`.
- `FinancialMetric` adds `net_income` and `net_cash_from_operating_activities` (needed for eligibility and P/E).
- Eligibility rules are code constants versioned by `ELIGIBILITY_POLICY_VERSION` rather than settings: they define the v1 scope, not tuning.
- Live verification (MA, 2026-11-29) found and fixed: a `ProfitLoss` net-income fallback (normalizer v2), `exx991`-style exhibit filenames, and RAG splitter v5 (layout tables split as prose).
- **Resolved gap (corpus reuse):** filing corpus IDs no longer include the research `as_of`. They hash the asset, issuer, selected document versions, and index version; the manifest `as_of` is the latest document publication time, and retrieval requires it to be at or before the run's `as_of`. A live run whose selection is unchanged reuses the ready corpus without embedding (MA: about 5 s instead of 19 s). See "Corpus reuse across research runs" in `docs/thesis_rag_skeleton.md`.
- The data-prep graph is built by `get_thesis_data_preparation_graph()` and used by the dev CLI; injecting it into the endpoint's graph waits for Phase 5 so the endpoint does not run minutes of preparation before returning 501.

## Cross-cutting design decisions

0. **Every LLM call enforces its response schema.** Each call is `BaseChatModelClient.generate(prompt, response_schema=<DraftModel>)`. Retries call it again with the same schema. There's no free-text parsing and no JSON round-trip.
1. **Code owns numbers, the LLM owns explanations.** LLM output schemas are *draft* models that leave out code-owned fields. Code then builds the public section:
   - revenue shares are computed by code from cited segment amounts;
   - assumption IDs are validated against `ValuationAssumptionId`;
   - the LLM never fills DCF values, labels or position metrics.
2. **One evidence registry per prompt.** A new module `app/workflows/asset_thesis/evidence.py`:
   - assigns short labels: filing excerpts keep the context builder's `E1…`, Company Facts get `F1…`, prices get `P1…`;
   - renders these labels into the prompt;
   - after generation, checks that every cited label was supplied;
   - rewrites labels to stable `ThesisEvidence` IDs and returns only the cited records. The subgraph returns these in its `evidence` output, which the parent merges by ID.

   Stable IDs:
   - `sec-chunk:{chunk_id}` for filing excerpts;
   - `sec-fact:{cik}:{concept}:{unit}:{start}:{end}:{accession}` for Company Facts;
   - `price:{provider}:{asset}:{timestamp}` for prices.

   It reuses `referenced_evidence_ids` from `app/domain/schemas/asset_thesis.py`.
3. **Bounded generation.** One helper, `generate_section()`, does one structured call. On a schema error or invented label it retries **once**, adding the error or the list of valid labels to the prompt. Every retry and dropped claim is logged and appended to `dropped_claims`. There are no other loops, except T4's single evidence-request round.
4. **The packer measures the real prompt.** The packer fits excerpts into ~14.2k input tokens by counting the *complete* rendered prompt. Today it can only render the RAG Q&A template. Section prompts are longer: they add the facts table, the exposure map, assumption values and longer instructions. Measuring them with the Q&A template under-counts by roughly 1–2k tokens, and Ollama then silently cuts part of the prompt.
   - `SecFilingContextBuilder.build` takes the section's prompt builder through a minimal `PackablePrompt` protocol: `version` plus `render(formatted_context) -> str`.
   - The existing `ThesisFilingPromptBuilder` already fits that shape, so RAG evals are unchanged.
   - Each section gets its own prompt builder in `app/workflows/asset_thesis/prompts/`.
5. **Multi-question retrieval.** Each section runs a fixed, versioned list of retrieval questions through `SecFilingRetrievalService.retrieve`. It merges the excerpts by chunk ID, keeping the best rank, and packs them once. The questions live next to the section's prompt builder and are part of its version.
6. **Small typed payloads live in state; the DB is the reusable store.** `PreparedThesisData` carries normalized financials and market data directly as typed payloads. The filing corpus stays a reference (`corpus_id`, `index_version`, `issuer_cik`) because its text and vectors live in the RAG stores.
7. **Market data and Company Facts are stored, and reuse is judged against `as_of` (agreed option C).**
   - **Storage.** Migration `004_source_data_record.sql` adds append-only, immutable rows: asset, CIK, source, kind, `observed_at`, `retrieved_at`, `payload_version`, normalized payload JSON. The index is on (asset, kind, `observed_at` desc).
   - **Kinds:** `quote`, `daily_history`, `monthly_history`, `dividend`, `earnings_date` and `company_facts`. Payloads are stored *normalized* (raw Company Facts can be megabytes). A normalizer version bump makes old rows ineligible.
   - **Code.** A DAO (`SourceDataRecordDao`) in `app/infrastructure/db/dao/`. Freshness lives in a pure `freshness.py` module. Reads and writes go through the tools (`MarketDataTool`, `CompanyFactsTool`) that wrap the providers, following the tool-owned cache rule.
   - **Lookup rule.** Use the newest row observed at or before `as_of` that passes its kind's rule *for that `as_of`*; otherwise fetch and append. A resumed run or an eval replay can't pick up newer data.
   - **Per-kind rules** (config, NYSE hours approximated as weekdays 9:30–16:00 ET; a holiday only causes one harmless refetch):
     - quote: if the market is open at `as_of`, at most 15 minutes old; if closed, observed after the last close;
     - daily history: covers the last completed trading day;
     - monthly history: covers the last completed month;
     - dividend and earnings date: observed the same ET day, and the earnings date is not before `as_of`;
     - company facts: fresh unless the filing list shows a newer 10-K/10-Q (or amendment) filed by `as_of` than the stored record's latest periodic accession.
   - Evidence always uses the quote timestamp, never the fetch time.
8. **Config.** All tuning goes in `app/core/config.py` and `.env.example` under a new "Thesis workflow" category, behind a policy version string:
   - retrieval questions' `top_k`;
   - WACC;
   - terminal growth;
   - scenario deltas;
   - label band;
   - eligibility thresholds.

   The WACC and terminal-growth defaults are placeholders until confirmed.

## Phase 0: Shared plumbing

- `app/workflows/asset_thesis/evidence.py`: the prompt evidence registry, label rendering, label→stable-ID rewrite and the cited-evidence subset.
- `app/grounding/generation.py`: `generate_section(llm, prompt, draft_schema, registry)` with the bounded retry from decision 3.
- `SecFilingContextBuilder`: accept a `PackablePrompt`. Update `app/composition/thesis.py` and existing tests; the RAG eval prompt versions don't change.
- Tests: label rewrite, invented label → retry → drop, budget packing with a fake prompt.

## Phase 1: Data preparation subgraph (`ThesisDataPreparationGraph`)

Topology: `resolve_issuer` → [filings ∥ financials ∥ quote] → `validate_data_readiness`.

- **`resolve_issuer`.** One shared first node: CIK, entity info (SIC, name, fiscal year end) and the filing list available by `as_of`. The filings branch needs it for selection, and the financials branch needs it for the Company Facts freshness check, so the list is fetched once. This is a small change to the doc's diagram.

- **Filings branch.** A new `SecFilingCorpusSelector` (rag package):
  - resolves the CIK;
  - gets `submissions` and runs `select_filings` (10-K, the later 10-Q, 8-Ks from the last 90 days);
  - gets the main documents and `html_exhibits` and builds `FilingDocument`s;
  - calls the existing `SecFilingIngestionService.ingest_documents`.

  `SecFilingIngestionService.ingest(asset, as_of)` is implemented by delegating to the injected selector, which removes the `NotImplementedError`. Corpora are cached by the existing idempotent corpus ID.
- **Financials branch.** `CompanyFactsTool` first checks the stored record (decision 7) and fetches only when it's stale. A new `app/market_data/sec_company_facts.py` normalizer turns `company_facts` JSON into `ThesisFinancialInput` rows plus `CompanyFactEvidence`. It handles:
  - ordered concept fallbacks per metric (for example `Revenues` → `RevenueFromContractWithCustomerExcludingAssessedTax`);
  - FY 10-K duration facts, keeping only those filed by `as_of`;
  - the latest balance-sheet instants;
  - three complete fiscal years plus recent quarters, which the "what changed" reading needs.
- **Quote branch.** A new `MarketQuoteProvider` protocol and a yfinance implementation return the quote and its timestamp, daily and monthly history, the dividend and the next earnings date. Calls run off the event loop with `asyncio.to_thread`. `MarketDataTool` applies the stored-record lookup per kind and appends fresh fetches. Code derives the 52-week range and drawdown from daily history. Evidence is `MarketPriceEvidence`.
- **Readiness and eligibility, in code.** Coverage per corpus component, data gaps, and `valuation_eligibility`:
  - excluded SIC ranges (banks, insurers, REITs);
  - non-USD or non-us-gaap facts;
  - negative operating income or FCF in the latest year;
  - fewer than three fiscal years.

  `SecEdgarClient.submissions` gets a sibling `entity()` that returns SIC, name and fiscal year end; today the submissions root is discarded.
- **State.** `PreparedThesisData` changes:
  - `filings_index` becomes a `PreparedFilingCorpus` reference;
  - `financials` becomes `PreparedFinancials`;
  - `quote` becomes `PreparedQuote`.

  `ThesisDataPreparationState` gains `evidence`, and the `prepare_data` wrapper returns it through `_child_evidence`.
- **Wiring.** Add `@cache` factories in `app/composition/thesis.py` for the selector, normalizer, quote provider and data-prep graph, and inject them into `AssetThesisGraph`.
- **Tests.**
  - Fixture SEC JSON and HTML: selection, as_of cutoff, exhibit pickup.
  - Company Facts normalization: fallbacks, duplicates and amended filings, missing metric → null plus reason.
  - Eligibility cases: bank SIC, loss-making, short history.
  - Quote normalization with a fake yfinance payload.
  - Freshness rules as a pure table of cases: open/closed market, weekend, `as_of` in the past, a newer 10-Q making facts stale, a payload version bump.
  - DAO round trip on the temp SQLite DB, and the tool reusing a fresh row without calling the provider.
  - Subgraph run with fakes.
- **Dev CLI.** `python -m tests.thesis.rag.thesis_prepare_cli --asset MA --as-of …` prints coverage, gaps and eligibility, following the existing `tests/thesis/rag/*_cli.py` pattern.

## Phase 2: Asset Overview subgraph (T1)

Nodes: `retrieve_baseline` → `generate_overview` → `finalize_overview`.

Implementation notes: retrieval is the shared `SectionRetriever` (interleaving by rank, lead-in completion); growth and margins for every period are computed in code; a numeric guard drops list claims with percentages that neither code nor excerpts support; business-line shares of one breakdown and period must not exceed total revenue; the subgraph returns its retry and dropped-citation notes as `dropped_claims`. `THESIS_SECTION_RETRIEVAL_TOP_K` sets excerpts per question. `get_thesis_overview_graph()` and `tests/thesis/rag/thesis_overview_cli.py` run it live; the endpoint wiring waits for Phase 5. Live MA runs (2026-12-01) found the model miscalculating ratios, misreading period names, and copying amounts from other periods; those findings drove the guards above. A T1 run takes about 100–210 s locally.
- **Retrieval questions:** segment and revenue disaggregation, business description, MD&A drivers of results, the latest-quarter change.
- **Draft schema.** Claims citing E/F labels, segment rows (line, reported amount, period, label), and a working hypothesis whose assumption IDs come from an enum in the schema. `snapshot_context` is rendered as background only, never as evidence.
- **Finalize, in code.** It computes `revenue_share` from the cited segment amount and the total-revenue fact. If the amount or period doesn't match, the share is null with a reason. It then builds `ThesisAssetOverview` and returns the cited evidence.
- **Deferred:** reusing a stored Snapshot from SQL, and the "candidate catalysts" output. T3 owns catalysts in v1; I'll update the doc to match.

## Phase 3: Valuation node (T2) and calculations

> **Superseded (2026-12-16).** The DCF valuation below is parked on branch
> `feature/v2-valuation`. T2 is now `market_expectations` (`consensus/`):
> consensus figures in code, guidance extraction, and code-checked stances in T5.
> See `docs/thesis_langgraph_workflow.md`. The notes below are kept as history.

Implementation notes: WACC is one configured value (9%) with terminal growth 2.5%, as chosen on 2026-12-02. `ThesisValuation.scenario_choices` records each chosen scenario and its rationale; the parent state gains `valuation_conclusion`. Live MA verification found MA's cover-page share count last tagged in 2010 (pre-split), so the Company Facts normalizer (v3) now rejects share counts older than about a year, sums share classes from one filing, and falls back to the latest diluted weighted-average count. The bridge uses the latest *reported* debt, cash and shares. `tests/rag/thesis_valuation_cli.py` runs data prep, T1 and T2 live. MA on 2026-12-02: value $461/share (range $375–$597) vs $672 price → overvalued; the price implies 21.1% growth vs 14.3% historical; P/E 39.3 vs a 37.5 own-history median. A beginner explanation of the model and its design decisions is in `docs/thesis_valuation_explained.md`.

- `app/workflows/asset_thesis/valuation/` holds pure functions with exhaustive unit tests:
  - base assumptions from history (versioned policy);
  - FCFF DCF;
  - the EV → equity → per-share bridge;
  - low/high operating cases from up to eight reported fiscal years (weakest/strongest growth, lowest/highest margin; `operating_cases.py`, policy `thesis-dcf-v2`);
  - the WACC × terminal-growth sensitivity grid, run for each operating case;
  - reverse DCF (bisection on the year 1–5 growth, other inputs held constant);
  - own-history multiples;
  - the label rule: price below, within or above the model range (min–max over operating cases × grid); `uncertain` when the range is unavailable.
- **LLM step (small).** Given the working hypothesis and supplied scenario IDs per affected assumption (for example `revenue_growth: low|base|high`), the LLM picks one per assumption, with a rationale claim. Code applies the history cases for growth and margin and the config deltas for the rest.
- **Not eligible.** No LLM call: build the `not_applicable` valuation with nulls and reasons.
- The parent `valuation` node calls a `ThesisValuationService` injected through the graph constructor.

## Phase 4: Catalysts (T3) and Risks (T4) subgraphs

- Both use the same pattern as T1, with their own questions:
  - T3: recent 8-Ks and exhibits, 10-Q MD&A, guidance;
  - T4: Risk Factors, headwinds, concentration.
- Inputs: the overview, the exposure map and the valuation assumption values.
- Draft schemas mirror `ThesisCatalyst` and `ThesisRisk`. Code checks exposure evidence and the assumption IDs.
- **T4 evidence request.** The draft may include an optional `evidence_request` question. If present, run one extra retrieval and regenerate once.
- **Earnings-date catalyst.** Built in code from the quote. This needs a new evidence kind, `market_calendar`.
- **Deferred to evals:** retrieval form and section filters. If question-only retrieval mixes in the wrong forms, add an optional `forms` filter to `FilingRetrievalRequest`.

Implementation notes: `catalysts/` and `risks/` share `analysis.py` (exposure draft and check, evidence labels, section context) and `baseline.py` (exposure map, hypothesis and valuation baseline rendered as uncited background whose percentages the numeric guard allows). The model never writes `disclosed_on`; code takes the latest filing date among the cited sources. Earnings evidence is `MarketCalendarEvidence` (`PreparedMarketData.next_earnings` replaces `next_earnings_date`), valid only on the `as_of` Eastern day. The T4 request is interleaved by rank with the original excerpts and skipped when it adds no excerpt to the prompt. `get_thesis_catalysts_graph()`, `get_thesis_risks_graph()` and `tests/thesis/rag/thesis_analysis_cli.py` (prep → T1 → T2 → T3 ∥ T4 → consistency check) run it live. MA on 2026-12-06: T3 + T4 took about 360 s; 4 catalysts (restructuring charge, debt issuance, litigation provisions, the code-built earnings date) and 6 risks; the evidence request ("estimated impact of the DOJ investigation") added 4 excerpts. Findings for evals: assumption links are sometimes wrong (debt issuance linked to capex and tax rate); prior-year charges appear as catalysts; and similar litigation risks are not merged. The run also showed the consistency check's catalyst key (disclosure date + cited IDs) merging distinct events that cite the same 10-Q excerpts; the key now includes the normalized title. Prompts v2 (`thesis-catalysts-v2`, `thesis-risks-v2`) are restructured for small models: headed sections, numbered rules, plain definitions, an assumption guide saying what moves each input (financing events link none; discount rate and terminal growth are never linked), a recency rule for catalysts, a merge-same-matter rule for risks, one worked example, and a checklist repeated after the excerpts. Ollama uses the response JSON schema only as a decoding grammar, so the model never sees Pydantic field descriptions; every field rule must be in the prompt text. The fixed instructions grew to about 1,350 tokens, which leaves less room for excerpts. One live MA run with v2 on 2026-12-08 (n=1, not an eval): the links became plausible (charges → operating_margin, acquisition → D&A, partnership → revenue_growth); no financing event or prior-year charge was listed; DOJ and EC merged into one risk. Still open: a generic litigation risk overlaps the DOJ risk; the currency risk lost its business line; one thesis gap describes our exposure map rather than the filings.

## Phase 5: Position, synthesis, assembly, persistence, endpoint

This phase turns the finished pieces into one validated, saved response.

- **`current_position` (new code node after `consistency_check`).** Python computes each reading's metrics:
  - growth, margins, FCF, leverage and dilution;
  - the model range vs price;
  - the latest quarter vs the prior-year quarter;
  - the 52-week range, drawdown and dividend.

  It needs the prepared data and the valuation, and T5 needs its output; it doesn't need T3 or T4. It stays out of the valuation node because business health and recent changes aren't valuation. I'll update the graph, tests and doc.
- **T5 (one structured LLM call).** It writes the thesis overview, the valuation rationale, the main limitations *and* the four `PositionReading.summary` sentences in one call, instead of four extra calls. `valuation_conclusion` is copied from the code label; the draft schema has no field for it.
- **T6 `assemble_and_validate` (code only).** It builds `StockAssetThesis`:
  - identity, CIK and `researched_at`;
  - `data_coverage` from data prep;
  - the sections;
  - `sources_and_evidence`, which is the merged evidence filtered to the IDs actually cited in the final response.

  Then the full model validates. A failure here is a pipeline bug, since every LLM section was already validated on its own, so it raises `ServiceError` (502) with no LLM retry.
- **`persist_thesis`.** This mirrors Snapshot: a `research_artifact` row plus a new `thesis_research_artifact` row (migration `005`). That row stores the response JSON, `research_id`, `corpus_id`, the valuation policy version, and the model and prompt versions. Only validated theses are saved; LangGraph checkpoints are separate recovery data.
- **Endpoint.** The runner returns `final_response` and the service returns it, so the 501 goes away. AGENTS.md, `thesis_mode_v1.md` and the workflow doc gaps are updated.

Implementation notes (where the code differs from the text above):
- **Persistence is the graph's last node.** `persist_thesis` saves through an injected `ThesisArtifactWriter` protocol (implemented by `ThesisArtifactPersistenceService`), so the graph depends on a capability, not on `app/services`. `AssetThesisGraphRunner.run_result` returns the thesis with `research_id`, `as_of`, `corpus_id`, `dropped_claims` and `research_artifact_id`; `AssetThesisService` refuses a result without an artifact ID. A save failure is a `ServiceError` (502). Snapshot follows the same pattern (`persist_snapshot`). An earlier version of this phase saved from the service; it moved into the graph so every research operation, including Chroma and SQL reads, stays inside one graph.
- **`thesis_research_artifact`** (migration `005`) stores `research_id` (unique), `corpus_id`, `valuation_policy_version`, `prompt_versions_json` (one version per stage), `dropped_claims_json` (the run's retry and drop log) and `output_json`. The shared `research_artifact` row holds the asset, `as_of` and model; its single `prompt_version` column stays empty for Thesis.
- **`current_position`** (`position.py`) computes `PositionMetrics` (an internal state model) from the latest fiscal year, the latest balance sheet, the latest quarter against the same quarter a year earlier, the valuation, and 52 weeks of daily closes. Leverage is net debt and net debt ÷ operating income. Dilution is returned as unavailable: the Company Facts normalizer keeps only the latest share count. The 52-week range uses closes, not intraday highs.
- **T5** (`synthesis/`, `thesis-synthesis-v1`) is one call with the small-model prompt layout. Its inputs are the checked findings and the position figures with E/F/P labels (at most four labels per line); it sees no filing excerpts. Code checks each claim: an unsupported percentage or a valuation label other than the code label replaces a required claim with a code-written sentence (the valuation rationale falls back to "price vs model range") and drops an optional limitation. Every replacement goes into `dropped_claims`.
- **T6** (`assembly.py`) filters the merged evidence to cited IDs and raises `ServiceError` without retry when validation fails.
- **Endpoint.** The 501 response is gone; `AssetThesisNotImplementedError` now only signals an unconfigured graph in tests. The request is synchronous and takes minutes.
- **Live MA through the endpoint (2026-12-08):** HTTP 200 in 677 s, saved as one `thesis_research_artifact` row; label `overvalued` (price $677.22 vs model range $334.53–$531.40; implied growth 22.1% vs 14.3% historical); 5 catalysts, 6 risks, 69 cited sources; no T5 claim was replaced. Finding: T5 rendered net debt ÷ operating income (0.73) as "73.0%", because every `ratio` metric is formatted as a percentage; a leverage multiple needs its own display.
- **Live MA with `thesis-dcf-v2` history cases (2026-12-12):** HTTP 200 in 735 s, saved from the graph's `persist_thesis` node. History covered FY2018–FY2025. Low case: growth −5% (2020's −9.4% clamped by the floor), margin 48.7%; high case: growth 23.4% (the 2021 rebound), margin 57.6%. The model range widened from $334.53–$531.40 to $170.40–$685.40, so the label moved from `overvalued` to `fairly_valued` at a $661.33 price. Finding: with extremes, one-off years (the 2020 shock, the 2021 rebound) set the range, and a range this wide says little. Whether to use extremes, less extreme years, or `uncertain` above a width threshold is for the valuation backtest to decide.

## Critical files

| Phase | Files |
|---|---|
| 0 | `app/workflows/asset_thesis/evidence.py` (new), `generation.py` (new), `app/filings/context_builder.py`, `app/composition/thesis.py` |
| 1 | `app/workflows/asset_thesis/subgraphs.py` → `data_preparation/` package (with `freshness.py` and the tools), `rag/services.py`, new `rag/corpus_selector.py`, `app/market_data/sec_edgar_provider.py`, new `sec_company_facts.py`, `yfinance_provider.py` + `providers.py`, `migrations/004_source_data_record.sql`, `models.py`, new DAO, `state.py`, `graph.py`, `core/config.py`, `.env.example` |
| 2–4 | `app/workflows/asset_thesis/{overview,catalysts,risks}/`, `app/workflows/asset_thesis/prompts/`, `valuation/` |
| 5 | `graph.py`, `migrations/005_thesis_research_artifact.sql`, DAO, `service.py`, endpoint, docs |

## Verification

- **Each phase:** `make test`, `make lint`, `make format-check` on the touched files, with new unit tests using fakes (frozen LLM, fixture SEC JSON/HTML, fake yfinance), following the `tests/thesis/rag/test_thesis_rag_graph.py` style.
- **Phase 1:** run the dev CLI live for MA against real SEC/yfinance (it needs `SEC_USER_AGENT` and local Ollama embeddings). Check the selected accession numbers, coverage and eligibility by hand.
- **Phases 2–5:** a live run for MA with local Ollama through the per-phase CLIs; after Phase 5, through `POST /api/v1/asset/thesis` at `/docs`.
- **Later:** Thesis evals under `evals/` for end-to-end grounding and label stability. They're not part of this plan's phases.
