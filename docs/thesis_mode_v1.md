# Thesis Mode v1

`POST /api/v1/asset/thesis` accepts `AssetThesisRequest`, runs the full Thesis
graph, saves the validated result, and returns `StockAssetThesis`. A run takes
minutes on local Ollama. Invalid requests return 422. Execution and persistence
failures use the `ServiceError` / 502 boundary, separately from research
uncertainty (a completed thesis can hold low-confidence and `unclear` stances).

```json
{"asset": " nvda ", "asset_type": "stock"}
```

The asset is stripped and uppercased, with Snapshot's 1–32 character limit.
Only `stock` is accepted. Company eligibility cannot be verified until research
execution exists. `snapshot_context` optionally accepts a same-asset
`StockAssetSnapshot`; it is background, never a prerequisite or primary evidence.
It does not alter the response contract. The request has no assumption field:
the consensus comes from the expectations snapshot and every policy value from
versioned configuration.

## Mapping to Snapshot

| Snapshot | Thesis |
| --- | --- |
| `app/workflows/asset_snapshot/schemas.py` / `StockAssetSnapshot` | `app/domain/schemas/asset_thesis.py` / `StockAssetThesis` |
| `AssetSnapshotRequest` | `AssetThesisRequest` |
| `app/api/v1/endpoints/asset_snapshot.py` / module `router` | `app/api/v1/endpoints/asset_thesis.py` / module `router` |
| `AssetSnapshotService.get_snapshot` | `AssetThesisService.get_thesis` |
| `AssetSnapshotGraphRunner` | `AssetThesisGraphRunner` |
| `AssetSnapshotRouterGraph` | `AssetThesisGraph` shell |
| `get_asset_snapshot_service` in `app/composition/snapshot.py` | `get_asset_thesis_service` in `app/composition/thesis.py` |
| `/asset/snapshot` in the v1 router | `/asset/thesis` in the same route family |

The asynchronous service now delegates to an injected `AssetThesisGraphRunner`,
matching Snapshot's service/runner dependency chain. `AssetThesisGraph` now
compiles the parent topology, including the deterministic `consistency_check`.
The composition root injects every stage and the artifact writer; the graph's
`persist_thesis` node saves each validated thesis, and the service refuses a
result that was not saved. `AssetThesisNotImplementedError` now only signals a graph built
without its stages, as in unit tests.
Importing and registering the endpoint do not construct external clients; they
are built on the first request. Existing application startup still initializes the shared
local SQLite database. Data preparation selects and indexes filings, normalizes
SEC Company Facts, and prepares market data, storing reusable source records in
SQLite (see [the implementation plan](thesis_implementation_plan.md)).

## Response contract

The required sections are `short_thesis_overview`, `asset_overview`,
`market_expectations`, `current_catalysts`, `thesis_risks_and_invalidation`, and
`sources_and_evidence`. The envelope carries stock identity, optional SEC CIK,
a timezone-aware research timestamp, coverage of each corpus component, and
`current_position`: four code-computed readings (business health, expectations,
recent changes, price context) with sourced metrics, never a buy/sell verdict.
The 90-day filing window is relative to that research timestamp. Coverage records
actual completeness and missing-data explanations, not execution progress.

Claims refer to unique, stable evidence IDs; validation rejects duplicate IDs and
dangling references throughout the response. Filing evidence retains accession,
form, filing date, document/exhibit URL and passage/chunk locator. Company Facts
evidence retains accession, filing date, taxonomy, concept, unit, period and value.
Price evidence identifies the provider and quote timestamp; expectations evidence
identifies the provider, the view (targets, estimates, ratings, options, short
interest) and the snapshot time. Each record has a retrieval timestamp.
Inference/uncertainty can have no citation; factual claims should cite the corpus.

`market_expectations` is computed in code: the reference price, the analyst
target summary, the revenue path, up to four `ConsensusFigure` items (revenue and
EPS for the current and next fiscal year, with average, range, analyst count and
growth), the expectations readings, management guidance (`GuidanceItem`, with the
midpoint against consensus when comparable), and `ConsensusFreshness` (whether
the price and the consensus have caught up with recent events). Rates and ratios
are decimals (`0.10` is 10%); amounts are unscaled USD and per-share values USD
per share.

`short_thesis_overview.stances` holds one `ExpectationStance` per consensus
figure: `above`, `in_line`, `below` or `unclear`, its `confidence`, the computed
`signals`, the case for each side (`case_above`, `case_below`), the reasoning that
weighs them, the development that would change it (`would_change_if`, with where it
would show up), the report that will grade it (`resolves_on`), and the code check
(`kept` or `downgraded`, with notes). A mixed picture is a stance with low
confidence; only code writes `unclear`, when a check rejects the stance. It never
stands in for a failed run. The thesis never calls the stock undervalued or overvalued and sets
no price target.

Every missing numeric value must be `null` with a nonblank `unavailable_reason`;
zero is an actual value. Unknown event dates are nullable, catalysts may be
empty, and invalidation signals need no invented numeric thresholds.

The Asset Overview carries an exposure map (business lines with sourced revenue
shares and periods) and one working hypothesis linked to consensus item IDs
(`StanceItemId`). Catalysts and risks each carry an exposure assessment; any
materiality judgment other than `undetermined` requires evidence, because
missing disclosure is not zero exposure. Catalysts also record status, direction,
horizon and linked item IDs, and describe economic effects rather than predicted
price reactions. Each thesis risk states its `open_question` and its
`invalidation_signals`: what would show the risk happening, which way the items
would move, and where it would first show up (8-K item, 10-Q or 10-K);
`thesis_gaps` holds evidence gaps that limit testing the thesis as a whole.

## Scope and orchestration

V1 targets US companies reporting under US GAAP in USD. A company without an
analyst consensus on a reported fiscal year degrades gracefully: overview,
catalysts, risks and position are still produced, and the thesis takes no stance
and says why. The custom DCF is parked for v2.

The corpus is the latest SEC 10-K, the latest 10-Q if filed after that 10-K,
relevant 8-Ks and available HTML exhibits from the last 90 days, SEC Company Facts
for three complete financial years plus required balance-sheet inputs, one
market-price source with a benchmark, and one market-expectations snapshot.
Catalysts, risks and guidance come only from the filings. There is no news
provider, peer universe, macro feed, or universal IR/PDF crawler.

1. Prepare and index the shared research data, including the expectations baseline.
2. Build the Asset Overview baseline: exposure map and working hypothesis.
3. Place the consensus on the issuer's fiscal calendar and extract management
   guidance (T2).
4. Produce Current Catalysts and Thesis Risks & Invalidation in parallel against
   that baseline, then merge duplicates and validate citations in code.
5. Compute consensus freshness and the position readings in code.
6. Draft one stance per consensus item and the overview; check the stances in
   code; assemble sources, validate, and save the thesis.

Python calculates the consensus figures, comparisons, freshness and position
readings and checks every stance; LLMs extract guidance and explain evidence and
uncertainties. There is no separate Risk Discovery stage or LLM reconciliation
stage; retries are bounded and tied to new information. See
[the workflow design](thesis_langgraph_workflow.md) for stage details and the
remaining gaps (checkpointing, the Thesis watch).
