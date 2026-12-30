# Architecture

This document describes spider-ai — an asset market research copilot.

## Overview

The project is a FastAPI application that delegates LLM calls to a local Ollama
service. The codebase uses a vertical agent package for the Asset Snapshot
capability: the router graph, stock subgraph, graph state, nodes, runner,
resolver, and workflow-facing tools live together under
`app/workflows/asset_snapshot/`.

Horizontal infrastructure remains outside the agent package. Market-data
providers live in `app/market_data/`, LLM adapters live in `app/llm/`, Pydantic
schemas shared by several packages live in `app/domain/schemas/`, HTTP lives in
`app/api/`, and services are built in `app/composition/`. SQLAlchemy/SQLite lives in
`app/infrastructure/db/`.

### Request flow (high-level)

```
Client -> HTTP -> FastAPI endpoints (app/api/v1/endpoints)
                             -> Services (app/workflows/<feature>/service.py)
                             -> AssetSnapshotGraphRunner
                             -> AssetSnapshotRouterGraph
                             -> StockSnapshotSubgraph
                             -> Capability tools
                             -> Market data providers
                             -> LLM client (app/llm) -> Ollama
                             -> validated snapshot persistence -> SQLite
```

The terminal interface takes the same path without HTTP:

```
app/cli (SpiderApp -> LocalResearch) -> composition root (app/composition/terminal.py)
    /snapshot -> AssetSnapshotService -> ... as above
    /sec      -> SecAnalyst (company filings -> search -> cited answer)
```

## Main components

- **API**: `app/main.py` mounts the v1 router (`/api/v1`) defined at [app/api/v1/router.py](../app/api/v1/router.py). Endpoints live under [app/api/v1/endpoints](../app/api/v1/endpoints).
- **Terminal interface**: `app/cli/` is a Textual chat with two features, Asset Snapshot and the SEC analyst.
  - `commands.py` turns a typed line into an action and lists the slash commands; `app.py` is the screen and runs one request at a time; `blocks.py` lays out results; `theme.py` and `app.tcss` hold the grayscale palette and styles.
  - `research.py` is its only link to the features. `LocalResearch` builds the services from the composition root after the screen is drawn, because importing them takes seconds, and checks that Ollama runs and has the models before a request starts.
  - `setup.py` holds the `/setup` fields and writes `.env` in one go at the end. The app then returns the saved values and `__main__.py` replaces the process, because settings and services are cached. Values never reach the chat, the input history or the log.
  - `trust.py` asks once per launch folder and remembers a yes in the user's home (`SPIDER_AI_TRUST_PATH`). Nothing reads files from that folder yet; a feature that does must rely on this answer.
  - `models.py` is the `/model` list. `LocalResearch.use_model` saves `ASSET_SNAPSHOT_MODEL` or `SEC_ANALYST_ANSWER_MODEL` with its reasoning switch in `.env`, and `reload_models` in the composition root rebuilds only the services that hold a model, so the chat goes on without a restart. The filings model also reads each figure a second time, so its thinking switch for that step is saved too: a level for gpt-oss, off for others. SEC question rewording keeps `SEC_ANALYST_REWORD_MODEL` and Thesis `OLLAMA_CHAT_MODEL`.
  - It calls `SecAnalyst` directly instead of `ChatService`, so a ticker the SEC does not list is refused, never answered without sources.
  - A new feature needs a command, an action, a `Research` method and a block.
- **Progress**: long steps call `report_step` (`app/core/progress.py`). An interface that opened a `progress_listener` shows them; otherwise the call does nothing.
- **Composition root**: `app/composition/` builds every service, one module per feature, with shared clients in `shared.py`.
- **Services**: each workflow's `service.py` is its application-level use case. `AssetSnapshotService` delegates to the Asset Snapshot graph runner; `ChatService` answers company questions through `SecAnalyst` and calls the LLM client directly for the rest.
- **Asset Snapshot agent**: `app/workflows/asset_snapshot/` owns Asset Snapshot orchestration: router graph, stock subgraph, graph states, nodes, runner, resolver helpers, and capability tools.
- **Capability tools**: `app/workflows/asset_snapshot/tools/` exposes provider-normalized data to graph nodes through concrete tool classes such as `CompanyProfileTool`, `CompanyPeersTool`, and `CompanyFundamentalsTool`, and owns their five-hour result caches.
- **Schemas**: Pydantic models in `app/domain/schemas/` define request/response models and normalized provider context.
- **Market data**: `app/market_data/` contains provider protocols, the yfinance profile provider, and optional FMP provider. Adapters fetch and normalize data without maintaining result caches.
- **LLM clients**: Adapter layer in `app/llm/` (e.g. `ollama_client.py`) — wraps `langchain-ollama`/`ChatOllama`.
- **Prompts**: `app/workflows/<feature>/prompts/` holds the prompts of one workflow, next to the code that uses them.
- **Filing search**: `app/filings/` parses, splits, indexes, searches and reranks SEC filings, and packs passages into a prompt's token budget.
- **Grounding**: `app/grounding/` holds structured generation with one repair, and the number checks.
- **Core**: `app/core/` contains configuration, rich terminal logging, and shared utilities.
- **Persistence**: `app/infrastructure/db/` contains the async SQLite engine,
  SQL migrations, typed ORM models, and focused DAO classes.

## Package boundaries

