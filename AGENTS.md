# Spider-AI

## Product and scope

Spider-AI is a local-first asset market research copilot. Snapshot explains business structure, peers, drivers, and risks; Thesis compares the company with what the market expects (stances against analyst consensus), with catalysts, risks, and invalidation signals. Users provide asset name/type; research assumptions belong to the workflow.

Current status:

- **Asset Snapshot**: implemented for `stock` only; other asset types must raise the explicit unsupported-type error.
- **Chat**: `ChatService` sends a question with a US ticker to the SEC analyst and returns its cited answer; without one, or when the SEC does not list the ticker, it calls the LLM directly, with no sources.
- **Thesis**: `POST /api/v1/asset/thesis` runs the full `AssetThesisGraph` (stock only) and returns a validated `StockAssetThesis`; a run takes minutes on local Ollama. Stages: data preparation (`app/workflows/asset_thesis/data_preparation/`, including the multi-view expectations baseline in `expectations.py`), T1 overview (`overview/`), T2 market expectations (`consensus/`: consensus figures in code, guidance extraction), T3 catalysts ∥ T4 risks (`catalysts/`, `risks/`), the code consistency check, code consensus freshness and position metrics (`consensus/freshness.py`, `position.py`), T5 stances (one call per consensus figure, weighed against computed signals) and synthesis with code checks (`synthesis/`, `consensus/signals.py`, `consensus/stances.py`), and T6 assembly (`assembly.py`). The graph's `persist_thesis` node saves each validated thesis (`thesis_research_artifact`, migration 005). No checkpointer yet. Build order and notes: `docs/thesis_implementation_plan.md`.
- **Economic thesis** (`app/workflows/asset_thesis/economic/`, contract `app/domain/schemas/economic_thesis.py`): the six-section replacement for the stance thesis, without a forecast or a stance: the business and its type, what is changing, catalysts, management's plans and the risks to them, open questions, and what to watch. Code writes every figure as a numbered sentence (`F1`: `sheet.py`, `trends.py`, `letter.py`), the stock label (`label.py`), conflicts between figures, and the watch levels and test thresholds (`watch.py`); passages are `E1`. The model fills one section per call (`sections.py`, rules as the system message), picks a code-written threshold for each open question (code words both outcomes), and `checks.py` verifies each fact's numbers, periods, and dates against its references and each reading's against the facts its own item cites, with one retry; an unsupported item is dropped alone. Code also writes cash sources and uses and a leadership timeline, which cash and leadership readings must cite. Sampling per model family comes from `OLLAMA_SAMPLING`, and the reasoning level from `OLLAMA_REASONING_LEVELS` (gpt-oss: medium). US companies with a 10-K only; banks, insurers, and foreign filers are refused. Not wired to a route or saved yet: run it with `python -m evals.economic.run`. A prototype, `ChainThesisGraph` (`chain_graph.py`, `chains.py`, contract `economic_chains.py`), keeps the sources and figures but has the model write no forecast and no numbers of its own: it names the company's bets, joins references into cause-and-effect chains whose links a separate checking call marks supported, inferred, or contradicted (special costs only the results letter names are read first, `special_costs.py`), and lists the disclosures that would confirm or break them; `ECONOMIC_CHAIN_MODE` is `split` (one call per topic) or `single`.
- **Thesis SEC-filing RAG** (`app/filings/`): storage, explicit-document ingestion, retrieval, context packing, generation, and the isolated `SecFilingRagGraph` work and are tested, but are not wired into routes or the analysis subgraphs. `SecFilingCorpusSelector` selects a run's filings and indexes them through `ingest_documents`.
- **SEC analyst** (`app/workflows/sec_analyst/`): answers a question about one company from its filings; behind chat when `asset` is a US ticker. Fixed steps, no graph: `CompanyFilingsReader` finds and indexes the current filings, `SecAnalystSearch` sorts the question by kind and rewords it with a small model (`SEC_ANALYST_REWORD_MODEL`; an opinion question also searches a fixed list of topics, `topics.py`, and gets an answer that weighs candidates, `evals.sec_analyst.judgement`; a share price forecast is declined), searches every wording, merges by rank, leaves out passages without content and copies (`passage_filter.py`), reranks to 20 passages, adds the table a found paragraph discusses, puts back a table's lost title and unit, and writes each table number beside its column heading (`rag/table_labels.py`, text for the model only; users see the filing's text), `SecAnswerWriter` makes one model call (`SEC_ANALYST_ANSWER_MODEL`) and one retry, `checks.py` drops any fact whose figures its cited passages do not support, or print only for a quarter when the fact names a year (`table_figures.py` reads unsigned percentage columns and works out a row's change, as an amount or a percentage; `citations.py` first adds the passage that prints a right figure when the fact cites another), and `table_check.py` any whose figure stands in another row or period of a labelled table. `figure_reader.py` has the answer model read each figure's cited passage once more and report a figure given to another subject, measure or period (`SEC_ANALYST_CHECK_FIGURES`, measured with `evals.sec_analyst.figures`). `links.py` makes each source link open the filing at the cited passage (a text fragment, checked against the stored filing). Press-release passages are indexed with a model-written context (`rag/contextualizer.py`); that text is for search only, never evidence. Measured with `python -m evals.sec_analyst.run --reword` (search) and `evals.sec_analyst.passages` then `evals.sec_analyst.answers` (answers); `evals.sec_analyst.grade` has a second model (`EVAL_SEC_JUDGE_MODEL`) grade saved answers; `evals.sec_analyst.report` writes the one page every eval ends in (results, runtime, models, tokens, findings); `evals.sec_analyst.rewording` compares rewording models; `evals.sec_analyst.table_labels` checks table labels against the filings' period tags. Test sets stay separate (`--set v1|v2|financebench|secque`); `evals.sec_analyst.public` builds and indexes the two public ones. Never use `--holdout` while tuning.
- **Terminal interface** (`app/cli/`): a Textual chat with `/snapshot` and `/sec`, in process over the services from `app/composition/terminal.py`. Black, white and grays only. Long steps name themselves with `report_step` (`app/core/progress.py`). It logs to `data/cli.log`; never print from code it runs.

## Commands

Python ≥3.12 via `uv`. Copy `.env.example` to `.env`; model calls need local Ollama.

```bash
uv sync                                  # add --group eval for Thesis RAG evals
uv run uvicorn app.main:app --reload     # http://localhost:8000/docs
make cli                                 # terminal chat, without the API
make install-cli                         # once; then `spider-ai` anywhere
make lint | make lint-fix | make format | make format-check
make test                                # uv run pytest
uv run pytest tests/asset_snapshot/test_nodes.py::test_name -vv
RUN_LIVE_LLM_RESOLVER_TESTS=true uv run pytest tests/asset_snapshot/test_resolver_live.py -m live_llm -vv
```

- Ruff: line length 88, rules `E,F,I,UP`; pre-commit runs ruff and ruff-format. pytest uses `asyncio_mode = "auto"`, and `tests/conftest.py` uses a temp SQLite DB with LangSmith disabled.
- Tests mirror the packages: `tests/<workflow>/`, `tests/filings/`, `tests/cli/`, `tests/evals/`. Some `*_cli.py` files in `tests/filings/` and `tests/thesis/rag/` are also developer CLIs (`python -m tests.filings.<name> --fixture MA ...`); see `docs/filing_search.md`.
- Evals are never run by pytest and need judge models in `.env`: `python -m evals.asset_snapshot.run [--validate-only|--deterministic-only|--case ID]`, `python -m evals.thesis_rag.prepare`, then `python -m evals.thesis_rag.run_all --all [--mode retrieval|end_to_end]`. Only `approved` cases run by default. Thesis v1 evals (frozen inputs, E1 behaviour, E2 judge): `python -m evals.thesis.freeze|run|judge|calibrate`; see `evals/thesis/README.md`. Economic thesis: `python -m evals.economic.run --run-id ID [--relay] TICKERS` writes readable theses to `evals/reports/economic/ID/`; `--relay` hands the production prompts to another model through files, `--chains single|split` runs the chain prototype, and `evals/economic/judge_rubric.md` (`judge_rubric_chains.md` for chains) is the scoring guide.

## Architecture

Use vertical feature packages with shared infrastructure. HTTP endpoints call services, services invoke graph runners, and runners expose typed results. Graph routers have subgraphs; their nodes coordinate capability tools and LLM generation. The graph's final node saves the validated output and evidence through an injected writer (`persist_snapshot`, `persist_thesis`); the service runs the graph, refuses a result without a saved artifact ID, and owns user-facing errors. Chat calls the SEC analyst or the LLM through its service, without a graph.

| Location | Responsibility |
| --- | --- |
| `app/api/v1/` | Routes, HTTP contracts, exception-to-status mapping. |
| `app/composition/` | Composition root, one module per feature: construct and inject services, graphs, tools, providers, and persistence. `terminal.py` is the one the terminal interface loads. |
| `app/cli/` | Terminal interface: commands, screen, result layout, and its link to the services. |
| `app/workflows/<feature>/` | Everything one workflow owns: `service.py`, runner, graphs, state, nodes, `prompts/`, `schemas.py`, and `persistence.py`. Snapshot separates `router/` from `stock/`. |
| `app/workflows/asset_snapshot/tools/` | Capability interfaces for nodes; provider fallback, enrichment, and normalized-result caching. |
| `app/filings/` | SEC filing search, shared by workflows: ports (`capabilities.py`), parsing, splitting, indexing, storage adapters, retrieval, reranking, and context packing. |
| `app/grounding/` | Shared checks on model output: structured generation with one repair (`generation.py`) and number checks (`numeric_check.py`). |
| `app/market_data/` | Provider protocols, vendor I/O, and normalization into domain contexts. |
| `app/domain/schemas/` | Pydantic contracts used by several packages, such as normalized provider contexts. A type only one workflow uses belongs in that workflow. |
| `app/llm/` | Model-client abstraction/adapters, token counting, and call tracing. |
| `app/infrastructure/db/` | Async SQLAlchemy/SQLite, ORM models, focused DAOs, and numbered SQL migrations. |
| `app/core/` | Settings, logging, and shared exceptions. |
| `evals/` | Local eval harnesses, one folder per feature, with the judge client and settings in `common/`; they import `app`, and production code never imports `evals` or branches on evaluation mode. |

- Imports go one way: `api`/`cli` → `composition` → `workflows` → `infrastructure` → `filings`/`grounding` → `llm`/`market_data` → `core` → `domain`. Workflows do not import each other, except chat on the SEC analyst. `make lint` checks this (`[tool.importlinter]` in `pyproject.toml`); move shared code down a layer instead of adding an exception.
- Follow existing naming and constructor injection. Nodes depend on capabilities; vendor selection belongs in tools/providers. Avoid vendor clients or SQL in endpoints and graph nodes.
- Keep graph wiring separate from node behavior. Keep router state minimal and feature-specific context inside subgraphs.
- Reuse `BaseChatModelClient` and prompt builders. Structured generation returns Pydantic objects; avoid unnecessary JSON round-trips. Snapshot uses one `with_structured_output` call with no retry/repair loop.
- Preserve shared tool lifetimes and tool-owned caches; do not add duplicate provider caches. Tool caches outlive requests only because `app/composition/` builds tools as `@cache` singletons. Keep blocking vendor, Chroma, and filesystem calls off the async event loop.
- Thesis RAG storage is split: raw SEC bytes on disk, metadata and chunk text in SQLite, vectors in Chroma per corpus/index version. Writes are idempotent; a corpus is ready only after its full vector set is verified.
- Put runtime tuning (including RAG splitter, embedding, retrieval, and token limits) in `app/core/config.py` and `.env.example`, then inject it at composition roots. Avoid hidden tuning defaults in feature constructors or CLIs; validate related limits and bump versions (index, parser, splitter, ranking) when processing changes.
- Put config values of LLM/embedding/tokenizer/integration services in `.env` under their own comment-separated category; never hardcode them in code.
- Migrations run on startup; add a new numbered SQL file rather than editing an applied one.

## Contracts and evidence

- Preserve normalized units, periods, provenance, and `data_scope`. Distinguish source facts, analytical inferences, and missing-data fallback. Financial calculations belong in code.
- Keep request/workflow-owned metadata authoritative. Preserve explicit unsupported-type errors and documented optional-data fallbacks.

## Working rules

Read `docs/architecture.md` for boundaries and `docs/product definition.md` for product intent. Feature docs: `docs/peer_landscape.md`, `docs/thesis_mode_v1.md`, `docs/thesis_langgraph_workflow.md` (Thesis graph), `docs/thesis_implementation_plan.md` (phased Thesis build plan), `docs/thesis_valuation_explained.md` (beginner guide to the parked v2 DCF valuation), `docs/thesis_v1_replan.md` (local only, gitignored; current v1 direction: multi-view expectations and evals; supersedes the DCF for v1; the DCF backtest is parked on branch `feature/v2-valuation`), `docs/filing_search.md` (RAG implementation and CLIs), `evals/README.md`. Treat implementation as evidence of current behavior and plans as intended work.

Complete the requested scope; reuse existing paths before introducing abstractions. Update affected docs/contracts and report changes, checks actually run, and remaining gaps. Keep this file focused on repository-wide rules; detailed feature plans belong in their own documents.
After an implementation finished provide a clear design overview to a user so it's easy to understand what was done and why.
