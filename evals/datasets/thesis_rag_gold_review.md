# Thesis RAG gold dataset: review handoff

The [JSONL](thesis_rag_gold.jsonl) and [manifest](thesis_rag_gold.manifest.json)
contain 30 source-grounded cases. All have `review_status=approved` at the
dataset owner's request on 2026-11-01. Approval records acceptance of the
current labels, not the accuracy of every model judgment or retrieval result.
The editable inputs are the per-filing annotations for
[MA](thesis_rag_sources/ma_0001141391-26-000083.json),
[NVDA](thesis_rag_sources/nvda_0001045810-26-000075.json), and
[AMZN](thesis_rag_sources/amzn_0001018724-26-000026.json).
The source checker resolved 49 passages to the original HTML and compared their
text exactly; it also checked file SHA-256, CIK, form and report period. The
publication timestamps came from SEC filing index acceptance times, not from
the HTML body's reporting period. The fixed `as_of` is 2026-08-27 UTC, after
all three filings were accepted.

| Issuer | Accession | Published UTC | Report period | Decompressed HTML SHA-256 |
| --- | --- | --- | --- | --- |
| MA | `0001141391-26-000083` | 2026-07-30 14:28:40 | 2026-06-30 | `c961b20f1f5cf573bfff9e3c07d3c7cec712cc1b5523d464122fa666d509d7f7` |
| NVDA | `0001045810-26-000075` | 2026-08-26 20:36:00 | 2026-07-26 | `9866e978ef83afad5d9f60b40be37f434941face3d1b71ab59c02cedabc58fa4` |
| AMZN | `0001018724-26-000026` | 2026-07-30 22:11:13 | 2026-06-30 | `39a7bbabb1c21b489404be65449bd83320b30099ee2f9fdfa1957d0db5ea26e7` |

The original filing index pages are [MA](https://www.sec.gov/Archives/edgar/data/1141391/000114139126000083/0001141391-26-000083-index.htm),
[NVDA](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000075/0001045810-26-000075-index.htm), and
[AMZN](https://www.sec.gov/Archives/edgar/data/1018724/000101872426000026/0001018724-26-000026-index.htm).

## Case inventory

Cases 4, 8 and 10 in each issuer's list are holdout; the other seven are
development. This fixed split is encoded in the JSONL. The holdout scores were
inspected during hybrid retrieval tuning on 2026-11-01, so these nine cases are
no longer a blind final test. Add fresh unseen cases before claiming an
independent generalization result.

| Issuer | Case IDs | Main coverage |
| --- | --- | --- |
| MA | `ma_q2_net_revenue`, `ma_q2_revenue_categories`, `ma_h1_net_revenue`, `ma_q2_cross_border_growth`, `ma_net_settlement_exposure` | quarterly vs half-year revenue, categories, USD/local growth, dated settlement exposure |
| MA | `ma_business_overview`, `ma_bvnk_catalyst`, `ma_interchange_risk`, `ma_h1_operating_cash`, `ma_q3_future_net_revenue` | business drivers, conditional acquisition, litigation uncertainty, cash flow, future-period insufficiency |
| NVDA | `nvda_q2_total_revenue`, `nvda_q2_data_center`, `nvda_h1_revenue`, `nvda_q2_segment_income`, `nvda_q2_china_revenue` | total vs Data Center vs segment results, fiscal periods, geography |
| NVDA | `nvda_business_overview`, `nvda_supply_catalyst`, `nvda_export_commitment_risk`, `nvda_q2_gross_margin`, `nvda_future_q3_revenue` | segment/platform structure, Blackwell and supply, export/commitment risks, margin, future-period insufficiency |
| AMZN | `amzn_q2_net_sales`, `amzn_q2_aws_sales`, `amzn_q2_aws_operating_income`, `amzn_q2_net_income_drivers`, `amzn_q2_product_service_sales` | net sales vs AWS operating income, non-operating income, product/service split |
| AMZN | `amzn_business_overview`, `amzn_aws_contract_catalyst`, `amzn_legal_macro_risk`, `amzn_ttm_free_cash_flow`, `amzn_aws_sales_and_gross_margin` | segments, future service commitments, legal/macro risks, trailing free cash flow, partial evidence |

## Review notes

1. Source passages and reference answers were curated from the original
   filings. The dataset owner approved all 30 case labels.
2. The two future-quarter cases are insufficient-evidence tests; they may be
   easier than multi-document temporal questions.
3. The AMZN partial case uses a selected 10-Q that discloses AWS net sales and
   operating income; a search of the original HTML found no separately reported
   AWS gross margin or gross profit. The negative claim remains sensitive to
   future corpus changes.
4. The AMZN Q2 net-income case distinguishes the approximately
   $50.5 billion Anthropic fair-value adjustment from recurring operating
   performance, and that future AWS commitments are not described as already
   recognized revenue.
5. `amzn_legal_macro_risk` names the overview and antitrust/consumer-protection
   disclosure in its question. The earlier broad wording also admitted payment
   regulation and biometric litigation, which the reviewed reference does not
   cover. Its reference now lists the source's specific macro factors, claims,
   and forms of relief so the factual-correctness judge does not treat supported
   detail as an error. The source anchors and `required_facts` labels are unchanged.
6. Current parser/splitter chunk IDs are deliberately absent from this gold
   dataset. The separate mappings are pinned to this dataset digest and the
   existing index versions. Alternative source passages share
   `alternative_group`; either can satisfy the same fact.

Run the local source check with:

```sh
.venv/bin/python -m evals.thesis_rag.verify_gold_dataset
```