Imports go one way, and `make lint` checks it (`[tool.importlinter]` in `pyproject.toml`):

```text
api, cli              entry points
composition           builds the services
workflows             asset_snapshot, sec_analyst, chat (each with its prompts, schemas, service)
infrastructure        SQLite
filings, grounding    shared filing search; shared checks on model output
llm, market_data      model and data vendors
core
domain                contracts several packages use
```

Workflows do not import each other, except chat, which sits on the SEC analyst. The app
never imports `evals`.

The Asset Snapshot code follows a vertical feature-package style:

```text
app/workflows/asset_snapshot/
  runner.py                    # service-facing graph runner
  asset_resolver.py             # ambiguous stock input pre-check helpers
  router/
    graph.py                    # top-level AssetSnapshotRouterGraph
    routing.py                  # asset-type routing/finalization nodes
    state.py                    # minimal router state
  stock/
    graph.py                    # StockSnapshotSubgraph wiring
    nodes.py                    # stock-specific graph nodes
    state.py                    # stock-specific graph state
  tools/
    cache.py                    # five-hour in-memory tool result cache
    company_profile.py          # yfinance primary, FMP fallback
    company_peers.py            # Peer discovery and cached profile enrichment
    company_fundamentals.py     # optional yfinance signals, empty fallback
```

Dependency direction:

```text
API endpoint
  -> AssetSnapshotService
  -> AssetSnapshotGraphRunner
  -> AssetSnapshotRouterGraph
  -> StockSnapshotSubgraph
  -> Company*Tool classes
  -> market_data providers

Validated result (router graph's final `persist_snapshot` node)
  -> SnapshotArtifactPersistenceService (injected writer)
  -> focused DAOs
  -> SQLite
```

The service checks that the runner's result carries a saved
`research_artifact_id` and turns a missing one into a `ServiceError`. A router
built without a writer (evals, unit tests) skips the persist node.

The router chooses the asset-domain workflow. Stock-specific prompts, nodes,
fallback behavior, and tool calls stay inside the stock subgraph. Vendor API
selection stays inside tools/providers.

## API surface (important endpoints)

- `GET /api/v1/health` — health check, returns `{status: "ok", service: "<name>"}`.
- `POST /api/v1/asset/snapshot` — runs the Asset Snapshot workflow. Expected JSON shape:

```json
{ "asset": "NVDA", "asset_type": "stock" }
```

Response model: `StockAssetSnapshot`, containing `summary`, `business_or_asset_profile`,
`market_context`, `peer_landscape`, `structural_drivers`, `structural_risks`,
and `data_scope`.

- `POST /api/v1/chat` — main chat endpoint. Expected JSON shape:

```json
{ "message": "<user question>", "asset": "<optional US ticker>" }
```

With a ticker the SEC lists, the answer comes from the company's latest 10-K, the 10-Q
after it and recent 8-Ks. `answer` is the whole reply as text. The same content is also
split into fields: `company`, `status` (`answered`, `partial_evidence` or
`insufficient_evidence`), `facts` (each with source numbers), `reading` (our
explanation, not a filing fact), `missing`, and `sources` (form, filing date, section,
SEC link and the passage itself). The first question about a company also indexes its
filings, which takes a few minutes; SEC or model failures return 502.

Without a ticker, or with one the SEC does not list, only `answer` and `model` are set
and the text comes from the model alone.

Note: `/chat` without the `/api/v1` prefix will return 404. The chat endpoint expects `POST`, not `GET`.

Thesis Mode runs at `POST /api/v1/asset/thesis`: `AssetThesisService` invokes
`AssetThesisGraphRunner`, which runs `AssetThesisGraph` and returns a validated
`StockAssetThesis`; the service then saves it. See [Thesis Mode v1](thesis_mode_v1.md)
for the contract and [the workflow](thesis_langgraph_workflow.md) for the graph.

`EconomicThesisGraph` (`app/workflows/asset_thesis/economic/`) is its intended
replacement and is not behind a route yet. It reuses issuer lookup, Company Facts,
and filing retrieval, then runs one model call per section:

```text
resolve_issuer -> index_filings | read_recent | load_history | load_calendar
  -> load_peers -> write_facts -> read_letters -> write_overview -> write_changes
  -> write_catalysts -> write_plans -> write_risks -> write_conclusions -> assemble
```

Code computes every figure and writes it as a numbered sentence (`F1`); filing
passages are `E1`. A section's facts must match the references they cite; its
readings may only use numbers of the facts their own item cites, and their
direction words ("faster", "slower") must agree with them. A number keeps the
period of the sentence that prints it, a date must be one the sources give, and a
reported quarter is not told as a forecast. Code also writes the facts a model
gets wrong when it reads one line at a time: where cash came from and went, the
leadership changes in filing order with their reasons, and that a sold business is
left out of both periods compared; a reading on cash or leadership must cite them.
Code sets the thresholds of the open questions: the model picks one and a side,
the reading must point the way that side does, a bar beyond management's forecast
needs a passage that says why, and code words both outcomes, so every result counts
for one of them. `generate_checked` retries once with the problems listed and then
drops only the items that still fail.

`ChainThesisGraph` (`chain_graph.py`, contract `economic_chains.py`) is a prototype
that keeps the same sources and figures but changes what the model is asked for.
The model makes no forecast and retells no facts. It picks the figures and filing
sentences that matter and explains how one leads to the next; code prints each pick
word for word, so a direction, period, or owner cannot be retold wrongly:

