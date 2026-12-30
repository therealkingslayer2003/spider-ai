# Thesis SEC filings RAG skeleton

## Isolated LangGraph workflow (stage 5)

`SecFilingRagGraph` in `app/workflows/asset_thesis/rag/graph.py` compiles a
four-node workflow: `prepare_corpus` → `retrieve` → `build_context` →
`generate`. Each node delegates to the existing independent service. The caller
provides a fixed asset, issuer, research ID, `as_of`, document-version selection,
question, result limit, and analytical task. Document HTML must already be in
the raw store with matching SQL metadata; the graph reads it by version instead
of checkpointing large HTML bytes. Chunk text remains in SQL and vectors in
Chroma. Stage outputs are serialized as plain dictionaries for LangGraph
checkpoints and validated back into Pydantic contracts at the next node.

The isolated graph is intentionally sequential. It has no reducers or branch
join; the parent Thesis graph's analytical branches belong to the later
integration stage. No application dependency or HTTP route invokes this graph
yet. To resume a failed stage, construct it with a LangGraph checkpointer, call
`ainvoke(initial_state, config={"configurable": {"thread_id": run_id}})`, then
call `ainvoke(None, config=same_config)` after the failure is resolved. A
completed preparation checkpoint prevents generation retries from repeating
document embedding or vector writes. The compiled graph tests use a frozen
answer provider and embedding response with isolated SQLite, raw-file, and
Chroma stores; they verify source references, state transitions, and resume.

The SEC filing RAG boundary supports storage, explicit-document ingestion,
retrieval, and fixed-evidence analytical generation. The Thesis analysis
subgraphs use retrieval and packing through `SectionRetriever`; the isolated
`SecFilingRagGraph` is not part of the Thesis endpoint.

`app/filings/schemas.py` holds filing-document, parsed-block, chunk,
corpus-manifest, and retrieved-evidence contracts. One accession may contain a
primary HTML document and multiple exhibit documents, each with its own ID,
filename, source URL, and content version. `published_at` records when the
document became available; `report_period_end` is separate and optional. A
corpus manifest selects document versions and is reusable across research runs
(see "Corpus reuse across research runs" below). Its `as_of` is the corpus's own
knowledge time, the latest `published_at` among its documents, not the cutoff
of the run that first built it. A retrieved evidence bundle references the selected corpus and
index together through `FilingCorpusVersion`. An in-memory manifest may lack an
index version while planning, but persistence requires the version and a corpus
ID computed from it. That ID remains unchanged through indexing and readiness;
a different index version creates a new corpus ID. Evidence excerpts carry the
source locator needed for citations. Vector matches retain Chroma's distance
unchanged, with lower values representing closer matches.

`app/filings/capabilities.py` defines the ports for parsing,
splitting, embeddings, raw-file storage, SQL metadata, and vector indexing.
`services.py` exposes independent ingestion and retrieval entry points for
future CLI commands, tests, and graph nodes. `ingest_documents` accepts
an explicit document selection. `SecFilingCorpusSelector`
(`corpus_selector.py`) chooses a Thesis run's documents (latest 10-K, the later
10-Q, 8-Ks with HTML exhibits from the last 90 days) through `SecEdgarClient` and
indexes them with `ingest_documents`; Thesis data preparation calls it. Company
Facts and market data are prepared separately by the data preparation tools.

Storage is now implemented. `FileRawFilingStore` preserves the SEC document
bytes under a SHA-256-derived path and checks the hash on read. Stable keys
include CIK, accession, and filename for document identity; chunks additionally
include their document version, parser/splitter versions, position, locator, and
text. A corpus key includes the asset, issuer, selected document versions, and an
index version chosen before the manifest is stored; it excludes the research
`as_of`. `SecEdgarClient.document()` returns the response bytes unchanged
except for one tag: SEC's edge network appends a bot-management
`<script type="text/javascript" src="/…"></script>` directly before `</body>`,
and its path rotates between responses. EDGAR filings cannot contain active
content, so `strip_sec_edge_script` removes that tag only when it is the last
element before the final `</body>` (exhibits may end with an EDGAR
`</TEXT></DOCUMENT>` trailer). Without this, an unchanged filing gets a new
`content_sha256`, new chunk and corpus IDs, and is re-embedded on every fetch.
Eval sources and test fixtures are read from saved files with pinned hashes and
keep the tag.

`SqlFilingMetadataRepository` stores document versions, reusable chunks, corpus
membership, and the exact indexed chunk set in migration `002`. It rejects
conflicting writes, cross-issuer corpus members, and a manifest whose `as_of` is
not exactly the latest publication time of its stored documents.
Migration `003` backfills chunk plaintext and text-only `token_count` into
first-class `filing_chunk` columns for direct SQL access. The remaining chunk
metadata stays in `chunk_json`; new writes do not duplicate those two fields
there, and reads reconstruct the validated `FilingChunk` from both sources.
`ChromaFilingVectorIndex` stores caller-supplied embeddings in a persistent
collection per corpus/index version. `FilingCorpusStorageService` writes raw
documents and SQL metadata, then vectors, verifies the complete vector set,
and finally marks the corpus ready in SQL. Failed writes leave it indexing, so
the same inputs can be retried safely; conflicting vectors under the same
version are rejected. A ready corpus is exposed through the
storage service only while its complete vector set is present. Blocking Chroma
and filesystem operations run off the async event loop.

