# Thesis RAG chunk map review

These v2 maps associate original SEC source anchors and each evaluation
question's relevant chunks with the prepared AMZN, MA, and NVDA indexes. They
pin the gold dataset SHA-256,
corpus ID, index version, parser version, and splitter version. The local
`evals/reports/thesis_rag_corpora/corpora.json` points to these files.

| Filing | Anchors | Answerable cases | Review detail |
| --- | ---: | ---: | --- |
| AMZN | 13 | 10 | Income statement and legal-risk paragraph each span two source chunks. |
| MA | 10 | 9 | Operations statement spans two source chunks. |
| NVDA | 13 | 9 | All anchors fit their selected source chunks. |

The selected chunks were checked against source locators and text or table
values in the saved HTML. For locator ranges, the normalized original passage
was checked within the chunk. The three split passages were checked across
their two chunks. Question-specific labels were checked for metric, period,
units, and source scope. For example, `ma_q2_net_revenue` includes the revenue
note and MD&A tables as alternatives to the operations statement; the latter's
weighted-share continuation is not a relevant answer for this question.
`nvda_q2_total_revenue` includes other tables reporting the same total and
period, while `nvda_h1_revenue` uses only tables with the six-month value.
`amzn_legal_macro_risk` also maps the risk-factor paragraph that repeats the
price-fixing, monopolization, and consumer-protection claims outside its
original legal-proceedings anchor.
The gold case rubrics are now `approved` at the dataset owner's request; map
validation and retrieval-quality scoring remain separate checks.

Some AMZN table chunks carry values and period headers but omit an adjacent
`in millions` source line: `mdna_sales`, `sales_categories`, `segments`,
`other_income`, and `free_cash_flow`. Their chunk IDs map the table values, but
the index does not supply the unit line in those chunks. This is an ingestion
limitation, and Hit@k/MRR should be read as question-relevant chunk discovery,
not full answer coverage. The current scorer accepts any relevant chunk for a
case, even when multiple chunks or anchors are needed to answer every fact.

To validate against the prepared indexes and run the ID metrics:

```sh
.venv/bin/python -m evals.thesis_rag.verify_gold_dataset
EVAL_THESIS_RAG_MODEL= .venv/bin/python -m evals.thesis_rag.run_all \
  --all --mode retrieval
```

The maps target splitter `sec-structure-v5`. They were translated from the
reviewed v4 maps on 2026-11-29 without re-review: v5 produces identical chunk
text, positions, and locators for these filings, so each new ID was recomputed
from the unchanged chunk and checked against the v5 index. Retrieval scores
were unchanged (candidate MRR 0.8690, final MRR 0.8869 over 28 cases).

On 2026-11-29 the corpus ID stopped hashing the research `as_of` (corpora are
now shared across runs that select the same document versions). Only each map's
`corpus.corpus_id` changed: the new ID was computed from the stored manifest's
asset, issuer, document versions, and index version, and `prepare` rebuilt each
corpus with exactly that ID and the identical chunk ID set. Chunk IDs, labels,
and the dataset hash are untouched, and retrieval scores were unchanged
(candidate MRR 0.8690, final MRR 0.8869 over 28 cases). The corpus manifest
`as_of` is now the filing's publication time, before the cases' 2026-08-27
`as_of`.

Setting `EVAL_THESIS_RAG_MODEL` empty skips judge calls for this mapping check;
Ragas judge metrics remain unscored. If the dataset or index changes, regenerate
suggestions and review the new candidate chunks before updating these maps.