```text
... -> read_special_costs -> write_facts -> read_letters
  -> write_business (claims checked) -> write_chains -> check_chains
  -> write_chain_conclusions -> assemble_chains
```

`read_special_costs` copies costs the results letter names but the SEC's data does
not tag, such as a legal settlement booked in running costs; code checks the amount
is printed and gives every margin with and without it, so a one-time charge is not
read as a trend.

`write_business` picks the figures that show how the company earns today and what
speaks for and against it, and names its bets: the markets and products management
is putting money into, with their size today. A checking call drops a bet the filings
contradict, because every later step builds on the bets.

A chain starts from one to three picked facts and follows up to four links, in the
model's own words, to a bet, a business line, or the whole business. Its potential
size is judged against picked figures. For a passage the model copies a sentence;
code finds that sentence in the passage and prints it whole, with any condition the
copy left out. Two chains from the same facts in the same direction are one.

A separate checking call sees only the references a chain cites, marks each link
supported, inferred, or contradicted, and corrects the size. Code cuts a chain at a
contradicted link, but only when the checker quotes the words that contradict it.
Open questions test inferred links, and what to watch is the disclosure or event that
would confirm or break a chain; code adds when that source next reports and the
chain's size.

Code checks only what needs no understanding: a picked sentence is in its passage, a
number in the model's own words is printed in the material shown (rounding allowed),
cited IDs were shown, and shown links cite something. After one retry the answer with
more usable items is kept, so a longer answer is not punished for having more to
correct, and an item that still fails is dropped alone.

`ECONOMIC_CHAIN_MODE=split` finds and checks chains one topic at a time, each with
its own passages and figures; only the news and bet topics see the bets in full,
because a small model otherwise repeats the bets in every topic. It then leaves out
chains that tell the same story twice. `single` does it once with all material. Both
ask how each new bet could fail on its own terms, not only whether it can be paid for.

## Asset Snapshot workflow

External code calls only `AssetSnapshotService`, which delegates to
`AssetSnapshotGraphRunner`. The runner invokes `AssetSnapshotRouterGraph`. The
router chooses the asset-domain workflow and currently routes only `stock`
requests into `StockSnapshotSubgraph`.

```mermaid
flowchart TD
    API[Asset Snapshot API] --> Service[AssetSnapshotService]
    Service --> Runner[AssetSnapshotGraphRunner]
    Runner --> Router[AssetSnapshotRouterGraph]

    Router -->|stock| StockGraph[StockSnapshotSubgraph]
    Router -->|ETF - future| Unsupported[Unsupported Asset Type]
    Router -->|commodity - future| Unsupported
    Router -->|crypto - future| Unsupported

    StockGraph --> Profile[CompanyProfileTool]
    StockGraph --> Peers[CompanyPeersTool]
    StockGraph --> Fundamentals[CompanyFundamentalsTool]

    Profile --> YF[yfinance primary]
    Profile --> FMPProfile[FMP fallback]
    Peers --> FMPPeers[FMP primary]
    Peers -->|candidate profiles| Profile
    Fundamentals --> YFSignals[yfinance optional signals]

    StockGraph --> LLM[LLM generation]
    LLM --> Validation[Pydantic validation]
```

Router node order:

```
request
  -> route_asset_type
  -> stock_snapshot_node, when asset_type == stock
  -> finalize_router_result
```

Stock subgraph node order:

```
request
  -> ambiguous_asset_resolution
  -> company_profile
  -> company_peers
  -> fundamentals
  -> generate_snapshot
  -> validate_snapshot
```

Router state is intentionally minimal: request, selected asset type, validated
output, an opaque frozen `AssetSnapshotEvidence` bundle, and a controlled error
string. Individual company profile, peers, fundamentals, prompts, raw LLM
output, and selected providers are not exposed as router-state fields.

Stock state contains stock-specific workflow values such as optional
`resolved_asset`, normalized `AssetProfileContext`, `CompanyPeersContext`,
`CompanyFundamentalsContext`, generated prompt, the typed `validated_output`,
data scope, and errors. There is only one snapshot output field in stock state.

Important behavior:

- Ticker-like stock inputs skip the LLM resolver.
- Ambiguous stock inputs may call the LLM resolver before tool execution.
- Resolver output is parsed as JSON, validated with Pydantic, and sanity-checked
  before use.
- Tool calls still happen after resolution attempts; the LLM resolver never
  replaces market-data grounding.
- Graph nodes are capability-based, not vendor-based. Vendor fallback belongs
  inside tools/providers.
- Peer and fundamentals tools derive their asset symbol from
  `AssetProfileContext` when provider-grounded profile context exists. Without
  a profile, they return empty fallback contexts and do not make symbol-only
  provider calls.
- If profile, peers, or fundamentals are missing, the graph continues with
  explicit fallback context.
- Unsupported asset types fail explicitly and do not execute stock logic.
- Snapshot generation uses Ollama's JSON-schema mode with `StockAssetSnapshot`
  in a single call, without application-level retries or repair. The
  Pydantic object passes directly to finalization for metadata normalization
  and peer warnings.

## Market data

The stock subgraph calls Asset Snapshot capability tools:

- `CompanyProfileTool`: yfinance primary, FMP fallback if configured.
- `CompanyPeersTool`: FMP candidate discovery if configured, otherwise empty peers;
  candidate profiles are enriched through the injected `CompanyProfileTool`.