The storage paths are configurable with `SPIDER_AI_SEC_FILINGS_PATH` and
`SPIDER_AI_CHROMA_PATH`; the existing `SPIDER_AI_DB_PATH` holds the SQL records.
These adapters are independently callable and are not wired into the Thesis
graph.

Stage 3 adds `SecHtmlFilingParser`, `SecFilingChunkSplitter`, and
`OllamaFilingEmbeddingGenerator`. The parser walks visible Inline XBRL HTML in
order, retains Part/Item/subsection headings, and serializes tables with their
period and unit rows. Blocks and chunks carry source locators; the SEC document
bytes remain in the raw store. The splitter groups paragraphs and
sentences within sections, splits long table rows, repeats table headers, and
applies bounded overlap. Its configuration changes the splitter version.
`sec-structure-v5` adds one fallback: when a table's repeated header and group
context cannot fit a chunk with even one row fragment, the table is split as
prose in row order, keeping row locators. Filings use such tables for page
layout (MA's FY2025 10-K lays out an Item 1 section this way, with a
1,290-character prose cell as the "header"). Every document v4 could split
produces identical chunk text, positions, and locators under v5; only the
version, and therefore chunk, index, and corpus IDs, changed. The reviewed eval
chunk maps were translated to the v5 index by recomputing IDs for those
unchanged chunks (see `evals/datasets/thesis_rag_chunk_maps/README.md`).
`FilingChunk.token_count` and overlap use text-only counts from the pinned
Nomic v1.5 BERT tokenizer. The splitter and embedding adapter share one local
counter. With the Nomic embedding model, inputs use its `search_document:` and
`search_query:` prefixes exactly once; embedding limits include the complete
formatted text and BERT `[CLS]`/`[SEP]` tokens. Character limits also apply to
the complete embedding input. Tokenizer and Ollama truncation are disabled, so
oversized inputs fail explicitly. The splitter version includes the tokenizer
identity, pinned revision, counting rules, and chunk/embedding bounds. The
embedding version also changed because indexed vectors now use task prefixes.
Ready corpora are reused before parsing or embedding again; failed
embedding/indexing can be retried under the same key.

### Contextual retrieval