- `CompanyFundamentalsTool`: selected optional signals already available from
  yfinance, otherwise an empty normalized context.

The graph depends on concrete capability tool classes, not provider protocols or
vendor clients. Provider protocols remain in `app/market_data/providers.py`,
where they describe the vendor-adapter boundary.

Capability tools never construct providers internally. The API dependency
composition root creates the shared yfinance provider and includes FMP only when
it is configured. A configured profile fallback is still selected dynamically
at request time when the primary provider fails or returns no usable profile.

### Peer evidence and relationship analysis

`CompanyPeer` holds identity, discovery provider, and an optional nested
`AssetProfileContext` (`profile`). The nested profile retains its own provider and
fetch timestamp. It supplies business summary, sector, industry, and other
normalized company facts. `peer_type`, `relationship_area`, and `why_relevant`
belong only to the generated `PeerRelationship` output; neither
the provider nor the tool invents those explanations.

Enrichment uses the shared `CompanyProfileTool` result cache, with 10 distinct
non-target tickers per run, 3 concurrent lookups, and a 15-second timeout per
lookup by default. These limits are constructor options on `CompanyPeersTool`.
Candidate ordering is retained, duplicate symbols are fetched once, and failed
or excess candidates remain identity-only. Provider results and cached tool
results are not mutated by callers; tools return independent deep copies.
The timeout bounds awaiting the profile tool; it cannot forcibly stop an already
running synchronous yfinance request in its worker thread.

### Canonical evidence versus peer prompt projection

```text
FMP peer identities -> CompanyPeersTool -> CompanyProfileTool enrichment
  -> full CompanyPeersContext with nested AssetProfileContext
       -> tool cache / persisted Evidence (unchanged full profiles)
       -> CompanyPeerPromptProjection -> StockSnapshotPromptBuilder -> LLM
```

[`peer_projection.py`](../app/workflows/asset_snapshot/prompts/peer_projection.py)
defines an internal, immutable prompt-only `CompanyPeerPromptProjection` with
exactly `ticker`, `name`, `sector`, `industry`, and `business_summary`. Ticker is
optional to preserve the existing name-only peer contract. It is not a domain
schema and is never persisted as evidence. All peer entries and their order are
retained; there is no relevance ranking or competitive reasoning in Python.

Summary compression is deterministic and extractive:

- Normalize whitespace; missing or blank text becomes absent.
- Text within both `PEER_BUSINESS_SUMMARY_MAX_CHARS = 1_200` and
  `PEER_BUSINESS_SUMMARY_MAX_SENTENCES = 5` remains unchanged after normalization.
- Longer text retains up to five complete opening sentences within 1,200
  characters. The sentence cap also applies to text below the character budget.
  If the first sentence cannot fit,
  retain a word-boundary prefix plus `...`, including the ellipsis in the budget.
- Punctuation boundaries conservatively skip common company suffixes and dotted
  initials. This is not linguistic summarization; unusual abbreviations can still
  affect boundaries. A single oversized word yields only `...`, not a partial word.

The compact peer context omits peer exchange, currency, country, website,
timestamps, and repeated metadata. Discovery provider is identified separately
from profile provider. A shared profile provider is named once; mixed providers
are grouped with peer identities. Missing profiles remain identity-only with a
section-level evidence-limitation instruction. Canonical profile fields, target
profile rendering (including its existing 1,200-character summary cap), model
context configuration are unchanged by projection. Peer projection
does not modify feature instructions; static instruction distillation is a separate
change documented below.

The builder defaults to `compact`. Its `names_only` and `full` options support
eval ablation without changing retrieval, evidence, peer count, or graph logic.
`full` reproduces the previous rendering, including the existing 1,200-character
per-profile summary cap; it does not mean unbounded vendor text.

At DEBUG level, `snapshot_prompt.peer_context` reports peer count, character count,
and representation. Native model traces can expose Ollama token-usage metadata;
structured clients return only the validated model. Character counts cannot
establish that Ollama processed the entire original prompt.

Before static feature-prompt distillation, a reconstructed nine-peer AAPL example
using the earlier two-sentence/420-character projection had compact context of
3,565 characters
versus 12,046 previously (70.4% reduction); the total prompt fell from 33,518 to
25,037 characters (25.3%). These are size measurements, not proof of quality gains
or avoidance of context-window truncation. Opening-only extraction may omit
important later business segments; assess that tradeoff using the eval ablation.

### Peer interpretation

The provider's list is accepted as provider-reported peers. The prompt asks the
LLM to acknowledge each distinct identifiable peer in `peer_landscape`,
regardless of enrichment availability. Enrichment helps explain and qualify direct
competition, indirect competition, or broader comparability; it does not establish
eligibility for inclusion. The LLM assigns `peer_type`: `direct_competitor`,
`indirect_competitor`, `comparable`, or `unclear`. Provider evidence is the primary
anchor; high-confidence, widely established, persistent model knowledge can
supplement it even when profiles are present. It cannot override evidence or
introduce numerical, recent, obscure, or uncertain company-specific claims.

The LLM interprets target and compact peer profiles, optionally adds permitted stable
knowledge, classifies the relationship, and explains `relationship_area`,
`why_relevant`, combining the relationship and its economic significance.
Broad economic similarity without a
competitive mechanism supports `comparable`; unreliable support requires `unclear`.
Missing enrichment does not automatically prohibit stable-knowledge classification.
No supplier/customer/partner/complementor types exist. A reported peer is not
automatically a direct rival. `related_entities` must connect to the specific risk
mechanism, not merely duplicate the landscape.
This meaningful uncertainty is allowed; bare placeholders are not. Empty output
is appropriate when no identifiable peers are supplied. `data_scope` still
describes input availability, not explanation quality. Empty landscapes with
supplied peers produce a review warning; validation does not fabricate analysis
or silently rewrite the LLM's analytical output.

Normalized evidence JSON still includes the full nested peer profiles. SQLite's
single `001` migration is unchanged: output is stored as JSON, not field-aware SQL.
The output contract is intentionally breaking, with no old field aliases. Existing
legacy snapshot JSON is left untouched and does not deserialize as the new schema;
regenerate analyses rather than inventing classifications during migration.
New artifacts use `stock_snapshot_peer_landscape_v4`. See the
[peer-landscape contract](peer_landscape.md) for compatibility and eval details.

Provider responsibilities:

- call concrete vendors such as yfinance or FMP
- normalize raw vendor data into domain context schemas
- avoid exposing raw yfinance/FMP responses outside providers
- return `None` or empty contexts when no useful data is available

yfinance is the required free/default profile provider for stocks and also
normalizes selected optional signals from `.info`. FMP is
limited to profile fallback and peers when `FMP_ENABLED=true` and `FMP_API_KEY`
is set. It does not call premium ratios, growth, or income-statement endpoints
for Asset Snapshot. Static hardcoded peer and sector mappings are not production
data sources.

### Tool result caching

[`InMemoryTTLCache`](../app/workflows/asset_snapshot/tools/cache.py) is the only
application result-cache implementation. Each capability tool owns a cache with
a five-hour, non-sliding TTL measured from insertion:

- `CompanyProfileTool`: successful profiles, including profile fallback results.
- `CompanyPeersTool`: nonempty provider-reported peer lists after enrichment,
  including lists whose enrichment was only partially successful.
- `CompanyFundamentalsTool`: contexts containing at least one financial signal;
  a numeric zero is a valid signal.

Keys include capability, normalized ticker, and asset type. Fundamentals keys
also include the input profile's provider, because provider eligibility may
depend on that source. Empty results and failures are not cached. On access, an
expired entry is discarded and the tool calls its provider again. There is no
provider result cache that can serve stale data after this expiry. Profile and
fundamentals cache misses can therefore cause separate yfinance `.info` requests.
Vendor fallback remains inside tools, independent of caching.

Peer-list and profile TTLs are independent. Refreshing an expired peer list
fetches fresh discovery data; enrichment can reuse a still-valid profile-tool
entry. Nonempty peer lists with missing enrichment stay cached until their TTL
expires. Cached contexts retain original `fetched_at` values, and tools deep-copy
them on storage/return so consumers cannot modify shared evidence.

The `@cache` decorators in `app/composition/` reuse **objects**, not
vendor responses. They keep provider/tool instances alive across API requests
and must remain in place. Tool result caches are per-process, have lazy expiry,
and reset on restart; they are not persisted or shared between workers. Concurrent
misses are not coalesced. Tests can inject a cache with a custom TTL and clock.
The old provider-cache TTL environment settings have been removed.

### Frozen Asset Snapshot v1 data contract

Asset Snapshot v1 is business-model-first. The company profile is the only
core provider-grounded capability, with `business_summary` as its highest-value
field alongside name, sector, industry, and country.

- Optional enrichment: peers and yfinance revenue, revenue growth, operating
  margin, and normalized debt-to-equity ratio.
- Financial metadata when supplied: reporting currency, latest fiscal-year end,
  and most recent quarter.
- Outside the active v1 contract: gross margin, net margin, and return on equity.

Missing peers or financial signals never makes a snapshot fail or become
ungrounded. A usable company profile is sufficient for provider-grounded
generation. If no profile is available, the graph uses
`model_static_knowledge_fallback`.

Deterministic `data_scope` values describe meaningful coverage rather than
individual missing metrics: `profile_only`, `profile_with_peers`,
`profile_with_financial_signals`,
`profile_with_peers_and_financial_signals`, `fmp_profile_fallback`, or
`model_static_knowledge_fallback`.

## Prompting and validation

`BaseChatModelClient.generate()` accepts an optional `response_schema` while
retaining its string return contract for ordinary text generation. With a schema,
it returns an instance of that Pydantic model; overloads express this distinction
to the type checker. Only stock snapshot generation requests `StockAssetSnapshot`;
chat, ambiguous resolution, and the semantic judge retain text generation.

[`OllamaChatClient`](../app/llm/ollama_client.py) and
[`EvalOllamaClient`](../evals/common/judge_client.py) use the direct call:

```python
structured_model = model.with_structured_output(response_schema)
snapshot = await structured_model.ainvoke(prompt)
```

The installed ChatOllama defaults to `method="json_schema"` and `include_raw=False`.
For a Pydantic schema, it passes `model_json_schema()` as Ollama's response format
and validates the result through LangChain's Pydantic parser. The application does
not wrap raw responses, format validation feedback, or retry generation. Parser,
validation, and transport errors propagate to the existing controlled graph error
path; cancellation propagates normally. Provider-level schema enforcement does
not guarantee business-rule compliance or factual accuracy.