Follows [Anthropic's contextual retrieval](https://www.anthropic.com/research/contextual-retrieval):
a passage is indexed with a short text that says where it comes from.
`FilingChunkContextualizer` (`contextualizer.py`) writes it for exhibit passages that
have no heading, which are press releases and investor letters. Code writes the
company, form and date; `THESIS_RAG_CONTEXT_MODEL` adds one sentence. Everything else
already carries its section names.

- The context is part of both the vector and the keyword search. It lives in
  `FilingChunk.context` and `FilingEvidenceExcerpt.context`, never in `text`, because a
  model wrote it: do not quote or cite it.
- Contexts are saved per passage and version in `filing_chunk_context` (migration 007)
  as they are written, so an interrupted run resumes. The version is part of the index
  version, so changing the prompt or model builds a new index.
- Cost: about 1.5 seconds per passage once, 26 to 81 passages for the test companies.
- Differences from the article: it writes a context for every passage with the whole
  filing in the prompt. A 10-K does not fit a local model's window and would take over
  half an hour per company, so the model sees the start of the document and the
  neighbouring passages. Adding only the filing facts to every passage did not help.

### Embedding model

The default is Voyage's open-weight
[`voyage-4-nano`](https://huggingface.co/MongoDB/voyage-4-nano-GGUF) (Apache 2.0), run in
Ollama 0.40.7 or newer. Voyage's larger models and Gemini embeddings are paid or
online services. Install it once:

```sh
ollama pull hf.co/MongoDB/voyage-4-nano-GGUF:Q8_0
ollama cp hf.co/MongoDB/voyage-4-nano-GGUF:Q8_0 voyage-4-nano:q8_0
```

If the pull fails with "no Location header", download `voyage-4-nano-Q8_0.gguf` from
that page (SHA-256 `c6ed6cc898d50ae1a4492809affadc6c0d023f8ac05c07a37abe20c563152560`)
and run `ollama create voyage-4-nano:q8_0 -f Modelfile` with `FROM ./voyage-4-nano-Q8_0.gguf`.

`build_filing_embeddings` picks the prompts and options from the model name;
`nomic-embed-text` still works. Passage sizes keep using the Nomic tokenizer below, so
changing the embedding model does not re-cut the filings.

### SEC analyst search

`SecAnalystSearch` (`app/workflows/sec_analyst/search.py`) runs fixed steps: reword the
question, search every wording, merge by rank, rerank, keep `SEC_ANALYST_TOP_K` (20)
passages. The reranker is
[`gte-reranker-modernbert-base`](https://huggingface.co/Alibaba-NLP/gte-reranker-modernbert-base)
(Apache 2.0, 151 MB) on the CPU, about 8 seconds per question for 60 candidates. It
shares the decision with the search order (`SEC_ANALYST_RERANK_WEIGHT=0.3`), because it
reads only the user's own words and would push down passages found through the reworded
phrases. If it is missing or fails, the search order is kept and a warning is logged.
Install it once:

```sh
.venv/bin/python - <<'PY'
from huggingface_hub import snapshot_download
from app.core.config import get_settings

settings = get_settings()
snapshot_download(
    repo_id=settings.sec_analyst_rerank_model,
    revision=settings.sec_analyst_rerank_model_revision,
    cache_dir=str(settings.thesis_rag_tokenizer_cache_path),
    allow_patterns=[settings.sec_analyst_rerank_model_file, "tokenizer.json"],
)
PY
```

`passage_filter.py` keeps two kinds of passage from taking the 20 places. About 16% of the
indexed passages hold no statement and no figure: page numbers, running headers, statement
titles, "the following table shows:", signatures. They repeat the company's name and the
usual headings, so search ranks them high. Lists of attached exhibits are left out as
well. And of passages that are nearly word for word the same (80% of five-word runs), as
when two press releases carry the same legal paragraph, only the best placed one stays.
Their figures must be the same too: next quarter's report repeats a paragraph with new
amounts, and that is another statement.
This happens at question time: the index is unchanged, and nothing is indexed again.
Phrases from the rewording model lose words such as "listed in the 10-K filing", which
match cover pages.

#### Questions only an opinion can settle

"What is the biggest danger to NVIDIA?" has no answer in a filing. Before searching, the
rewording model sorts every question into one of eight kinds (`build_kind_prompt`, about
0.2 seconds). Only `opinion` and `forecast` change anything: for every other kind the search
prompt, answer prompt and answer format are the ones used before.

We do not forecast share prices. A `forecast` is sorted once more by its subject
(`build_forecast_subject_prompt`); when that is the share price, the writer declines with a
fixed sentence and never calls the answer model, which would otherwise write "the stock
could fall sharply". Other forecasts ("will it buy back shares?") are answered from what the
company itself says.

An opinion question also searches a fixed list of 14 topics (`topics.py`): segment profit,
sales by product, large customers, planned spending, commitments, debt, suppliers, court
cases, rules, competitors and so on. "Biggest danger" shares no words with "three customers were 36% of
revenue", so its own search finds general risk language, and the 3B model cannot know what
matters at a company it has never read about. Each topic keeps its best passage of the
newest 10-K or 10-Q and its best of the other filings. For figures those others are press
releases only, because an older report's figures are out of date; risks may come from an
older annual report. `SEC_ANALYST_OPINION_QUESTION_PASSAGES` passages of the question's own
search are added, for narrow questions such as "is Reality Labs a waste of money?". Nothing
ranks the topics against the vague question. The list names no company or industry; the
answer model weighs what was found.

For an opinion the search phrases name candidates instead of rewording the question, and
the answer model fills `DraftJudgement`: named candidates, or points on both sides. The
reader is first told that the filings do not settle the question. Code sends back one
candidate or the same one twice, then shows each once; two or more count as answered,
one as partial. If the sorting call fails, the question is treated as an ordinary one.

### SEC analyst answers

`SecAnswerWriter` (`app/workflows/sec_analyst/answer.py`) packs the 20 passages (about
6,000 tokens) and asks `SEC_ANALYST_ANSWER_MODEL` once for four things: facts with the
passages that state them, a reading, whether the question was answered, and what is
missing. `checks.py` then tests the draft. A fact must cite supplied passages, and those
passages must print every amount, percentage and count in it (after rounding and table
units); it may mention the share price only if they do. Problems go back to the model
once. What still fails is removed, and an answer that lost its main fact becomes
`partial_evidence`. Years are checked as well, so a guessed due date is
caught.

Code compares digits, not meaning: "$1.9 billion were owed by one customer" passes when the
passage gives that total for all customers. So the answer model reads the passage of each
fact with an amount, a percentage or a size in words once more (`figure_reader.py`). It sees one sentence and
only the passages it cites, first copies the words that print the figure and says what the
figure is, and only then compares: another subject, another measure, another period, or no
difference. A difference counts as a problem like any other: it goes into the one retry,
together with what the figure really is, and a fact still misread after that is removed with
the reading that may rest on it. The reader corrects nothing itself. An earlier version
that compared all facts in one call and rewrote them spoiled about as many as it fixed. If
the call fails, the answer is used as it is. `SEC_ANALYST_CHECK_FIGURES` turns it off, and
`evals.sec_analyst.figures` measures whether another model is good enough at it.

Below a table a filing often explains only the changes: "revenue from government
customers increased by $513 million". Search finds that paragraph by its words and can
miss the table with the totals, and the model then took the change for the total.
`with_tables_above` puts the table directly above a found paragraph, same section, in
front of it: about 1.5 tables and 230 tokens per question.

About a third of the tables also lose their title when the filing is split: "SUPPLEMENTAL
DATA - NET REVENUES (In thousands)" becomes a passage of its own. `with_table_titles` puts
it back on top of the table, across a page number or an earlier part of the same table, but
never from another section. A table that states no unit takes the one in its title;
otherwise `units.py` gives it the unit the filing uses throughout. `with_units` then writes
the unit where the model copied "$3,142,308" without it or guessed it, if every cited
table that prints the number states one and the same unit.

A table row in plain text, `EBIT | (1,410) | (1,058)`, leaves the model to count columns
across several heading rows, and it picked the wrong year. `rag/table_labels.py` uses the
column positions the parser keeps and writes
`EBIT: Third Quarter 2025 = (1,410); Third Quarter 2026 = (1,058)`. Search adds this last,
as `labelled_text` on a passage, read from the stored filing through the row's
`source_locator`: nothing is indexed again, and search, reranking and the excerpt shown to
the user keep the filing's own text. The model and the figure check read the labels.
The rules use layout only, nothing about companies or forms. A table keeps its plain text
when it has no heading row, a number has no heading or two, or two columns end up with one
label; a filing that cannot be read keeps all its tables plain. 
`table_check.py` then holds a figure found only in labelled rows to three rules: its
column must not name another year or length than the fact does; no other row, in any
passage the model was given, may fit the fact's words better for the same period; and a
move "from 17.0% to 18.5%" must sit in one row and compare equally long periods. The
retry names the real row or period. It objects only on such evidence, so
it stays silent when a passage also states the figure in a sentence, in a table without
labels, or in a fiscal year that may differ from the heading's year.

Some companies file results slides as images with loose text under them, so there are no
columns to label, and that text can lose figures: Tesla's Q3 2026 page prints
"Operating margin -322 bp" without any margin. Two rules in `checks.py` cover this. A
figure found only in passages that know the fact's year by its quarters may not be given
for the whole year, and basis points may not be given as the margin itself. The
interpretation ("reading") follows the same rules and may use only figures from facts that
were kept.

The checks also accept four things a passage does not print literally, because removing
them threw away right answers (`table_figures.py` reads the first two from labelled rows):

- a bare number is a percentage when its column or row is named "percent" or "%", or when
  a change column prints "%" on its first number only;
- the change between two periods of one row, as an amount or a percentage, which code works
  out itself. The sentence must name the row and agree with the direction, the years and the
  length of the period. "The increase was $715 million" may lean on a sentence that gives
  both figures; "the stake grew by" the difference of two other figures may not. A percentage
  from or to a loss is refused. The prompt allows this one calculation and no other;
- a fiscal year within one year of the end of the period the filing covers, since July
  2023 is fiscal 2024 for one company and January 2023 fiscal 2022 for another. Any other
  year must still be printed;
- a small whole number with a letter and no "$", such as "3M" or "10K", is a name.

A right figure with the wrong source is no longer sent back. `citations.py` adds the
passage that prints it, if one of its lines speaks of the same thing and no cited passage
gives another figure of that kind for it: then the model more likely copied a number
wrongly. A fact without any known passage is never helped this way. Each correction leaves
a note in the trace, "fact 1: cited E23".

When both attempts have problems, the one that keeps the better answer after the repairs
is used: first whether it still answers the question, then how many facts survive. A retry
without problems is always used, so the model may still decline. The Thesis sections keep
the older rule, fewer problems.

At most five facts are shown. A draft with more than eight is a copy of the passages, and
its first five need not answer the question, so it goes back to the model once.

A source link opens the filing at the cited passage. `links.py` adds a text fragment to the
SEC address ("#:~:text=Products%20gross%20margin"), which a current browser scrolls to and
highlights. It takes the sentence or table row that says most of the fact and looks for a
phrase of it that stands in the stored filing once, or else in the place nearest to it. A
sentence the filing repeats opens at its first copy. Of 607 citations in saved answers, 602
get such a link; the others open the whole document. Where a page is an image with hidden
text, as in Tesla's slides, the browser stops near the slide.

### Corpus reuse across research runs

The corpus ID is `sha256(asset, issuer CIK, sorted (document_id, content_sha256),
index_version)`. The research `as_of` only bounds which documents a run may
select: `ingest_documents` rejects a document published after it. Two runs with
different cutoffs that select the same document versions therefore get the same
corpus ID, and the second one returns the ready manifest after a lookup, with no
parsing, embedding, or vector writes (logged as `thesis_rag.ingest.reused`). A
new filing, a changed document hash, or a parser, splitter, or embedding version
change produces a new ID and a new index.

The no-lookahead guarantee stays with each run, not with the corpus ID:

- the manifest `as_of` is derived as the latest document `published_at`, and
  the metadata repository refuses any other value, so it cannot be set to a
  later or earlier time than the content supports;
- document metadata is immutable per version, so this derived time is a pure
  function of the selected versions;
- retrieval rejects a corpus whose `as_of` is after the request `as_of` and
  still checks every member document's `published_at` against the request.

For MA, a second `tests.thesis.rag.thesis_prepare_cli` run with a later `as_of` and no
new filings returns the same corpus ID without embedding (13 s instead of 32 s
end to end, including SEC and market-data fetches). Reuse across days depends on
removing SEC's rotating edge script before hashing (see Storage above); without
it, all four MA documents got new hashes two days apart. Corpora built under the earlier scheme (which
hashed the research `as_of`) remain in the stores under their old IDs but are no
longer selected; the first run after the change re-indexes once.

### Cleanup of superseded corpora

Rebuilding the same content leaves the earlier index behind: a parser,
splitter, or embedding version bump, or the corpus-ID change above, creates a new
corpus over the same document versions. `FilingCorpusStorageService` removes
those leftovers in `cleanup_superseded`, which runs only after a *new* corpus is
written and verified in both SQL and Chroma and marked ready. Reusing a ready
corpus, republishing it, or a failed or unverified vector write never triggers
it.

- **What is superseded:** other corpora of the same issuer whose document
  version set equals the new corpus's, in any status. Corpora over a different
  document set (for example an earlier selection before a new 10-Q) are kept,
  because a run with an earlier `as_of` or a follow-up on an earlier thesis may
  still need them.
- **SQL first, in one transaction:** `delete_superseded_corpora` deletes their
  `filing_corpus`, `filing_corpus_document`, and `filing_corpus_chunk` rows, then
  the chunks of those documents that no remaining corpus indexes. Chunks of a
  document that an unfinished (`selected`/`indexing`) corpus selects are kept so
  an in-flight build is not broken. Document rows and raw HTML always stay; the
  new corpus references them.
- **Then Chroma:** `delete_unreferenced` drops every `filing_*` collection with
  no SQL corpus row. Collections are listed before SQL is read, and a corpus row
  is saved before its first vector write, so an in-flight build is never
  deleted. This also clears collections left by an earlier failed cleanup.
- **Best effort:** the new corpus is already ready, so a cleanup error is logged
  as `thesis_rag.cleanup.failed` and the publish still succeeds. A successful
  run logs `thesis_rag.cleanup.done` with removed corpus IDs and deleted chunk
  and collection counts. Chroma calls run off the event loop.

Leftovers that already exist are removed the next time a new corpus is built
over the same documents. On a copy of the eval stores, rebuilding MA under
another embedding revision replaced its three same-content corpora (current,
pre-ID-change, and splitter v4) with one, deleting 239 unreferenced chunks and
two collections; AMZN and NVDA were untouched.

The tokenizer is [`nomic-ai/nomic-embed-text-v1.5`](https://huggingface.co/nomic-ai/nomic-embed-text-v1.5) at commit
`e9b6763023c676ca8431644204f50c2b100d9aab`. Ollama's published
[`nomic-embed-text:v1.5`](https://ollama.com/library/nomic-embed-text:v1.5) model links this Hugging Face model and reports a BERT
tokenizer with CLS ID 101, SEP ID 102, and a 30,522-token vocabulary. The
adapter accepts only published Nomic v1.5 Ollama model names. Exact token-count
parity with a running Ollama model has not been measured here. Prefer the explicit `:v1.5` Ollama
tag over a mutable alias; advance `OLLAMA_EMBEDDING_MODEL_REVISION` when local
weights or model settings change.

After `uv sync`, download only the tokenizer assets once. This setup needs
network access; parsing, token counting, tests, and embedding-input validation
then use local files without embedding inference or tokenizer network calls:

```sh
.venv/bin/python - <<'PY'
from huggingface_hub import snapshot_download
from app.core.config import get_settings
from app.llm.tokenization import TOKENIZER_ID, TOKENIZER_REVISION

snapshot_download(
    repo_id=TOKENIZER_ID,
    revision=TOKENIZER_REVISION,
    cache_dir=str(get_settings().thesis_rag_tokenizer_cache_path),
    allow_patterns=[
        "config.json", "tokenizer.json", "tokenizer_config.json",
        "special_tokens_map.json", "vocab.txt",
    ],
)
PY
```

Generation uses a separate tokenizer from Nomic: the configured Ollama chat
model is `qwen3:14b`, matched to `Qwen/Qwen3-14B` at commit
`40c069824f4251a91eefaf281ebe4c544efd3e18`. Install its tokenizer assets
into the same local cache once:

```sh
.venv/bin/python - <<'PY'
from huggingface_hub import snapshot_download
from app.core.config import get_settings

settings = get_settings()
snapshot_download(
    repo_id=settings.thesis_rag_chat_tokenizer_id,
    revision=settings.thesis_rag_chat_tokenizer_revision,
    cache_dir=str(settings.thesis_rag_tokenizer_cache_path),
    allow_patterns=[
        "config.json", "tokenizer.json", "tokenizer_config.json",
        "special_tokens_map.json", "vocab.json", "merges.txt",
    ],
)
PY
```

The counter loads only local assets, once per process. When
`OLLAMA_CHAT_MODEL` differs from `THESIS_RAG_CHAT_TOKENIZER_MODEL`, or the
matching pinned tokenizer is unavailable locally, the composition root uses
a model-labeled text-size estimate and a 512-token fallback margin. It does
not download assets at runtime. To regain local tokenizer counting after
changing the chat model, configure a matching Hugging Face tokenizer ID and
pinned revision, install its assets, and compare counts against Ollama.

The compressed, unmodified Mastercard 2026-06-30 10-Q HTML in
`tests/fixtures/sec/MA/ma-20260630.html.gz` provides a reproducible real filing
fixture (uncompressed SHA-256:
`c961b20f1f5cf573bfff9e3c07d3c7cec712cc1b5523d464122fa666d509d7f7`).
Its SEC source is
`https://www.sec.gov/Archives/edgar/data/1141391/000114139126000083/ma-20260630.htm`.
The adjacent `metadata.json` supplies the asset, SEC document identifiers,
source URL, publication and reporting dates, and corpus `as_of` time. To add
another fixture, create a sibling folder containing an `.html.gz` file and a
matching `metadata.json`, then pass that folder name to `--fixture`. Inspect MA
without writing storage after tokenizer setup:

```sh
.venv/bin/python -m tests.filings.test_inspect_filings_cli --fixture MA --show 5
```

Add `--index` to store and index it using the fixture's `as_of` time. This
requires an installed Ollama embedding model (default `voyage-4-nano:q8_0`) at
`OLLAMA_BASE_URL`; set `OLLAMA_EMBEDDING_MODEL` and
`OLLAMA_EMBEDDING_MODEL_REVISION` for the actual local model. Set
`OLLAMA_EMBEDDING_BATCH_SIZE`, `OLLAMA_EMBEDDING_MAX_INPUT_CHARS`,
`OLLAMA_EMBEDDING_MAX_INPUT_TOKENS`, `OLLAMA_EMBEDDING_EXPECTED_DIMENSIONS`,
`THESIS_RAG_CHUNK_MAX_CHARS`,
`THESIS_RAG_CHUNK_MAX_TOKENS`, `THESIS_RAG_CHUNK_OVERLAP_TOKENS`, and
`THESIS_RAG_TOKENIZER_CACHE_PATH` in `.env` to tune batching, chunking, and
the local tokenizer cache. The CLI injects those settings into both
components. Chunk limits must not exceed embedding input limits; invalid
combinations fail during configuration loading. Changing the input limits or
chunk settings changes the processing version and creates a new
corpus identity. The current implementation does not automatically discover or
select SEC filings. Parsing one
filing preserves representative passages but does not
establish retrieval quality.

To write an explicit debug record of an indexing run, run:

```sh
.venv/bin/python -m tests.filings.test_inspect_filings_cli \
  --fixture MA --index --dump-debug --show 5
```

The flag is available only in `tests/filings/test_inspect_filings_cli.py`, defaults off,
and requires indexing. It creates a unique directory under
`tests/filings/rag_pipeline_test_runs/` with sanitized document metadata, parsed
blocks, chunk plaintext, counts, processing versions, timings, and embedding
and index summaries. Each run also writes `pipeline.log` with the RAG INFO,
DEBUG, and ERROR records, including a traceback on failure. The file handler
is removed after the run. No embedding arrays or credentials are written. Regular
application runs do not create these files.
RAG INFO logs report stage counts, durations, persistence and cache results;
DEBUG logs add bounded previews and token/split details. A run ID correlates
the stage records, and a failed operation logs one traceback before re-raising.

To prove a cold index and a warm cache hit without touching application storage,
add `--verify-cold-warm` to the debug command. The inspector creates temporary
SQL, raw-file, and Chroma stores, indexes the selected fixture, verifies vector
dimensions, finite values, and SQL/Chroma chunk IDs, then runs ingestion again
against the same stores. `summary.json` records cold and warm counts separately;
the temporary stores are removed after verification. A normal `--index` debug
run records `existing_chunks`, `newly_processed_chunks`, and `cache_hit`, so a
ready corpus is not mistaken for a fresh embedding run.
`OLLAMA_EMBEDDING_EXPECTED_DIMENSIONS` sets the expected vector width for this
verification (1024 for the configured `voyage-4-nano` model).

Parser `sec-html-v2` walks Inline XBRL wrappers and nested tables in reading
order, records original DOM locations and table cell positions/spans, preserves
Note context across page furniture, and removes repeated numbered page footers.
Splitter `sec-structure-v4` attaches headings to content, distinguishes reusable
title/period/column/unit headers from row groups, and repeats the full header
plus only the active group when a size limit requires another chunk. Tables
that fit stay together across internal group headings. Separate HTML tables
share a header only when their column layout and section match and an explicit
continuation marker or matching continued title supports the link; adjacency
alone does not link them. Parser and splitter versions feed the
index version and corpus ID, so ready corpora from the earlier versions cannot
be reused for these outputs. Complex visual table layouts still need further
semantic interpretation; the parser preserves their cell coordinates rather
than inferring financial meaning from CSS.

On the MA fixture, the saved baseline run had 450 blocks, 304 chunks, 28
body-only locators, 56 heading-only chunks, and 44 retained page footers.
After these changes the local inspection yields 476 blocks, 251 chunks, zero
body-only locators, zero heading-only chunks, and zero retained page footers.
The formerly flattened revenue, contracts, and EPS tables are separate table
blocks; continued Note 3, Note 9, and Note 14 content retains its Note path.
The operations table keeps its period/year/unit header once per chunk, and
later exhibit chunks do not repeat records 4.1–4.3 as headers.

The subsequent `sec-structure-v4` MA inspection kept 476 parsed blocks and
reduced 251 chunks to 239. The two revenue row groups now fit in one table
chunk (previously two); the operations table uses two chunks (previously three),
each with its period, year and unit rows. An indexed inspection dump now reads
`document.json` from SQL after storage, so `raw_file_ref` points to the saved
HTML. The input document may still lack that reference before ingestion.

Storage verification on 2026-10-10: isolated SQL/raw/Chroma tests cover
round trips, exhibit provenance, repeated writes, corpus isolation, byte
integrity, `as_of` filtering, incomplete coverage, and interrupted-write
recovery. The full test suite passed (518 passed, 11 skipped); targeted mypy
passed. Ruff passed for changed files. Repository-wide Ruff still reports the
pre-existing `UP042` in `app/workflows/asset_snapshot/schemas.py`; with that
rule ignored, the whole `app/` and `tests/` tree passes. Chroma emits one
upstream Python 3.14 deprecation warning in the test suite.

## Retrieval and analytical generation

The baseline has three independently callable components under
`app/filings/`. `SecFilingRetrievalService.retrieve` accepts an
internal `FilingRetrievalRequest`: research ID, question, asset/CIK, the
research `as_of`, selected corpus/index version, and `top_k`. It checks a ready
corpus, its asset/issuer, that the corpus `as_of` is not after the research
`as_of`, each document's publication time, and the current embedding and
context versions before dense search. The
per-corpus Chroma collection provides the scope filter; only returned IDs are
batch-loaded as canonical SQL chunks. Retrieval does not rescan every indexed
chunk on each query. Dense mode preserves ascending Chroma L2 distance. The
configured `dense-lexical-v2` mode retrieves a bounded candidate set and
reranks its canonical text by BM25 term frequency with plural normalization
and a quarter-to-three-month query expansion. Dense rank remains a configurable
prior (`THESIS_RAG_RETRIEVAL_DENSE_WEIGHT`, default 0.7) recorded in the ranking
version.
The default candidate limit is 80, measured against the MA overview case where
the relevant table ranked 67th in dense search. It returns the final `top_k` and
retains each candidate's original distance.
`THESIS_RAG_RETRIEVAL_SKIP_EXHIBITS` leaves legal 8-K attachments (contracts, notes,
charters, opinions) out of the results; they stay indexed.
`THESIS_RAG_RETRIEVAL_RERANK_ENABLED=false`
reproduces the dense baseline; `THESIS_RAG_RETRIEVAL_CANDIDATE_K` controls the
candidate set separately from `THESIS_RAG_RETRIEVAL_TOP_K`. Results include a
`ranking_version` so comparisons remain explicit. Retrieval preserves
source identity, section path, period, URL, and DOM locator. A ready corpus has
indexed chunks; an empty dense-search response raises `NoVectorsFoundError` rather than
missing evidence. Missing stores and version mismatches also raise errors.
The embedding adapter applies the model's query prompt once and refuses truncation.

`SecFilingContextBuilder` deduplicates chunk IDs and whitespace-normalized
text in rank order, then packs complete chunks. It assigns `E1`, `E2`, ...
and retains a mapping to original ranked chunks. It counts the **entire**
prompt rendered by `ThesisFilingPromptBuilder`, including instructions,
question, source labels, metadata, context, and the generation model's
single-user chat template, against `OLLAMA_NUM_CTX` minus reserved output and a
safety margin. The structured-output schema is sent as Ollama's `format`
parameter; it did not add to `prompt_eval_count` in the configured model check.
With the matching assets, counts come from the pinned Qwen3 tokenizer, with
truncation disabled. The 128-token margin covers the measured Ollama template
difference. Fallback counts are estimates based on word/punctuation and UTF-8
byte counts; the 512-token margin covers unknown chat framing and estimation
drift but does not guarantee fit
for every other model or prompt. `FilingContextBudget.count_kind` records which
path was used.
Oversized chunks are excluded whole, never truncated. Chunk text already
contains its table headers, periods, units and section context.

`SecFilingAnalyticalGenerator` consumes only `FilingPackedContext` and returns
`FilingResearchAnswer` through the existing structured `BaseChatModelClient`.
The result separates a cited answer and supported factual claims from
interpretations, assumptions, uncertainties, and missing data. Each narrative
entry has structured `text` and `evidence_ids`; inline `E` labels must also
appear in that entry's IDs. It checks every citation against the packed `E`
map and returns an explicit
`insufficient_evidence` answer without an LLM call when nothing fits. Prompts
treat filing text as data, not instructions, and forbid financial arithmetic.
The `thesis-filing-grounded-v3` prompt shows only citation ID, form, publication
and reporting dates, and section in the model-facing source header. Full
document IDs, hashes, URLs, and HTML locators remain in the citation mapping.
Optional narrative lists may be empty; `partial_evidence` identifies a missing
requested component, while `answered` requires a cited answer and no missing
data. Numeric answers must state the reported unit, including table-scale
units. Citation IDs are validated in code against the packed mapping; semantic
support still requires review or evaluation.
If a model omits the optional answer field but supplies a cited supported
claim, validation uses the first such claim as the answer.
`SecFilingRagPipeline` composes the three services without LangGraph and
returns all stage outputs together as `FilingRagRun`: question, ranked excerpts,
packed context, response, references, corpus/parser/splitter/embedding/prompt/
model versions, and estimated input/output token diagnostics. The returned object can be
serialized for later evaluation without introducing a production dump writer.

The composition root wires shared settings into these constructors.
`THESIS_RAG_RETRIEVAL_TOP_K`,
`THESIS_RAG_RETRIEVAL_CANDIDATE_K`,
`THESIS_RAG_RETRIEVAL_RERANK_ENABLED`,
`THESIS_RAG_GENERATION_RESERVED_OUTPUT_TOKENS`,
`THESIS_RAG_GENERATION_SAFETY_MARGIN_TOKENS`,
`THESIS_RAG_GENERATION_FALLBACK_SAFETY_MARGIN_TOKENS`, chat tokenizer
identity/revision,
and `OLLAMA_NUM_CTX` live in
`.env.example`. The public request remains asset name/type. No Thesis graph
node calls this pipeline yet, and no Ragas suite was added.

Verify the local tokenizer against the exact LangChain/Ollama structured-output
call using two prompts and one output token per call:

```sh
.venv/bin/python -m tests.thesis.rag.test_verify_thesis_chat_tokenizer_cli
```

The command requires the matching local tokenizer and prints local counts,
Ollama `prompt_eval_count`, and differences;
it fails if a difference exceeds the configured safety margin. On the local
`qwen3:14b` model, the short request counted 10 locally versus 12 in Ollama;
the longer structured research prompt counted 1,223 versus 1,225. Re-run this check after changing
models, tokenizer revisions, or Ollama templates.

With the configured Ollama embedding and chat models available, run an
isolated live smoke test against the MA fixture:

```sh
.venv/bin/python -m tests.thesis.rag.test_thesis_rag_smoke_cli \
  --fixture MA \
  --question "What was Net Revenue for the three months ended June 30, 2026?" \
  --task answer --top-k 4 --json
```

The runner writes SQL, raw HTML and Chroma only in a temporary directory. Each
successful invocation saves one complete JSON report under
`tests/thesis/rag/rag_retrieval_test_runs/<report_id>.json`, including the fixture,
task, question, retrieval, packed context, answer, references and versions.
The directory is gitignored. `--json` prints that same report to stdout;
without it, the CLI prints a short summary and answer. The report path goes to
stderr. It does not create debug dump files. The existing
`--dump-debug` inspection flag remains the only path for persistent full
pipeline dumps under `tests/filings/rag_pipeline_test_runs/`. Offline tests cover
scope/version gating, SQL/Chroma retrieval, ranking, context budgets,
deduplication, empty evidence, and citation validation. An isolated live run
with the configured local Ollama models retrieved four chunks and returned the
cited answer “$9,277 million” for that question. This checks execution, not
retrieval quality or factual consistency across other questions. Exact chat
token parity across arbitrary prompts remains unverified; diagnostics identify
the local tokenizer and preserve the measured buffer. The updated live smoke
run packed four excerpts, counted 2,029 local prompt tokens, and returned the
cited answer `$9,277 million` with no optional narrative additions.

## Retrieval and generation quality check

The labeled `tests/fixtures/sec/MA/retrieval_cases.json` set distinguishes
similar revenue measures and three- versus six-month periods. It is a regression
example, not a cross-issuer quality estimate. Run the reproducible dense baseline
and the bounded reranker in isolated temporary SQL/Chroma stores with the local
Ollama embedding model:

```sh
.venv/bin/python -m tests.filings.test_retrieval_eval_cli --fixture MA --top-k 4
.venv/bin/python -m tests.filings.test_retrieval_eval_cli --fixture MA --top-k 4 --rerank
```

On the configured local Nomic model, six labeled questions had relevant evidence
within four dense results (coverage@4 = 6/6); first relevant ranks were
`2, 3, 1, 1, 3, 1` (MRR 0.694). With 16 dense candidates and four final
results, all six first relevant hits were rank 1 (coverage@4 = 6/6, MRR 1.0).
Thus the measured gain is ranking, not evidence coverage on this small fixture.
For the net-revenue question, dense rank 1 was a different $966 million revenue
measure; the $9,277 million table was rank 2 at L2 distance 0.365. Reranking
placed that table first while retaining the Chroma distance. The exact query
input was `search_query: What was Net Revenue for the three months ended June
30, 2026?` (21 Nomic tokens including special tokens); indexed chunks use one
`search_document:` prefix. The local Chroma default is L2. The corpus and query
had matching parser/splitter/embedding/index versions, so this was a dense
ranking issue rather than a scope or version mismatch. The configured embedding
revision is manually declared; a local Ollama tag digest is not checked on
every request.

The original CLI trace's four excerpts used 4,383 source-header characters out
of 6,730 total context characters (65.1%). With the compact headers, the same
excerpts use 745 header characters out of 3,092 (24.1%); the matching Qwen
tokenizer estimates 1,585 prompt tokens versus 3,632 for the earlier rendering.
Context packing and generation call the same prompt builder.

`tests/fixtures/sec/MA/generation_cases.json` holds fixed source excerpts so
generation can be checked separately from retrieval. Run, for example:

```sh
.venv/bin/python -m tests.thesis.rag.test_thesis_rag_generation_eval_cli \
  --fixture MA --case direct_net_revenue
```

The four fixed-context live cases returned the expected $9,277 million and
$966 million answers, a partial answer with the second requested metric missing,
and an insufficient-evidence result for an unrelated cover page. A full
retrieval-to-generation run with prompt v3 returned `$9,277 million` with a
valid evidence ID and empty optional lists. These outcomes demonstrate the
configured local models on this fixture, not general semantic grounding.