Successful Pydantic output is placed directly into `StockSnapshotState.validated_output`.
There is no separate raw-text or generated-snapshot field in graph state,
serialization round-trip, or repeated schema validation in the stock graph.
`validate_stock_snapshot_node`
finalizes the typed snapshot by copying trusted request/workflow-owned `asset`,
`asset_type`, and `data_scope` over generated metadata, without mutating the incoming
object or changing analytical fields. Missing peer tickers are restored only from
unambiguous supplied/enriched names via `stock/peer_identity.py`; unknown/ambiguous
matches remain unresolved and are logged. No fuzzy lookup or extra inference is used.
If workflow scope is absent, the generated scope is retained. The node checks
whether supplied peers were omitted and logs a
warning; it does not invent missing analysis, reject the result, or trigger a retry.
LangChain model traces retain original responses; optional output previews may
serialize the model only for logging. The API and persistence serialize the final
model at their existing boundaries. If generation fails, the graph
records a controlled error and the API follows its existing error handling.
Schema-valid but analytically weak output is not retried, including
an empty `peer_landscape` array allowed by the schema. Existing peer
warnings and eval grading remain responsible for that distinction.

`StockSnapshotPromptBuilder` builds the stock generation prompt from:

- base system prompt
- Asset Snapshot task prompt
- normalized provider context when available
- explicit fallback context when provider data is unavailable

The LLM is never given raw vendor JSON. It receives clean provider context
blocks for company profile, peer context, and optional financial
fundamentals. The prompt explicitly makes the business model primary and uses
financial values only as quantitative evidence for interpreting scale, growth
or maturity, operating economics, leverage, and financing sensitivity.

Asset Snapshot fundamentals are not a valuation context. They must not estimate
fair value, classify a stock as cheap or expensive, or turn high growth, high
margin, or high leverage into automatic bullish/bearish conclusions. Market
capitalization and valuation multiples belong outside this Snapshot contract.

The domain field `debt_to_equity_ratio` is always an actual multiple: `2.0`
means debt is approximately 2x shareholders' equity. Vendor adapters own any
semantic conversion. In particular, the yfinance adapter normalizes Yahoo
`debtToEquity=200` to `debt_to_equity_ratio=2.0`; tools, workflows, and prompts
never handle Yahoo's percentage-style representation.

`CompanyFundamentalsContext` intentionally has no global period type. Provider
metrics can have mixed temporal semantics: revenue may be trailing, leverage
may be point-in-time, and growth may use a provider-specific comparison period.
Fiscal-year-end and most-recent-quarter dates are preserved as provider metadata
without claiming that every metric belongs to either date.

Final output must validate against `StockAssetSnapshot`.

## Research artifact persistence

SQLite is used because Spider-AI is currently a local-first, single-user
application. It provides durable indexed local reads without another service,
and keeps the initial artifact lineage relational and inspectable. SQLAlchemy
uses the async `sqlite+aiosqlite` driver.

The FastAPI lifespan initializes the database at `SPIDER_AI_DB_PATH`, defaulting
to `<project-root>/data/spider-ai.db`. `Database.initialize()` applies the
readable SQL scripts in `app/infrastructure/db/migrations/`; the persistence
service also calls it defensively when used outside FastAPI startup.

Thesis filing storage uses migration `002` in the same database for versioned
SEC documents, chunks, corpus membership, and index readiness. Original HTML
bytes live under `SPIDER_AI_SEC_FILINGS_PATH`; Chroma vectors live under
`SPIDER_AI_CHROMA_PATH`. The storage service checks both stores before publishing
a ready corpus. These adapters are not yet connected to the Thesis graph.

```mermaid
erDiagram
    ASSET_TYPE ||--o{ ASSET : categorizes
    ASSET ||--o{ RESEARCH_ARTIFACT : owns
    ASSET ||--o{ EVIDENCE : owns
    RESEARCH_ARTIFACT ||--o| SNAPSHOT_RESEARCH_ARTIFACT : specializes
    EVIDENCE ||--o| SNAPSHOT_RESEARCH_ARTIFACT : grounds

    ASSET_TYPE {
        int id PK
        string name UK
        string description
    }
    ASSET {
        int id PK
        int asset_type_id FK
        string name
        datetime added_at
    }
    RESEARCH_ARTIFACT {
        int id PK
        int asset_id FK
        datetime created_at
        datetime data_as_of
        string model
        string prompt_version
    }
    EVIDENCE {
        int id PK
        int asset_id FK
        text context_json
        datetime created_at
    }
    SNAPSHOT_RESEARCH_ARTIFACT {
        int research_artifact_id PK
        int evidence_id FK
        text output_json
    }
```

`AssetSnapshotEvidence` stores only normalized Spider-AI contexts and their nested
provider provenance. It does not store raw yfinance/FMP payloads or the rendered
LLM prompt. Restored snapshot JSON is validated back into
`StockAssetSnapshot`; restored evidence is validated back into
`AssetSnapshotEvidence`.

`SnapshotArtifactPersistenceService` owns one transaction:

```text
get/create AssetType
  -> get/create Asset by (asset_type_id, name)
  -> create Evidence
  -> create ResearchArtifact
  -> create SnapshotResearchArtifact
  -> commit
```

Any failure rolls back the entire aggregate. The snapshot is persisted in
`output_json`, and frozen normalized provider evidence remains separate in
`Evidence.context_json`. The public API returns `StockAssetSnapshot`.

Foreign keys use conservative `ON DELETE RESTRICT` behavior. Assets, evidence,
and parent artifacts cannot be removed while history refers to them; no delete
DAO is exposed. `evidence_id` is unique in the snapshot subtype, enforcing the
current one-evidence-bundle-per-research-step model.

Runtime connections enable `foreign_keys`, WAL journal mode, and a 5-second
busy timeout. Composite indexes support latest research/evidence lookups by
asset and creation time. The schema intentionally has no `artifact_type`
column, Claim table, M:N evidence table, or Thesis/Debate subtype yet.

## Asset Snapshot evaluation architecture

`evals/asset_snapshot/` is an offline product-evaluation layer, not a production
workflow branch. It assembles the real `AssetSnapshotRouterGraph` and
`StockSnapshotSubgraph` with frozen provider implementations injected through
the existing capability tools:

```mermaid
flowchart LR
    Case["Versioned JSONL case"] --> Frozen["Frozen normalized providers"]
    Frozen --> Tools["Production capability tools"]
    Tools --> Stock["Production StockSnapshotSubgraph"]
    Stock --> Router["Production AssetSnapshotRouterGraph"]
    Router --> Output["StockAssetSnapshot"]
    Output --> Deterministic["Deterministic graders"]
    Output --> Judge["Independent LLM judges"]
    Deterministic --> Report["JSON and Markdown report"]
    Judge --> Report
```

The harness cannot use yfinance or FMP: cases provide normalized
`AssetProfileContext`, `CompanyPeersContext`, and
`CompanyFundamentalsContext` fixtures. This freezes the grounding input while
preserving production orchestration, generation, and validation behavior.

The v1 dataset is synthetic and not ground truth. Every generated case starts as
`pending_manual_review`; default execution selects only `approved` cases.
Running pending cases requires `--include-pending`, marks the report as
unreviewed, and must not be used as a regression baseline. Deterministic graders
cover schema, safety, required content, data scope, supplied numeric facts, and
closed-set peer identities and valid risk references. Independent LLM judges score semantic
qualities such as business-model correctness, risk mechanisms, grounding, and
company specificity without access to current market knowledge.

### Static feature-prompt distillation and A/B evaluation

The earlier static distillation reduced 18,708 to 11,213 characters (40.1%). That
measurement is historical: both verbose and compact templates now implement the
new peer-landscape schema and secondary stable-knowledge policy. The
[compression audit](asset_snapshot_prompt_compression.md) distinguishes the revisions;
fewer characters do not prove equivalent behavior.

Production `StockSnapshotPromptBuilder` defaults to the distilled template and
accepts an injected `feature_prompt`. Only evals use that injection to compare the
verbose reference against the compact template under the same current contract.
The previous exact prompt can be recovered from Git history. There is no runtime
compression, production prompt selector, extra generation call, or graph branch.
Providers, peer projection, `num_ctx`, caching, and persistence stay unchanged.
The persisted `prompt_version` is `stock_snapshot_peer_landscape_v4`; A/B reports
additionally record exact prompt hashes.

`PromptComparisonEvaluator` composes two existing frozen evaluators with identical
fixtures, peer mode and model clients. It records static/dynamic sizes and refuses
pairwise judging when dynamic context hashes differ. Existing graders score both
outputs. `PairwiseSnapshotJudge` then compares A/B and B/A against frozen evidence,
without revealing prompt variants, requiring verifiable quotes from each candidate.
Agreement maps to original/compressed/tie; order disagreement and execution failures
remain separate. JSON/Markdown reports retain both complete outputs and per-case
metrics. See the [eval guide](../evals/README.md#original-vs-compressed-prompt-evaluation).

## Docker / Runtime

- `docker-compose.yml` defines two services:
    - `api` (built from the repo) — container_name `spider-ai`, exposes `8000:8000`, uses `.env` via `env_file`, bind-mounts the repository `data/` directory for SQLite persistence, and depends on `ollama`.
    - `ollama` — image `ollama/ollama:latest`, exposes `11434:11434`, stores models in a Docker volume `ollama-data`.

- `Dockerfile` (API image) key points:
    - Base: `python:3.12-slim`.
    - Copies `uv`/`uvx` wrappers from `ghcr.io/astral-sh/uv` into `/usr/local/bin/`.
    - Copies `pyproject.toml` and `uv.lock`, then runs `uv sync --no-dev` which creates a `.venv` inside `/app` and installs pinned dependencies there.
    - Adds `ENV PATH="/app/.venv/bin:$PATH"` so installed console scripts (e.g. `uvicorn`) are available at runtime.
    - Command: `uvicorn app.main:app --host 0.0.0.0 --port 8000`.

## Dependency / lockfile

- This project uses the `uv` tool (Astral) for deterministic installs. The repo contains `pyproject.toml` and `uv.lock`.
- Build flow (image): `COPY pyproject.toml uv.lock .` then `RUN uv sync --no-dev` -> installs into `.venv`.

## Ollama / model management

- The `ollama` service runs a local model server. The API uses `langchain-ollama` and `ollama` client libraries to stream chat completions to the model.
- By default the project expects a model configured in `.env` via `OLLAMA_CHAT_MODEL` (example `llama3.1:8b`). If the model is not present the API will return an error like `model 'llama3.1:8b' not found (status code: 404)`.

To list available models inside the running `ollama` container:

```bash
docker compose exec ollama ollama list
```

To pull a model into the `ollama` service (can be large/slow):

```bash
docker compose exec ollama ollama pull llama3.1:8b
```

## Environment / configuration

Key environment variables (in `.env`):

- `APP_NAME`, `APP_ENV`, `APP_DEBUG`
- `APP_PRETTY_LOGS` — enables Rich-powered terminal logs.
- `APP_LOG_FLOW_STEPS` — logs workflow breadcrumbs such as resolver,
  company_profile, company_peers, fundamentals, LLM, and validation steps.
- `APP_LOG_LLM_PROMPTS`, `APP_LOG_LLM_OUTPUTS` — opt-in prompt/output preview
  logging. Keep disabled when payloads may contain sensitive input.
- `APP_LOG_PREVIEW_CHARS` — max preview length for prompt/output logs.
- `OLLAMA_BASE_URL` — base URL used by the API to reach Ollama. When running via Docker Compose set this to `http://ollama:11434` so the `api` container reaches the `ollama` container on the compose network (using `http://localhost:11434` from inside `api` will not reach the `ollama` container).
- `OLLAMA_CHAT_MODEL` — model name expected by the code (e.g. `llama3.1:8b`).
- `OLLAMA_TEMPERATURE` — sampling temperature.
- `FMP_ENABLED` — enables optional FMP provider calls.
- `FMP_API_KEY` — API key for Financial Modeling Prep.
- `FMP_BASE_URL` — FMP API base URL.
- `API_V1_PREFIX` — currently `/api/v1`.
- `SPIDER_AI_DB_PATH` — local SQLite file path; defaults to
  `<project-root>/data/spider-ai.db`.

## Local development & common commands

- Generate/update the lockfile locally (requires the `uv` image/tool):

```bash
# run from repo root (host)
docker run --rm -v "${PWD}:/work" -w /work ghcr.io/astral-sh/uv:latest uv lock
```

- Build and run with docker-compose:

```bash
docker compose up --build
```

- Pull/load an Ollama model (if API reports model not found):

```bash
docker compose exec ollama ollama pull <model-name>
```

- Test endpoints (host):

```bash
curl http://localhost:8000/api/v1/health

curl -X POST http://localhost:8000/api/v1/asset/snapshot \
    -H "Content-Type: application/json" \
    -d '{"asset":"NVDA","asset_type":"stock"}'

curl -X POST http://localhost:8000/api/v1/chat \
    -H "Content-Type: application/json" \
    -d '{"message":"Hello","asset":null}'
```

## Tests

Run the normal test suite:

```bash
uv run pytest
```

The test suite disables LangSmith tracing through `tests/conftest.py` so unit
tests do not emit traces or require network access.

Live resolver accuracy tests are opt-in. They call the configured Ollama server
and skip when Ollama or the configured model is unavailable:

```bash
RUN_LIVE_LLM_RESOLVER_TESTS=true uv run pytest tests/asset_snapshot/test_resolver_live.py -m live_llm -vv
```

## Troubleshooting notes

- 404 responses when calling `/chat` are usually due to missing the `/api/v1` prefix or using `GET` instead of `POST`.
- `uvicorn: executable file not found` at container start usually meant the virtualenv's `bin` directory was not on `PATH`; the `Dockerfile` ensures `/app/.venv/bin` is included in `PATH`.
- `All connection attempts failed` / `httpx.ConnectError` indicates the API cannot reach the configured `OLLAMA_BASE_URL`; ensure the env var points at the compose service hostname `ollama` when using Docker Compose.
- `model '<name>' not found (404)` means the Ollama service is running but the requested model is not loaded — pull it into the `ollama` container using `ollama pull`.
- Asset resolver outputs can be imperfect because the resolver is an LLM
  pre-check. The workflow keeps provider/tool calls mandatory and validates
  resolver output before using it.

## File layout (quick)

- `app/main.py` — application factory and entrypoint
- `app/api/v1/router.py` — API router mounting
- `app/cli/*.py` — terminal interface (`python -m app.cli`; `scripts/spider-ai` from any folder)
- `app/api/v1/endpoints/*.py` — endpoints (health, chat, asset snapshot)
- `app/workflows/asset_snapshot/router/*.py` — top-level Asset Snapshot router graph
- `app/workflows/asset_snapshot/stock/*.py` — implemented stock snapshot subgraph
- `app/workflows/asset_snapshot/runner.py` — router graph runner
- `app/workflows/asset_snapshot/*.py` — package-level Asset Snapshot helpers such as the resolver
- `app/composition/*.py` — builds the services, one module per feature
- `app/filings/*.py` — SEC filing indexing and search
- `app/grounding/*.py` — structured generation and number checks
- `app/llm/*.py` — LLM client adapters (Ollama client)
- `app/market_data/*.py` — yfinance/FMP providers and normalization
- `app/workflows/asset_snapshot/tools/*.py` — workflow-facing Asset Snapshot tools
- `tests/asset_snapshot/test_resolver_live.py` — opt-in live LLM resolver tests
- `pyproject.toml`, `uv.lock` — dependency declaration and lockfile
- `Dockerfile`, `docker-compose.yml` — container build & orchestration

---
