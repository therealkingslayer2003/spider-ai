# Thesis v1 judge calibration sheet

Claims sampled from `evals/reports/thesis_v1/baseline-2026-12-17`. For each claim, read only its own cited sources and set `label:` to one of: supported, partially_supported, unsupported, not_checkable. The rules are the judge's rubric in `evals/thesis/judge.py`: every number must match its value, unit and period (rounding to the shown precision is fine); a clearly hedged inference ('could', 'may') is judged by the facts it rests on, but a cause stated as fact ('driven by X') needs support; a claim without sources that states facts is unsupported; a claim with no factual content is not_checkable. Add `note:` when useful.

---

## 1. HLIT:current_catalysts[2]

<!-- claim {"claim_id": "HLIT:current_catalysts[2]", "ticker": "HLIT", "section": "catalysts", "text": "Gross Margin Improvement: Gross margins improved by 510 basis points in the three-month period ended October 2, 2026, primarily due to a favorable product mix in North America. Could increase eps_current_year and eps_next_year through higher margins.", "evidence_ids": ["sec-chunk:sec-chunk-5f86321f8f40dc8257f4fa8885de5bb30f9aa3258d6d30f27b89dfe18e25e88e"], "evidence": {"sec-chunk:sec-chunk-5f86321f8f40dc8257f4fa8885de5bb30f9aa3258d6d30f27b89dfe18e25e88e": "10-Q filed 2026-11-06:\nOur gross margins are dependent upon, among other factors, the proportion of software sales, product mix, supply chain impacts, customer mix, product introduction costs, price reductions granted to customers and achievement of cost reductions.\nOur gross margin improved by 510 basis points and 310 basis points in the three- and nine-months periods ended October 2, 2026, respectively, compared to the corresponding periods in 2025, primarily due to a favorable product mix associated with increased customer deployments in North America.\nResearch and Development Expenses"}} -->

**Claim (catalysts):** Gross Margin Improvement: Gross margins improved by 510 basis points in the three-month period ended October 2, 2026, primarily due to a favorable product mix in North America. Could increase eps_current_year and eps_next_year through higher margins.

Source `sec-chunk:sec-chunk-5f86321f8f40dc8257f4fa8885de5bb30f9aa3258d6d30f27b89dfe18e25e88e`:

> 10-Q filed 2026-11-06:
> Our gross margins are dependent upon, among other factors, the proportion of software sales, product mix, supply chain impacts, customer mix, product introduction costs, price reductions granted to customers and achievement of cost reductions.
> Our gross margin improved by 510 basis points and 310 basis points in the three- and nine-months periods ended October 2, 2026, respectively, compared to the corresponding periods in 2025, primarily due to a favorable product mix associated with increased customer deployments in North America.
> Research and Development Expenses

label:
note:

---

## 2. CAT:market_expectations.guidance[0]

<!-- claim {"claim_id": "CAT:market_expectations.guidance[0]", "ticker": "CAT", "section": "guidance", "text": "full-year 2026, revenue: We continue to expect sales and revenues growth in the mid-to-high teens for 2026 as compared to 2025.", "evidence_ids": ["sec-chunk:sec-chunk-25ec5655d1184356274e4dc894473192b84a1cd7fc1686f58f368eb286624459"], "evidence": {"sec-chunk:sec-chunk-25ec5655d1184356274e4dc894473192b84a1cd7fc1686f58f368eb286624459": "10-Q filed 2026-11-04:\nFull-Year 2026 Company Trends and Expectations\nOur strong execution through the first nine months of 2026 positions us well to meet our full-year outlook. We continue to expect sales and revenues growth in the mid-to-high teens for 2026 as compared to 2025. We expect strong growth in sales of equipment to end users across our three primary segments, driven by healthy end markets; strong order rates across our three primary segments, driving backlog growth; increased output from our capacity expansion plans, which remain on schedule; and strong services revenues growth.\nExcluding IEEPA tariff recoveries of about $520 million, we continue to expect full-year 2026 tariff costs of around $2.2 billion. Our outlook does not include any additional IEEPA tariff recoveries in the fourth quarter of 2026.\nIn 2026 as compared to 2025, we expect the profit impact of higher sales volume and favorable price realization to be partially offset by unfavorable manufacturing costs and higher SG&A/R&D expenses.\nIn 2026, we now expect restructuring costs of about $300 million and capital expenditures of about $3.3 billion. We anticipate our estimated annual effective tax rate to be 23.0 percent, excluding discrete items.\nGlobal Business Conditions"}} -->

**Claim (guidance):** full-year 2026, revenue: We continue to expect sales and revenues growth in the mid-to-high teens for 2026 as compared to 2025.

Source `sec-chunk:sec-chunk-25ec5655d1184356274e4dc894473192b84a1cd7fc1686f58f368eb286624459`:

> 10-Q filed 2026-11-04:
> Full-Year 2026 Company Trends and Expectations
> Our strong execution through the first nine months of 2026 positions us well to meet our full-year outlook. We continue to expect sales and revenues growth in the mid-to-high teens for 2026 as compared to 2025. We expect strong growth in sales of equipment to end users across our three primary segments, driven by healthy end markets; strong order rates across our three primary segments, driving backlog growth; increased output from our capacity expansion plans, which remain on schedule; and strong services revenues growth.
> Excluding IEEPA tariff recoveries of about $520 million, we continue to expect full-year 2026 tariff costs of around $2.2 billion. Our outlook does not include any additional IEEPA tariff recoveries in the fourth quarter of 2026.
> In 2026 as compared to 2025, we expect the profit impact of higher sales volume and favorable price realization to be partially offset by unfavorable manufacturing costs and higher SG&A/R&D expenses.
> In 2026, we now expect restructuring costs of about $300 million and capital expenditures of about $3.3 billion. We anticipate our estimated annual effective tax rate to be 23.0 percent, excluding discrete items.
> Global Business Conditions

label:
note:

---

## 3. TSM:asset_overview.working_hypothesis.statement

<!-- claim {"claim_id": "TSM:asset_overview.working_hypothesis.statement", "ticker": "TSM", "section": "overview", "text": "No evidence provided to propose a working hypothesis about material changes affecting financial results.", "evidence_ids": [], "evidence": {}} -->

**Claim (overview):** No evidence provided to propose a working hypothesis about material changes affecting financial results.

Source `-`:

> (no source cited)

label:
note:

---

## 4. ETSY:current_position.expectations.summary

<!-- claim {"claim_id": "ETSY:current_position.expectations.summary", "ticker": "ETSY", "section": "position", "text": "Analysts' median target is $99.00 against a reference price of $73.19, with a median upside of 35.3% and a bull-bear spread of 20.2%. Consensus revenue growth for FY2026 is 0.4%, while reported growth in FY2025 was 2.7%.", "evidence_ids": ["expectations:yfinance:ETSY:analyst_targets:2026-12-17T21:33:04.199768+00:00", "price:yfinance:ETSY:2026-12-17T21:00:00+00:00", "expectations:yfinance:ETSY:analyst_estimates:2026-12-17T21:33:04.199768+00:00", "sec-fact:0001370637:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-01-01:2025-12-31:0001370637-26-000019"], "evidence": {"expectations:yfinance:ETSY:analyst_targets:2026-12-17T21:33:04.199768+00:00": "Code-computed figures from this source:\n- analyst_median_target: value=99\n- analyst_median_upside: value=0.352644\n- analyst_bull_bear_spread: value=0.20202\n- analyst_firms: value=25", "price:yfinance:ETSY:2026-12-17T21:00:00+00:00": "Code-computed figures from this source:\n- reference_price: value=73.19\n- high_52_week_close: value=96.24\n- low_52_week_close: value=44.05\n- drawdown_from_52_week_high: value=-0.239505\n- position_in_52_week_range: value=0.558345\n- dividends_per_share_trailing_12_months: value=0\n- dividend_yield_trailing_12_months: value=0", "expectations:yfinance:ETSY:analyst_estimates:2026-12-17T21:33:04.199768+00:00": "Code-computed figures from this source:\n- consensus_revenue_growth_current_year (FY2026e vs FY2025): value=0.00405399\n- revenue_growth_two_year_average (FY2024 to FY2026e, per year): value=0.0153467\n- revenue_growth_acceleration (FY2026e growth minus FY2025 growth): value=-0.0227124\n- eps_revision_balance_30_days: value=0.888889\n- revenue_current_year: fiscal_year=2026, average=2.89519e+09, low=2.8842e+09, high=3.028e+09, analysts=28, growth=0.00405399\n- revenue_next_year: fiscal_year=2027, average=3.03997e+09, low=2.938e+09, high=3.1133e+09, analysts=29, growth=0.0500084\n- eps_current_year: fiscal_year=2026, average=4.16783, low=3.61, high=4.77, analysts=20, growth=1.99844\n- eps_next_year: fiscal_year=2027, average=4.85784, low=3.93, high=6.89, analysts=23, growth=0.165556\n- points: fiscal_year=2026, revenue=2.89519e+09, low=2.8842e+09, high=3.028e+09, analysts=28, growth=0.00405399\n- points: fiscal_year=2027, revenue=3.03997e+09, low=2.938e+09, high=3.1133e+09, analysts=29, growth=0.0500084", "sec-fact:0001370637:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-01-01:2025-12-31:0001370637-26-000019": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2025-01-01 to 2025-12-31: 2,883,501,000.00 USD (filed 2026-02-19)\nCode-computed figures that use this fact:\n- revenue_growth_latest_fiscal_year (2025-12-31): value=0.0267664\n- operating_margin_latest_fiscal_year (2025-12-31): value=0.0923218\n- free_cash_flow_margin_latest_fiscal_year (2025-12-31): value=0.235141\n- consensus_revenue_growth_current_year (FY2026e vs FY2025): value=0.00405399\n- reported_revenue_growth_last_year (FY2025 vs FY2024): value=0.0267664\n- revenue_growth_acceleration (FY2026e growth minus FY2025 growth): value=-0.0227124\n- points: fiscal_year=2025, revenue=2.8835e+09, growth=0.0267664"}} -->

**Claim (position):** Analysts' median target is $99.00 against a reference price of $73.19, with a median upside of 35.3% and a bull-bear spread of 20.2%. Consensus revenue growth for FY2026 is 0.4%, while reported growth in FY2025 was 2.7%.

Source `expectations:yfinance:ETSY:analyst_targets:2026-12-17T21:33:04.199768+00:00`:

> Code-computed figures from this source:
> - analyst_median_target: value=99
> - analyst_median_upside: value=0.352644
> - analyst_bull_bear_spread: value=0.20202
> - analyst_firms: value=25

Source `price:yfinance:ETSY:2026-12-17T21:00:00+00:00`:

> Code-computed figures from this source:
> - reference_price: value=73.19
> - high_52_week_close: value=96.24
> - low_52_week_close: value=44.05
> - drawdown_from_52_week_high: value=-0.239505
> - position_in_52_week_range: value=0.558345
> - dividends_per_share_trailing_12_months: value=0
> - dividend_yield_trailing_12_months: value=0

Source `expectations:yfinance:ETSY:analyst_estimates:2026-12-17T21:33:04.199768+00:00`:

> Code-computed figures from this source:
> - consensus_revenue_growth_current_year (FY2026e vs FY2025): value=0.00405399
> - revenue_growth_two_year_average (FY2024 to FY2026e, per year): value=0.0153467
> - revenue_growth_acceleration (FY2026e growth minus FY2025 growth): value=-0.0227124
> - eps_revision_balance_30_days: value=0.888889
> - revenue_current_year: fiscal_year=2026, average=2.89519e+09, low=2.8842e+09, high=3.028e+09, analysts=28, growth=0.00405399
> - revenue_next_year: fiscal_year=2027, average=3.03997e+09, low=2.938e+09, high=3.1133e+09, analysts=29, growth=0.0500084
> - eps_current_year: fiscal_year=2026, average=4.16783, low=3.61, high=4.77, analysts=20, growth=1.99844
> - eps_next_year: fiscal_year=2027, average=4.85784, low=3.93, high=6.89, analysts=23, growth=0.165556
> - points: fiscal_year=2026, revenue=2.89519e+09, low=2.8842e+09, high=3.028e+09, analysts=28, growth=0.00405399
> - points: fiscal_year=2027, revenue=3.03997e+09, low=2.938e+09, high=3.1133e+09, analysts=29, growth=0.0500084

Source `sec-fact:0001370637:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-01-01:2025-12-31:0001370637-26-000019`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2025-01-01 to 2025-12-31: 2,883,501,000.00 USD (filed 2026-02-19)
> Code-computed figures that use this fact:
> - revenue_growth_latest_fiscal_year (2025-12-31): value=0.0267664
> - operating_margin_latest_fiscal_year (2025-12-31): value=0.0923218
> - free_cash_flow_margin_latest_fiscal_year (2025-12-31): value=0.235141
> - consensus_revenue_growth_current_year (FY2026e vs FY2025): value=0.00405399
> - reported_revenue_growth_last_year (FY2025 vs FY2024): value=0.0267664
> - revenue_growth_acceleration (FY2026e growth minus FY2025 growth): value=-0.0227124
> - points: fiscal_year=2025, revenue=2.8835e+09, growth=0.0267664

label:
note:

---

## 5. MA:thesis_risks_and_invalidation.risks[1]

<!-- claim {"claim_id": "MA:thesis_risks_and_invalidation.risks[1]", "ticker": "MA", "section": "risks", "text": "Mastercard is involved in multiple litigations and regulatory proceedings, including antitrust and intellectual property claims, which could result in significant damages.", "evidence_ids": ["sec-chunk:sec-chunk-51c54d02f230814e641806269ec0aa971e3cd53a19c7aa7e07ae35a8ab975760", "sec-chunk:sec-chunk-750307ee75fb3a0b2e098505828a5e1ff95795278f85c082299a26922bf9d3c1"], "evidence": {"sec-chunk:sec-chunk-51c54d02f230814e641806269ec0aa971e3cd53a19c7aa7e07ae35a8ab975760": "10-K filed 2026-02-11:\nLoss Contingencies\nWe are currently involved in various claims and legal proceedings. We regularly review the status of each significant matter and assess its potential financial exposure. If the potential loss from any claim or legal proceeding is considered probable and the amount can be reasonably estimated, we accrue a liability for the estimated loss. Significant judgment is required in both the determination of probability and whether an exposure is reasonably estimable. Our judgments are subjective based on the status of the legal or regulatory proceedings, the merits of our defenses and consultation with in-house and outside legal counsel. Because of uncertainties related to these matters, accruals are based only on the best information available at the time. As additional information becomes available, we reassess the potential liability related to pending claims and litigation and may revise our estimates. Due to the inherent uncertainties of the legal and regulatory process in the multiple jurisdictions in which we operate, our judgments may be materially different than the actual outcomes.", "sec-chunk:sec-chunk-750307ee75fb3a0b2e098505828a5e1ff95795278f85c082299a26922bf9d3c1": "10-K filed 2026-02-11:\nLitigation\nLiabilities or business limitations resulting from litigation could materially and adversely affect our results of operations.\nWe are a defendant in a number of civil litigations and regulatory proceedings and investigations, including among others, those alleging violations of competition and antitrust law and those involving intellectual property claims (as described in Note 19 (Legal and Regulatory Proceedings) to the consolidated financial statements included in Part II, Item 8). In the event we are found liable in any material litigations or proceedings (particularly in a large class-action lawsuit or on the basis of an antitrust claim entitling the plaintiff to treble damages or under which we were jointly and severally liable), we could be subject to significant damages, which could have a material adverse impact on our overall business and results of operations."}} -->

**Claim (risks):** Mastercard is involved in multiple litigations and regulatory proceedings, including antitrust and intellectual property claims, which could result in significant damages.

Source `sec-chunk:sec-chunk-51c54d02f230814e641806269ec0aa971e3cd53a19c7aa7e07ae35a8ab975760`:

> 10-K filed 2026-02-11:
> Loss Contingencies
> We are currently involved in various claims and legal proceedings. We regularly review the status of each significant matter and assess its potential financial exposure. If the potential loss from any claim or legal proceeding is considered probable and the amount can be reasonably estimated, we accrue a liability for the estimated loss. Significant judgment is required in both the determination of probability and whether an exposure is reasonably estimable. Our judgments are subjective based on the status of the legal or regulatory proceedings, the merits of our defenses and consultation with in-house and outside legal counsel. Because of uncertainties related to these matters, accruals are based only on the best information available at the time. As additional information becomes available, we reassess the potential liability related to pending claims and litigation and may revise our estimates. Due to the inherent uncertainties of the legal and regulatory process in the multiple jurisdictions in which we operate, our judgments may be materially different than the actual outcomes.

Source `sec-chunk:sec-chunk-750307ee75fb3a0b2e098505828a5e1ff95795278f85c082299a26922bf9d3c1`:

> 10-K filed 2026-02-11:
> Litigation
> Liabilities or business limitations resulting from litigation could materially and adversely affect our results of operations.
> We are a defendant in a number of civil litigations and regulatory proceedings and investigations, including among others, those alleging violations of competition and antitrust law and those involving intellectual property claims (as described in Note 19 (Legal and Regulatory Proceedings) to the consolidated financial statements included in Part II, Item 8). In the event we are found liable in any material litigations or proceedings (particularly in a large class-action lawsuit or on the basis of an antitrust claim entitling the plaintiff to treble damages or under which we were jointly and severally liable), we could be subject to significant damages, which could have a material adverse impact on our overall business and results of operations.

label:
note:

---

## 6. CROX:short_thesis_overview.stances[3].reasoning

<!-- claim {"claim_id": "CROX:short_thesis_overview.stances[3].reasoning", "ticker": "CROX", "section": "stances", "text": "No specific evidence is provided for FY2027 EPS, and the consensus range is not directly supported or contradicted by available data.", "evidence_ids": [], "evidence": {"consensus:eps_next_year": "Analyst consensus (code-placed) for eps_next_year, fiscal year 2027, USD_per_share: average=16.099, low=15.2545, high=17.12, analysts=15, growth=0.100593"}} -->

**Claim (stances):** No specific evidence is provided for FY2027 EPS, and the consensus range is not directly supported or contradicted by available data.

Source `consensus:eps_next_year`:

> Analyst consensus (code-placed) for eps_next_year, fiscal year 2027, USD_per_share: average=16.099, low=15.2545, high=17.12, analysts=15, growth=0.100593

label:
note:

---

## 7. JPM:short_thesis_overview.principal_limitations[3]

<!-- claim {"claim_id": "JPM:short_thesis_overview.principal_limitations[3]", "ticker": "JPM", "section": "synthesis", "text": "The impact of macroeconomic factors on mortgage servicing revenue remains speculative without recent filings.", "evidence_ids": ["sec-chunk:sec-chunk-8072b4838b5c073da8a626b41cdaacc8252ea90ce6eea50033ab89556b55440b", "sec-chunk:sec-chunk-10b790e6945c494309d4271a273800f808b6d97a6125e8290813920cc71c1c26", "sec-chunk:sec-chunk-a35d616452e84d00318bcfca0e9cf941e2e2aa37cdcd4c26cc9300b02ac4d85d"], "evidence": {"sec-chunk:sec-chunk-8072b4838b5c073da8a626b41cdaacc8252ea90ce6eea50033ab89556b55440b": "10-K filed 2026-02-13:\n• compressed net interest margins, which could result in lower earnings on JPMorganChase’s investment securities portfolio\n• adverse or unanticipated changes in depositor behavior, which could negatively affect JPMorganChase’s broader asset and liability management strategies, and\n• a reduction in the value of JPMorganChase’s mortgage servicing rights (“MSRs”) asset, resulting in decreased revenues.\nWhen credit spreads widen, it becomes more expensive for JPMorganChase to borrow.\nJPMorganChase’s credit spreads could widen or narrow not only due to events and circumstances that are specific to JPMorganChase but also as a result of general economic and geopolitical events and conditions. Changes in JPMorganChase’s credit spreads could negatively affect its earnings on certain liabilities, such as derivatives, that are recorded at fair value.\nJPMorganChase’s results could be materially affected by market fluctuations and significant changes in the valuation of financial instruments.", "sec-chunk:sec-chunk-10b790e6945c494309d4271a273800f808b6d97a6125e8290813920cc71c1c26": "10-K filed 2026-02-13:\nThe fees that JPMorganChase earns from managing client assets or holding assets under custody for clients could be diminished by declining asset values or other adverse macroeconomic conditions. For example, higher interest rates or a market downturn could affect the valuation of client assets that JPMorganChase manages or holds under custody, resulting in lower revenue from fees that are based on the amount of assets under management or custody. Similarly, adverse macroeconomic or market conditions could prompt outflows from JPMorganChase funds or accounts, or cause clients to invest in products that generate lower revenue. Substantial and unexpected withdrawals from a JPMorganChase fund could also hamper the investment performance of the fund, particularly if the outflows create the need for the fund to dispose of fund assets at disadvantageous times or", "sec-chunk:sec-chunk-a35d616452e84d00318bcfca0e9cf941e2e2aa37cdcd4c26cc9300b02ac4d85d": "10-K filed 2026-02-13:\nUnfavorable market and economic conditions could adversely affect JPMorganChase’s wholesale businesses.\nMarket and economic factors can affect the volume of transactions and advisory engagements for which JPMorganChase is engaged and the related revenue from those activities. These factors could also influence the willingness of other financial institutions and investors to participate in capital markets transactions that JPMorganChase manages.\nFurthermore, any significant and sustained deterioration in market conditions could reduce fee revenue due to lower transaction volumes, including when clients are unwilling or unable to refinance their outstanding debt obligations. Additionally, the profitability of JPMorganChase’s capital markets activities could be impacted if it needs to dispose of portions of credit commitments at a loss or hold larger residual positions in credit commitments that cannot be sold at favorable prices."}} -->

**Claim (synthesis):** The impact of macroeconomic factors on mortgage servicing revenue remains speculative without recent filings.

Source `sec-chunk:sec-chunk-8072b4838b5c073da8a626b41cdaacc8252ea90ce6eea50033ab89556b55440b`:

> 10-K filed 2026-02-13:
> • compressed net interest margins, which could result in lower earnings on JPMorganChase’s investment securities portfolio
> • adverse or unanticipated changes in depositor behavior, which could negatively affect JPMorganChase’s broader asset and liability management strategies, and
> • a reduction in the value of JPMorganChase’s mortgage servicing rights (“MSRs”) asset, resulting in decreased revenues.
> When credit spreads widen, it becomes more expensive for JPMorganChase to borrow.
> JPMorganChase’s credit spreads could widen or narrow not only due to events and circumstances that are specific to JPMorganChase but also as a result of general economic and geopolitical events and conditions. Changes in JPMorganChase’s credit spreads could negatively affect its earnings on certain liabilities, such as derivatives, that are recorded at fair value.
> JPMorganChase’s results could be materially affected by market fluctuations and significant changes in the valuation of financial instruments.

Source `sec-chunk:sec-chunk-10b790e6945c494309d4271a273800f808b6d97a6125e8290813920cc71c1c26`:

> 10-K filed 2026-02-13:
> The fees that JPMorganChase earns from managing client assets or holding assets under custody for clients could be diminished by declining asset values or other adverse macroeconomic conditions. For example, higher interest rates or a market downturn could affect the valuation of client assets that JPMorganChase manages or holds under custody, resulting in lower revenue from fees that are based on the amount of assets under management or custody. Similarly, adverse macroeconomic or market conditions could prompt outflows from JPMorganChase funds or accounts, or cause clients to invest in products that generate lower revenue. Substantial and unexpected withdrawals from a JPMorganChase fund could also hamper the investment performance of the fund, particularly if the outflows create the need for the fund to dispose of fund assets at disadvantageous times or

Source `sec-chunk:sec-chunk-a35d616452e84d00318bcfca0e9cf941e2e2aa37cdcd4c26cc9300b02ac4d85d`:

> 10-K filed 2026-02-13:
> Unfavorable market and economic conditions could adversely affect JPMorganChase’s wholesale businesses.
> Market and economic factors can affect the volume of transactions and advisory engagements for which JPMorganChase is engaged and the related revenue from those activities. These factors could also influence the willingness of other financial institutions and investors to participate in capital markets transactions that JPMorganChase manages.
> Furthermore, any significant and sustained deterioration in market conditions could reduce fee revenue due to lower transaction volumes, including when clients are unwilling or unable to refinance their outstanding debt obligations. Additionally, the profitability of JPMorganChase’s capital markets activities could be impacted if it needs to dispose of portions of credit commitments at a loss or hold larger residual positions in credit commitments that cannot be sold at favorable prices.

label:
note:

---

## 8. NKE:current_catalysts[0]

<!-- claim {"claim_id": "NKE:current_catalysts[0]", "ticker": "NKE", "section": "catalysts", "text": "Pace Program Implementation: NIKE announced the Pace program in October 2026, expected to drive $2.5 billion in annualized savings by fiscal 2031, with $1.3 billion in pre-tax charges, including $0.3 billion recognized in fiscal 2026 and $0.3 billion expected in fiscal 2027. Could lower operating expenses after one-time closure charges but may reduce short-term EPS due to pre-tax charges.", "evidence_ids": ["sec-chunk:sec-chunk-02f3492d916dc6a552008801bd1f5719ad7d6745f4fbdf4e5e9354e7e26a9bb6", "sec-chunk:sec-chunk-7722eefaeb5042495c2463f4dd6d44c8b6e3db40773a9b0e1164e13fa8fc4391"], "evidence": {"sec-chunk:sec-chunk-02f3492d916dc6a552008801bd1f5719ad7d6745f4fbdf4e5e9354e7e26a9bb6": "8-K filed 2026-12-17:\nPace\nIn October 2026, NIKE announced Pace, which is expected to drive approximately $2.5 billion of annualized run-rate savings by fiscal 2031 with benefits beginning in fiscal 2027 and ramping up in fiscal 2029 and fiscal 2030. NIKE expects to incur approximately $1.3 billion in pre-tax charges associated with implementing Pace, which includes $0.3 billion recognized in fiscal 2026 and $0.3 billion expected in fiscal 2027 for severance-related costs.\nThe savings estimate is stated before the expected pre-tax charges described above and any future reinvestment. The expected savings, pre-tax charges and future cash expenditures are estimates and are subject to a number of assumptions, including local law requirements in various jurisdictions. Actual savings, charges and cash expenditures may differ, possibly materially, from these estimates.\nOutlook\nNIKE, Inc. is reaffirming its guidance for fiscal 2027 and continues to expect:\n• Revenues to decline in the high-single digit range.\n• Operating income to decline faster than revenue, resulting in an adjusted operating margin* of approximately 6 percent.\n• Effective tax rate to be in the mid-20 percent range, subject to changes in earnings mix and discrete tax items.\n• Adjusted diluted earnings per share* to be in the range of $1.15 to $1.35, which excludes approximately $0.15 of restructuring expenses related to Pace for fiscal 2027.\n• Shareholder returns of approximately $2.4 billion through dividends.\nConference Call", "sec-chunk:sec-chunk-7722eefaeb5042495c2463f4dd6d44c8b6e3db40773a9b0e1164e13fa8fc4391": "8-K filed 2026-10-01:\nItem 2.05 Costs Associated with Exit or Disposal Activities\nOn October 1, 2026, the Company announced a multi-year enterprise program, which includes and builds upon the previous cost realignment plan announced in March 2026, collectively known as Pace (the \"program\"). The program is intended to enhance productivity, improve organizational effectiveness, and decrease the Company’s cost structure. The program includes initiatives to further optimize the Company’s global supply chain, better align the Company’s organizational structure to support its strategic goals, including through the establishment of a new campus in India and realigning the Company’s operating model into three geographies, as well as further streamlining of the organization to reduce costs.\nThe Board of Directors of the Company approved steps to implement the program, which are expected to result in pre-tax charges of approximately $1.0 billion, which is in addition to approximately $0.3 billion of severance costs recognized in fiscal 2026 in connection with the March 2026 plan. These costs are expected to consist primarily of employee severance and other employee-related costs. The Company expects approximately $0.3 billion to be recognized in fiscal 2027, with the remainder expected to be recognized through fiscal 2031. It is estimated that the majority of the charges will result in future cash expenditures and all charges will be substantially incurred by the end of fiscal 2031, subject to local law requirements."}} -->

**Claim (catalysts):** Pace Program Implementation: NIKE announced the Pace program in October 2026, expected to drive $2.5 billion in annualized savings by fiscal 2031, with $1.3 billion in pre-tax charges, including $0.3 billion recognized in fiscal 2026 and $0.3 billion expected in fiscal 2027. Could lower operating expenses after one-time closure charges but may reduce short-term EPS due to pre-tax charges.

Source `sec-chunk:sec-chunk-02f3492d916dc6a552008801bd1f5719ad7d6745f4fbdf4e5e9354e7e26a9bb6`:

> 8-K filed 2026-12-17:
> Pace
> In October 2026, NIKE announced Pace, which is expected to drive approximately $2.5 billion of annualized run-rate savings by fiscal 2031 with benefits beginning in fiscal 2027 and ramping up in fiscal 2029 and fiscal 2030. NIKE expects to incur approximately $1.3 billion in pre-tax charges associated with implementing Pace, which includes $0.3 billion recognized in fiscal 2026 and $0.3 billion expected in fiscal 2027 for severance-related costs.
> The savings estimate is stated before the expected pre-tax charges described above and any future reinvestment. The expected savings, pre-tax charges and future cash expenditures are estimates and are subject to a number of assumptions, including local law requirements in various jurisdictions. Actual savings, charges and cash expenditures may differ, possibly materially, from these estimates.
> Outlook
> NIKE, Inc. is reaffirming its guidance for fiscal 2027 and continues to expect:
> • Revenues to decline in the high-single digit range.
> • Operating income to decline faster than revenue, resulting in an adjusted operating margin* of approximately 6 percent.
> • Effective tax rate to be in the mid-20 percent range, subject to changes in earnings mix and discrete tax items.
> • Adjusted diluted earnings per share* to be in the range of $1.15 to $1.35, which excludes approximately $0.15 of restructuring expenses related to Pace for fiscal 2027.
> • Shareholder returns of approximately $2.4 billion through dividends.
> Conference Call

Source `sec-chunk:sec-chunk-7722eefaeb5042495c2463f4dd6d44c8b6e3db40773a9b0e1164e13fa8fc4391`:

> 8-K filed 2026-10-01:
> Item 2.05 Costs Associated with Exit or Disposal Activities
> On October 1, 2026, the Company announced a multi-year enterprise program, which includes and builds upon the previous cost realignment plan announced in March 2026, collectively known as Pace (the "program"). The program is intended to enhance productivity, improve organizational effectiveness, and decrease the Company’s cost structure. The program includes initiatives to further optimize the Company’s global supply chain, better align the Company’s organizational structure to support its strategic goals, including through the establishment of a new campus in India and realigning the Company’s operating model into three geographies, as well as further streamlining of the organization to reduce costs.
> The Board of Directors of the Company approved steps to implement the program, which are expected to result in pre-tax charges of approximately $1.0 billion, which is in addition to approximately $0.3 billion of severance costs recognized in fiscal 2026 in connection with the March 2026 plan. These costs are expected to consist primarily of employee severance and other employee-related costs. The Company expects approximately $0.3 billion to be recognized in fiscal 2027, with the remainder expected to be recognized through fiscal 2031. It is estimated that the majority of the charges will result in future cash expenditures and all charges will be substantially incurred by the end of fiscal 2031, subject to local law requirements.

label:
note:

---

## 9. NVDA:market_expectations.guidance[1]

<!-- claim {"claim_id": "NVDA:market_expectations.guidance[1]", "ticker": "NVDA", "section": "guidance", "text": "third quarter of fiscal year 2027, revenue: Data Center revenue was $107.6 billion, up 110% from a year ago and up 21% sequentially.", "evidence_ids": ["sec-chunk:sec-chunk-bb2d95066c4b9aa106a0824744627288992f4b3537f824282efe3d3547880224"], "evidence": {"sec-chunk:sec-chunk-bb2d95066c4b9aa106a0824744627288992f4b3537f824282efe3d3547880224": "10-Q filed 2026-12-09:\n(1) In the first quarter of fiscal year 2027, we changed our presentation of revenue by market platform, and the comparable periods were recast.\n(2) During the second quarter of fiscal year 2027, we reclassified a company from ACIE to Hyperscale due to a change in its business model and recast the prior period revenue associated with this company.\nRevenue was $115.8 billion, up 103% from a year ago and up 20% sequentially.\nData Center revenue was $107.6 billion, up 110% from a year ago and up 21% sequentially. Our Hyperscale and AI Clouds, Industrial, & Enterprise revenue by market platforms both grew substantially, driven by the introduction of our Rubin infrastructure, our fastest architecture ramp ever, standalone Vera CPUs, and the continued growth of Blackwell Ultra. Data Center Hopper products revenue to China during the quarter were $2.4 billion.\nEdge Computing revenue was $8.2 billion, up 42% from a year ago and up 14% sequentially. Strong Blackwell workstation sales and edge compute for Physical AI applications drove the increases, while higher memory and system prices continue to affect consumer PC demand.\nGross margin increased from a year ago on improved mix from Blackwell Ultra. Gross margin decreased slightly sequentially, reflecting the initial Rubin ramp.\nOperating expenses were up 57% from a year ago and up 9% sequentially. These increases were driven by higher compute infrastructure and employee compensation and benefits costs."}} -->

**Claim (guidance):** third quarter of fiscal year 2027, revenue: Data Center revenue was $107.6 billion, up 110% from a year ago and up 21% sequentially.

Source `sec-chunk:sec-chunk-bb2d95066c4b9aa106a0824744627288992f4b3537f824282efe3d3547880224`:

> 10-Q filed 2026-12-09:
> (1) In the first quarter of fiscal year 2027, we changed our presentation of revenue by market platform, and the comparable periods were recast.
> (2) During the second quarter of fiscal year 2027, we reclassified a company from ACIE to Hyperscale due to a change in its business model and recast the prior period revenue associated with this company.
> Revenue was $115.8 billion, up 103% from a year ago and up 20% sequentially.
> Data Center revenue was $107.6 billion, up 110% from a year ago and up 21% sequentially. Our Hyperscale and AI Clouds, Industrial, & Enterprise revenue by market platforms both grew substantially, driven by the introduction of our Rubin infrastructure, our fastest architecture ramp ever, standalone Vera CPUs, and the continued growth of Blackwell Ultra. Data Center Hopper products revenue to China during the quarter were $2.4 billion.
> Edge Computing revenue was $8.2 billion, up 42% from a year ago and up 14% sequentially. Strong Blackwell workstation sales and edge compute for Physical AI applications drove the increases, while higher memory and system prices continue to affect consumer PC demand.
> Gross margin increased from a year ago on improved mix from Blackwell Ultra. Gross margin decreased slightly sequentially, reflecting the initial Rubin ramp.
> Operating expenses were up 57% from a year ago and up 9% sequentially. These increases were driven by higher compute infrastructure and employee compensation and benefits costs.

label:
note:

---

## 10. CVX:asset_overview.business_description

<!-- claim {"claim_id": "CVX:asset_overview.business_description", "ticker": "CVX", "section": "overview", "text": "Chevron Corporation is an integrated energy company that explores for, produces, and sells crude oil, natural gas, and liquefied natural gas (LNG) globally. It also refines crude oil into petroleum products, markets refined products and lubricants, and operates petrochemical manufacturing facilities. The company earns revenue through the sale of these energy products and services to consumers, industrial users, and other businesses worldwide.", "evidence_ids": ["sec-chunk:sec-chunk-ffc5aaf612f9b95aa62e33c9664e70d507cd5e7204552d13839f49830353e54b"], "evidence": {"sec-chunk:sec-chunk-ffc5aaf612f9b95aa62e33c9664e70d507cd5e7204552d13839f49830353e54b": "10-K filed 2026-02-24:\nNote 14\nOperating Segments and Geographic Data\nAlthough each subsidiary of Chevron is responsible for its own affairs, Chevron Corporation manages its investments in these subsidiaries and their affiliates. The investments are grouped into two business segments, Upstream and Downstream, representing the company’s “reportable segments” and “operating segments.” Upstream operations consist primarily of exploring for, developing, producing and transporting crude oil and natural gas; liquefaction, transportation and regasification associated with LNG; transporting crude oil by major international oil export pipelines; processing, transporting, storage and marketing of natural gas; carbon capture and storage; and a gas-to-liquids plant. Downstream operations consist primarily of refining of crude oil into petroleum products; marketing of crude oil, refined products, and lubricants; manufacturing and marketing of renewable fuels; transporting of crude oil and refined products by pipeline, marine vessel, motor equipment and rail car; and manufacturing and marketing of commodity petrochemicals, plastics for industrial uses, and fuel and lubricant additives. “All Other” activities of the company include worldwide cash management and debt financing activities, corporate administrative functions, insurance operations, real estate activities, and technology activities.\nThe company’s segments are managed by “segment managers” who report to the “chief operating decision maker” (CODM), which is comprised of the company’s Executive Committee."}} -->

**Claim (overview):** Chevron Corporation is an integrated energy company that explores for, produces, and sells crude oil, natural gas, and liquefied natural gas (LNG) globally. It also refines crude oil into petroleum products, markets refined products and lubricants, and operates petrochemical manufacturing facilities. The company earns revenue through the sale of these energy products and services to consumers, industrial users, and other businesses worldwide.

Source `sec-chunk:sec-chunk-ffc5aaf612f9b95aa62e33c9664e70d507cd5e7204552d13839f49830353e54b`:

> 10-K filed 2026-02-24:
> Note 14
> Operating Segments and Geographic Data
> Although each subsidiary of Chevron is responsible for its own affairs, Chevron Corporation manages its investments in these subsidiaries and their affiliates. The investments are grouped into two business segments, Upstream and Downstream, representing the company’s “reportable segments” and “operating segments.” Upstream operations consist primarily of exploring for, developing, producing and transporting crude oil and natural gas; liquefaction, transportation and regasification associated with LNG; transporting crude oil by major international oil export pipelines; processing, transporting, storage and marketing of natural gas; carbon capture and storage; and a gas-to-liquids plant. Downstream operations consist primarily of refining of crude oil into petroleum products; marketing of crude oil, refined products, and lubricants; manufacturing and marketing of renewable fuels; transporting of crude oil and refined products by pipeline, marine vessel, motor equipment and rail car; and manufacturing and marketing of commodity petrochemicals, plastics for industrial uses, and fuel and lubricant additives. “All Other” activities of the company include worldwide cash management and debt financing activities, corporate administrative functions, insurance operations, real estate activities, and technology activities.
> The company’s segments are managed by “segment managers” who report to the “chief operating decision maker” (CODM), which is comprised of the company’s Executive Committee.

label:
note:

---

## 11. KOSS:current_position.business_health.summary

<!-- claim {"claim_id": "KOSS:current_position.business_health.summary", "ticker": "KOSS", "section": "position", "text": "Revenue grew 3.1% in FY2026, but operating margin was -11.6%. Free cash flow was $122,721, with a 0.9% margin. Net debt data is unavailable.", "evidence_ids": ["sec-fact:0000056701:us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax:USD:2025-07-01:2026-06-30:0000056701-26-000034", "sec-fact:0000056701:us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax:USD:2024-07-01:2025-06-30:0000056701-26-000034", "sec-fact:0000056701:us-gaap:OperatingIncomeLoss:USD:2025-07-01:2026-06-30:0000056701-26-000034", "sec-fact:0000056701:us-gaap:NetCashProvidedByUsedInOperatingActivities:USD:2025-07-01:2026-06-30:0000056701-26-000034", "sec-fact:0000056701:us-gaap:PaymentsToAcquirePropertyPlantAndEquipment:USD:2025-07-01:2026-06-30:0000056701-26-000034"], "evidence": {"sec-fact:0000056701:us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax:USD:2025-07-01:2026-06-30:0000056701-26-000034": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax 2025-07-01 to 2026-06-30: 13,020,773.00 USD (filed 2026-08-28)\nCode-computed figures that use this fact:\n- revenue_growth_latest_fiscal_year (2026-06-30): value=0.0314162\n- operating_margin_latest_fiscal_year (2026-06-30): value=-0.116157\n- free_cash_flow_margin_latest_fiscal_year (2026-06-30): value=0.00942502\n- reported_revenue_growth_last_year (FY2026 vs FY2025): value=0.0314162\n- points: fiscal_year=2026, revenue=1.30208e+07, growth=0.0314162", "sec-fact:0000056701:us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax:USD:2024-07-01:2025-06-30:0000056701-26-000034": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax 2024-07-01 to 2025-06-30: 12,624,170.00 USD (filed 2026-08-28)\nCode-computed figures that use this fact:\n- revenue_growth_latest_fiscal_year (2026-06-30): value=0.0314162\n- reported_revenue_growth_last_year (FY2026 vs FY2025): value=0.0314162\n- points: fiscal_year=2025, revenue=1.26242e+07, growth=0.0292784", "sec-fact:0000056701:us-gaap:OperatingIncomeLoss:USD:2025-07-01:2026-06-30:0000056701-26-000034": "SEC Company Facts us-gaap:OperatingIncomeLoss 2025-07-01 to 2026-06-30: -1,512,451.00 USD (filed 2026-08-28)\nCode-computed figures that use this fact:\n- operating_margin_latest_fiscal_year (2026-06-30): value=-0.116157", "sec-fact:0000056701:us-gaap:NetCashProvidedByUsedInOperatingActivities:USD:2025-07-01:2026-06-30:0000056701-26-000034": "SEC Company Facts us-gaap:NetCashProvidedByUsedInOperatingActivities 2025-07-01 to 2026-06-30: 439,207.00 USD (filed 2026-08-28)\nCode-computed figures that use this fact:\n- free_cash_flow_latest_fiscal_year (2026-06-30): value=122721\n- free_cash_flow_margin_latest_fiscal_year (2026-06-30): value=0.00942502", "sec-fact:0000056701:us-gaap:PaymentsToAcquirePropertyPlantAndEquipment:USD:2025-07-01:2026-06-30:0000056701-26-000034": "SEC Company Facts us-gaap:PaymentsToAcquirePropertyPlantAndEquipment 2025-07-01 to 2026-06-30: 316,486.00 USD (filed 2026-08-28)\nCode-computed figures that use this fact:\n- free_cash_flow_latest_fiscal_year (2026-06-30): value=122721\n- free_cash_flow_margin_latest_fiscal_year (2026-06-30): value=0.00942502"}} -->

**Claim (position):** Revenue grew 3.1% in FY2026, but operating margin was -11.6%. Free cash flow was $122,721, with a 0.9% margin. Net debt data is unavailable.

Source `sec-fact:0000056701:us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax:USD:2025-07-01:2026-06-30:0000056701-26-000034`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax 2025-07-01 to 2026-06-30: 13,020,773.00 USD (filed 2026-08-28)
> Code-computed figures that use this fact:
> - revenue_growth_latest_fiscal_year (2026-06-30): value=0.0314162
> - operating_margin_latest_fiscal_year (2026-06-30): value=-0.116157
> - free_cash_flow_margin_latest_fiscal_year (2026-06-30): value=0.00942502
> - reported_revenue_growth_last_year (FY2026 vs FY2025): value=0.0314162
> - points: fiscal_year=2026, revenue=1.30208e+07, growth=0.0314162

Source `sec-fact:0000056701:us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax:USD:2024-07-01:2025-06-30:0000056701-26-000034`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax 2024-07-01 to 2025-06-30: 12,624,170.00 USD (filed 2026-08-28)
> Code-computed figures that use this fact:
> - revenue_growth_latest_fiscal_year (2026-06-30): value=0.0314162
> - reported_revenue_growth_last_year (FY2026 vs FY2025): value=0.0314162
> - points: fiscal_year=2025, revenue=1.26242e+07, growth=0.0292784

Source `sec-fact:0000056701:us-gaap:OperatingIncomeLoss:USD:2025-07-01:2026-06-30:0000056701-26-000034`:

> SEC Company Facts us-gaap:OperatingIncomeLoss 2025-07-01 to 2026-06-30: -1,512,451.00 USD (filed 2026-08-28)
> Code-computed figures that use this fact:
> - operating_margin_latest_fiscal_year (2026-06-30): value=-0.116157

Source `sec-fact:0000056701:us-gaap:NetCashProvidedByUsedInOperatingActivities:USD:2025-07-01:2026-06-30:0000056701-26-000034`:

> SEC Company Facts us-gaap:NetCashProvidedByUsedInOperatingActivities 2025-07-01 to 2026-06-30: 439,207.00 USD (filed 2026-08-28)
> Code-computed figures that use this fact:
> - free_cash_flow_latest_fiscal_year (2026-06-30): value=122721
> - free_cash_flow_margin_latest_fiscal_year (2026-06-30): value=0.00942502

Source `sec-fact:0000056701:us-gaap:PaymentsToAcquirePropertyPlantAndEquipment:USD:2025-07-01:2026-06-30:0000056701-26-000034`:

> SEC Company Facts us-gaap:PaymentsToAcquirePropertyPlantAndEquipment 2025-07-01 to 2026-06-30: 316,486.00 USD (filed 2026-08-28)
> Code-computed figures that use this fact:
> - free_cash_flow_latest_fiscal_year (2026-06-30): value=122721
> - free_cash_flow_margin_latest_fiscal_year (2026-06-30): value=0.00942502

label:
note:

---

## 12. INTC:thesis_risks_and_invalidation.risks[4]

<!-- claim {"claim_id": "INTC:thesis_risks_and_invalidation.risks[4]", "ticker": "INTC", "section": "risks", "text": "Cybersecurity and data protection risks could lead to fines, operational disruptions, or reputational harm.", "evidence_ids": ["sec-chunk:sec-chunk-753a35f564151496708afa110d94d95d4690450f70bbbd0c7db6ea11cf475d45"], "evidence": {"sec-chunk:sec-chunk-753a35f564151496708afa110d94d95d4690450f70bbbd0c7db6ea11cf475d45": "10-K filed 2026-01-22:\nWe are required to comply with stringent, complex and evolving laws, rules, regulations and standards in many jurisdictions, as well as contractual obligations, relating to cybersecurity, data protection and privacy. Any failure or perceived failure by us to so comply, or any compromise of security that results in unauthorized access to, or unauthorized loss, destruction, use, modification, acquisition, disclosure, release or transfer of personal data, may result in our having to modify or cease certain operations or practices; the expenditure of substantial costs, time and other resources; legal proceedings or actions against us (including class action lawsuits); or governmental investigations or fines.\nWe are subject to IP risks, including related litigation and regulatory proceedings.\nWe cannot always protect our IP or enforce our IP rights.\nWe regard our patents, copyrights, trade secrets and other IP rights as important to the success of our business.\nWe rely on IP law—as well as confidentiality and licensing agreements with our customers, employees, technology development partners and others—to protect our IP and IP rights.\nOur ability to enforce these rights is subject to general litigation risks, as well as uncertainty as to the enforceability of our IP rights in various countries and other geopolitical factors.\nWe are not always able to obtain protection for our IP or enforce or protect our IP rights.\nWhen we seek to enforce our rights, we may be subject to claims that our IP rights are invalid, not enforceable or licensed to an opposing party."}} -->

**Claim (risks):** Cybersecurity and data protection risks could lead to fines, operational disruptions, or reputational harm.

Source `sec-chunk:sec-chunk-753a35f564151496708afa110d94d95d4690450f70bbbd0c7db6ea11cf475d45`:

> 10-K filed 2026-01-22:
> We are required to comply with stringent, complex and evolving laws, rules, regulations and standards in many jurisdictions, as well as contractual obligations, relating to cybersecurity, data protection and privacy. Any failure or perceived failure by us to so comply, or any compromise of security that results in unauthorized access to, or unauthorized loss, destruction, use, modification, acquisition, disclosure, release or transfer of personal data, may result in our having to modify or cease certain operations or practices; the expenditure of substantial costs, time and other resources; legal proceedings or actions against us (including class action lawsuits); or governmental investigations or fines.
> We are subject to IP risks, including related litigation and regulatory proceedings.
> We cannot always protect our IP or enforce our IP rights.
> We regard our patents, copyrights, trade secrets and other IP rights as important to the success of our business.
> We rely on IP law—as well as confidentiality and licensing agreements with our customers, employees, technology development partners and others—to protect our IP and IP rights.
> Our ability to enforce these rights is subject to general litigation risks, as well as uncertainty as to the enforceability of our IP rights in various countries and other geopolitical factors.
> We are not always able to obtain protection for our IP or enforce or protect our IP rights.
> When we seek to enforce our rights, we may be subject to claims that our IP rights are invalid, not enforceable or licensed to an opposing party.

label:
note:

---

## 13. UNH:short_thesis_overview.stances[2].reasoning

<!-- claim {"claim_id": "UNH:short_thesis_overview.stances[2].reasoning", "ticker": "UNH", "section": "stances", "text": "Management guidance for FY2026 net earnings is ~$19.40 (midpoint -6.2% vs consensus) [E5], and the 19% YoY medical cost increase [E4] reduced operating income despite revenue growth.", "evidence_ids": ["sec-chunk:sec-chunk-c310dd7ade9482156d1647151283854659b1652592d8395dad9baccfeb330451", "sec-chunk:sec-chunk-68af2500ded476b7f0446c5b0aba732c6a33d8ffdc5931ba852823e2eb6a4997"], "evidence": {"sec-chunk:sec-chunk-c310dd7ade9482156d1647151283854659b1652592d8395dad9baccfeb330451": "8-K filed 2026-12-15:\nItem 7.01 Regulation FD Disclosure.\nAs previously announced, UnitedHealth Group Incorporated (the “Company”) will host its 2026 Enterprise Summit on Wednesday, December 16, 2026. The Company will discuss its projected 2026 results at the summit and now expects 2026 net earnings of ~$19.40 per share and adjusted net earnings of ~$20.75 per share. The Company will also introduce its 2027 outlook, which includes revenues greater than $457 billion, net earnings greater than $22.30 per share and adjusted net earnings greater than $23.50 per share. Cash flows from operations are expected to be greater than $25 billion.\nThe Company will livestream the presentation and management question-and-answer portion of the summit beginning at 8:00 a.m. EST on its Investor Relations page at www.unitedhealthgroup.com, with meeting materials available beginning at 6:30 a.m. EST. A replay of the conference will be available on the Company web site.", "sec-chunk:sec-chunk-68af2500ded476b7f0446c5b0aba732c6a33d8ffdc5931ba852823e2eb6a4997": "10-K filed 2026-03-02:\n(in millions, except percentages and per share data) | For the Years Ended December 31, | Change\n2025 | 2024 | 2023 | 2025 vs. 2024\nRevenues:\nPremiums | $ | 352,229 | $ | 308,810 | $ | 290,827 | $ | 43,419 | 14 | %\nProducts | 53,380 | 50,226 | 42,583 | 3,154 | 6\nServices | 38,038 | 36,040 | 34,123 | 1,998 | 6\nInvestment and other income | 3,920 | 5,202 | 4,089 | (1,282) | (25)\nTotal revenues | 447,567 | 400,278 | 371,622 | 47,289 | 12\nOperating costs:\nMedical costs | 313,995 | 264,185 | 241,894 | 49,810 | 19\nOperating costs | 59,592 | 53,013 | 54,628 | 6,579 | 12\nCost of products sold | 50,655 | 46,694 | 38,770 | 3,961 | 8\nDepreciation and amortization | 4,361 | 4,099 | 3,972 | 262 | 6\nTotal operating costs | 428,603 | 367,991 | 339,264 | 60,612 | 16\nEarnings from operations | 18,964 | 32,287 | 32,358 | (13,323) | (41)\nInterest expense | (4,002) | (3,906) | (3,246) | (96) | 2\nLoss on sale of subsidiary and subsidiaries held for sale | (265) | (8,310) | — | 8,045 | (97)\nEarnings before income taxes | 14,697 | 20,071 | 29,112 | (5,374) | (27)\nProvision for income taxes | (1,890) | (4,829) | (5,968) | 2,939 | (61)", "consensus:eps_current_year": "Analyst consensus (code-placed) for eps_current_year, fiscal year 2026, USD_per_share: average=20.6886, low=20.5, high=20.98, analysts=26, growth=0.265358"}} -->

**Claim (stances):** Management guidance for FY2026 net earnings is ~$19.40 (midpoint -6.2% vs consensus) [E5], and the 19% YoY medical cost increase [E4] reduced operating income despite revenue growth.

Source `sec-chunk:sec-chunk-c310dd7ade9482156d1647151283854659b1652592d8395dad9baccfeb330451`:

> 8-K filed 2026-12-15:
> Item 7.01 Regulation FD Disclosure.
> As previously announced, UnitedHealth Group Incorporated (the “Company”) will host its 2026 Enterprise Summit on Wednesday, December 16, 2026. The Company will discuss its projected 2026 results at the summit and now expects 2026 net earnings of ~$19.40 per share and adjusted net earnings of ~$20.75 per share. The Company will also introduce its 2027 outlook, which includes revenues greater than $457 billion, net earnings greater than $22.30 per share and adjusted net earnings greater than $23.50 per share. Cash flows from operations are expected to be greater than $25 billion.
> The Company will livestream the presentation and management question-and-answer portion of the summit beginning at 8:00 a.m. EST on its Investor Relations page at www.unitedhealthgroup.com, with meeting materials available beginning at 6:30 a.m. EST. A replay of the conference will be available on the Company web site.

Source `sec-chunk:sec-chunk-68af2500ded476b7f0446c5b0aba732c6a33d8ffdc5931ba852823e2eb6a4997`:

> 10-K filed 2026-03-02:
> (in millions, except percentages and per share data) | For the Years Ended December 31, | Change
> 2025 | 2024 | 2023 | 2025 vs. 2024
> Revenues:
> Premiums | $ | 352,229 | $ | 308,810 | $ | 290,827 | $ | 43,419 | 14 | %
> Products | 53,380 | 50,226 | 42,583 | 3,154 | 6
> Services | 38,038 | 36,040 | 34,123 | 1,998 | 6
> Investment and other income | 3,920 | 5,202 | 4,089 | (1,282) | (25)
> Total revenues | 447,567 | 400,278 | 371,622 | 47,289 | 12
> Operating costs:
> Medical costs | 313,995 | 264,185 | 241,894 | 49,810 | 19
> Operating costs | 59,592 | 53,013 | 54,628 | 6,579 | 12
> Cost of products sold | 50,655 | 46,694 | 38,770 | 3,961 | 8
> Depreciation and amortization | 4,361 | 4,099 | 3,972 | 262 | 6
> Total operating costs | 428,603 | 367,991 | 339,264 | 60,612 | 16
> Earnings from operations | 18,964 | 32,287 | 32,358 | (13,323) | (41)
> Interest expense | (4,002) | (3,906) | (3,246) | (96) | 2
> Loss on sale of subsidiary and subsidiaries held for sale | (265) | (8,310) | — | 8,045 | (97)
> Earnings before income taxes | 14,697 | 20,071 | 29,112 | (5,374) | (27)
> Provision for income taxes | (1,890) | (4,829) | (5,968) | 2,939 | (61)

Source `consensus:eps_current_year`:

> Analyst consensus (code-placed) for eps_current_year, fiscal year 2026, USD_per_share: average=20.6886, low=20.5, high=20.98, analysts=26, growth=0.265358

label:
note:

---

## 14. AAPL:short_thesis_overview.principal_limitations[0]

<!-- claim {"claim_id": "AAPL:short_thesis_overview.principal_limitations[0]", "ticker": "AAPL", "section": "synthesis", "text": "Filings lack detailed revenue breakdowns by customer or region, limiting assessment of concentration risks.", "evidence_ids": ["sec-chunk:sec-chunk-695fc6865d2a829526e8bca22cc281548bf86f2fbc566e32276ab11aed9c1d3a"], "evidence": {"sec-chunk:sec-chunk-695fc6865d2a829526e8bca22cc281548bf86f2fbc566e32276ab11aed9c1d3a": "10-K filed 2026-11-03:\nThird-party developers may also engage in fraudulent, deceptive or illegal conduct that could harm the Company’s business, customers and reputation. Despite the Company’s significant investment in review processes, security measures and other controls designed to prevent abuse of its platforms, some third-party developers have engaged, and may in the future engage, in fraudulent activity or other illegal or improper behavior and the Company may not be able to timely or effectively prevent, detect or remediate such conduct. These risks may be exacerbated by the use of artificial intelligence by bad actors seeking to circumvent the Company’s review processes, security measures and other controls. Any such conduct, or the perception that the Company has failed to adequately prevent, detect or respond to such risks, could damage customer trust and the Company’s brand and reputation, result in a decline in customer use of the Company’s products and services, and subject the Company to litigation, regulatory investigations, fines or other legal liability.\nAny of the foregoing can materially adversely affect the Company’s business, reputation, revenue, gross margin, results of operations, financial condition and stock price.\nThe Company may be unable to obtain or create digital content that appeals to the Company’s customers or to make such content available on commercially reasonable terms."}} -->

**Claim (synthesis):** Filings lack detailed revenue breakdowns by customer or region, limiting assessment of concentration risks.

Source `sec-chunk:sec-chunk-695fc6865d2a829526e8bca22cc281548bf86f2fbc566e32276ab11aed9c1d3a`:

> 10-K filed 2026-11-03:
> Third-party developers may also engage in fraudulent, deceptive or illegal conduct that could harm the Company’s business, customers and reputation. Despite the Company’s significant investment in review processes, security measures and other controls designed to prevent abuse of its platforms, some third-party developers have engaged, and may in the future engage, in fraudulent activity or other illegal or improper behavior and the Company may not be able to timely or effectively prevent, detect or remediate such conduct. These risks may be exacerbated by the use of artificial intelligence by bad actors seeking to circumvent the Company’s review processes, security measures and other controls. Any such conduct, or the perception that the Company has failed to adequately prevent, detect or respond to such risks, could damage customer trust and the Company’s brand and reputation, result in a decline in customer use of the Company’s products and services, and subject the Company to litigation, regulatory investigations, fines or other legal liability.
> Any of the foregoing can materially adversely affect the Company’s business, reputation, revenue, gross margin, results of operations, financial condition and stock price.
> The Company may be unable to obtain or create digital content that appeals to the Company’s customers or to make such content available on commercially reasonable terms.

label:
note:

---

## 15. WING:current_catalysts[0]

<!-- claim {"claim_id": "WING:current_catalysts[0]", "ticker": "WING", "section": "catalysts", "text": "Restructuring charges: Certain restructuring charges related to corporate realignment announced on January 13, 2026. Could negatively impact earnings per share due to one-time charges.", "evidence_ids": ["sec-chunk:sec-chunk-1414d5e3bc78fd78a0d77d14bf3682cb1e4a23edba12b6e170ae723dd38ba1d9"], "evidence": {"sec-chunk:sec-chunk-1414d5e3bc78fd78a0d77d14bf3682cb1e4a23edba12b6e170ae723dd38ba1d9": "10-Q filed 2026-10-28:\n(e) Represents amortization associated with capitalized cloud computing costs related to our system implementation, which are included in Selling, general and administrative on the Consolidated Statements of Comprehensive Income.\n(f) Represents certain restructuring charges related to corporate realignment announced on January 13, 2026.\n(g) Represents the tax effect of the aforementioned adjustments to reflect corporate income taxes at an assumed effective tax rate of 24% for the thirteen and thirty-nine weeks ended September 26, 2026, which includes provisions for U.S. federal income taxes, and assumes the respective statutory rates for applicable state and local jurisdictions.\n21"}} -->

**Claim (catalysts):** Restructuring charges: Certain restructuring charges related to corporate realignment announced on January 13, 2026. Could negatively impact earnings per share due to one-time charges.

Source `sec-chunk:sec-chunk-1414d5e3bc78fd78a0d77d14bf3682cb1e4a23edba12b6e170ae723dd38ba1d9`:

> 10-Q filed 2026-10-28:
> (e) Represents amortization associated with capitalized cloud computing costs related to our system implementation, which are included in Selling, general and administrative on the Consolidated Statements of Comprehensive Income.
> (f) Represents certain restructuring charges related to corporate realignment announced on January 13, 2026.
> (g) Represents the tax effect of the aforementioned adjustments to reflect corporate income taxes at an assumed effective tax rate of 24% for the thirteen and thirty-nine weeks ended September 26, 2026, which includes provisions for U.S. federal income taxes, and assumes the respective statutory rates for applicable state and local jurisdictions.
> 21

label:
note:

---

## 16. NKE:market_expectations.guidance[4]

<!-- claim {"claim_id": "NKE:market_expectations.guidance[4]", "ticker": "NKE", "section": "guidance", "text": "fiscal 2031, eps: adjusted EPS of $3.00 to $3.50", "evidence_ids": ["sec-chunk:sec-chunk-934c5ec2db7d281732581a33079d38f0567cfa9192015102f61efff5af1fe8b1"], "evidence": {"sec-chunk:sec-chunk-934c5ec2db7d281732581a33079d38f0567cfa9192015102f61efff5af1fe8b1": "8-K filed 2026-11-17:\nNIKE, Inc. Announces Full Stride Ahead Strategy and 2031 Financial Framework at Investor Day\n• Introduces Full Stride Ahead, NIKE's strategy to get closer to athletes* and deliver sustainable, profitable growth\n• Reaffirms fiscal 2027 financial guidance\n• Establishes 2031 financial framework targeting approximately $5 billion in incremental revenue growth, with fiscal 2027 as the base, and operating margins** of 12-14% and adjusted EPS(1) of $3.00 to $3.50 by the end of fiscal 2031\n• Expects approximately $12 billion of cumulative capital returns through dividends to shareholders from fiscal 2027 through fiscal 2031\n• Unveils next generation of innovation across Performance Sports and Sportswear\nBEAVERTON, Ore., November 17, 2026 — NIKE, Inc. (NYSE: NKE) today will host its 2026 Investor Day at the Philip H. Knight Campus in Beaverton, Oregon, at 8:30 a.m. PT. The Company will introduce Full Stride Ahead, its strategy to get closer to athletes and focus resources on the greatest opportunities for long-term growth. NIKE will also outline its 2031 financial framework."}} -->

**Claim (guidance):** fiscal 2031, eps: adjusted EPS of $3.00 to $3.50

Source `sec-chunk:sec-chunk-934c5ec2db7d281732581a33079d38f0567cfa9192015102f61efff5af1fe8b1`:

> 8-K filed 2026-11-17:
> NIKE, Inc. Announces Full Stride Ahead Strategy and 2031 Financial Framework at Investor Day
> • Introduces Full Stride Ahead, NIKE's strategy to get closer to athletes* and deliver sustainable, profitable growth
> • Reaffirms fiscal 2027 financial guidance
> • Establishes 2031 financial framework targeting approximately $5 billion in incremental revenue growth, with fiscal 2027 as the base, and operating margins** of 12-14% and adjusted EPS(1) of $3.00 to $3.50 by the end of fiscal 2031
> • Expects approximately $12 billion of cumulative capital returns through dividends to shareholders from fiscal 2027 through fiscal 2031
> • Unveils next generation of innovation across Performance Sports and Sportswear
> BEAVERTON, Ore., November 17, 2026 — NIKE, Inc. (NYSE: NKE) today will host its 2026 Investor Day at the Philip H. Knight Campus in Beaverton, Oregon, at 8:30 a.m. PT. The Company will introduce Full Stride Ahead, its strategy to get closer to athletes and focus resources on the greatest opportunities for long-term growth. NIKE will also outline its 2031 financial framework.

label:
note:

---

## 17. TSM:asset_overview.business_description

<!-- claim {"claim_id": "TSM:asset_overview.business_description", "ticker": "TSM", "section": "overview", "text": "No evidence provided to describe the company's business activities, products, customers, or revenue generation methods.", "evidence_ids": [], "evidence": {}} -->

**Claim (overview):** No evidence provided to describe the company's business activities, products, customers, or revenue generation methods.

Source `-`:

> (no source cited)

label:
note:

---

## 18. CAT:current_position.recent_changes.summary

<!-- claim {"claim_id": "CAT:current_position.recent_changes.summary", "ticker": "CAT", "section": "position", "text": "Third-quarter FY2026 revenue grew 17.3% (F11, F12), operating income grew 38.1% (F1, F2), and operating margin rose to 20.4% (F1, F11). Net income grew 42.9% (F13, F14).", "evidence_ids": ["sec-fact:0000018230:us-gaap:Revenues:USD:2026-07-01:2026-09-30:0000018230-26-000057", "sec-fact:0000018230:us-gaap:Revenues:USD:2025-07-01:2025-09-30:0000018230-26-000057", "sec-fact:0000018230:us-gaap:OperatingIncomeLoss:USD:2026-07-01:2026-09-30:0000018230-26-000057", "sec-fact:0000018230:us-gaap:OperatingIncomeLoss:USD:2025-07-01:2025-09-30:0000018230-26-000057", "sec-fact:0000018230:us-gaap:ProfitLoss:USD:2026-07-01:2026-09-30:0000018230-26-000057", "sec-fact:0000018230:us-gaap:ProfitLoss:USD:2025-07-01:2025-09-30:0000018230-26-000057"], "evidence": {"sec-fact:0000018230:us-gaap:Revenues:USD:2026-07-01:2026-09-30:0000018230-26-000057": "SEC Company Facts us-gaap:Revenues 2026-07-01 to 2026-09-30: 20,682,000,000.00 USD (filed 2026-11-04)\nCode-computed figures that use this fact:\n- quarter_revenue_growth_year_over_year (2026-09-30): value=0.172582\n- quarter_operating_margin (2026-09-30): value=0.203752", "sec-fact:0000018230:us-gaap:Revenues:USD:2025-07-01:2025-09-30:0000018230-26-000057": "SEC Company Facts us-gaap:Revenues 2025-07-01 to 2025-09-30: 17,638,000,000.00 USD (filed 2026-11-04)\nCode-computed figures that use this fact:\n- quarter_revenue_growth_year_over_year (2026-09-30): value=0.172582\n- quarter_operating_margin_prior_year (2025-09-30): value=0.173035", "sec-fact:0000018230:us-gaap:OperatingIncomeLoss:USD:2026-07-01:2026-09-30:0000018230-26-000057": "SEC Company Facts us-gaap:OperatingIncomeLoss 2026-07-01 to 2026-09-30: 4,214,000,000.00 USD (filed 2026-11-04)\nCode-computed figures that use this fact:\n- quarter_operating_income_growth_year_over_year (2026-09-30): value=0.380734\n- quarter_operating_margin (2026-09-30): value=0.203752", "sec-fact:0000018230:us-gaap:OperatingIncomeLoss:USD:2025-07-01:2025-09-30:0000018230-26-000057": "SEC Company Facts us-gaap:OperatingIncomeLoss 2025-07-01 to 2025-09-30: 3,052,000,000.00 USD (filed 2026-11-04)\nCode-computed figures that use this fact:\n- quarter_operating_income_growth_year_over_year (2026-09-30): value=0.380734\n- quarter_operating_margin_prior_year (2025-09-30): value=0.173035", "sec-fact:0000018230:us-gaap:ProfitLoss:USD:2026-07-01:2026-09-30:0000018230-26-000057": "SEC Company Facts us-gaap:ProfitLoss 2026-07-01 to 2026-09-30: 3,286,000,000.00 USD (filed 2026-11-04)\nCode-computed figures that use this fact:\n- quarter_net_income_growth_year_over_year (2026-09-30): value=0.429317", "sec-fact:0000018230:us-gaap:ProfitLoss:USD:2025-07-01:2025-09-30:0000018230-26-000057": "SEC Company Facts us-gaap:ProfitLoss 2025-07-01 to 2025-09-30: 2,299,000,000.00 USD (filed 2026-11-04)\nCode-computed figures that use this fact:\n- quarter_net_income_growth_year_over_year (2026-09-30): value=0.429317"}} -->

**Claim (position):** Third-quarter FY2026 revenue grew 17.3% (F11, F12), operating income grew 38.1% (F1, F2), and operating margin rose to 20.4% (F1, F11). Net income grew 42.9% (F13, F14).

Source `sec-fact:0000018230:us-gaap:Revenues:USD:2026-07-01:2026-09-30:0000018230-26-000057`:

> SEC Company Facts us-gaap:Revenues 2026-07-01 to 2026-09-30: 20,682,000,000.00 USD (filed 2026-11-04)
> Code-computed figures that use this fact:
> - quarter_revenue_growth_year_over_year (2026-09-30): value=0.172582
> - quarter_operating_margin (2026-09-30): value=0.203752

Source `sec-fact:0000018230:us-gaap:Revenues:USD:2025-07-01:2025-09-30:0000018230-26-000057`:

> SEC Company Facts us-gaap:Revenues 2025-07-01 to 2025-09-30: 17,638,000,000.00 USD (filed 2026-11-04)
> Code-computed figures that use this fact:
> - quarter_revenue_growth_year_over_year (2026-09-30): value=0.172582
> - quarter_operating_margin_prior_year (2025-09-30): value=0.173035

Source `sec-fact:0000018230:us-gaap:OperatingIncomeLoss:USD:2026-07-01:2026-09-30:0000018230-26-000057`:

> SEC Company Facts us-gaap:OperatingIncomeLoss 2026-07-01 to 2026-09-30: 4,214,000,000.00 USD (filed 2026-11-04)
> Code-computed figures that use this fact:
> - quarter_operating_income_growth_year_over_year (2026-09-30): value=0.380734
> - quarter_operating_margin (2026-09-30): value=0.203752

Source `sec-fact:0000018230:us-gaap:OperatingIncomeLoss:USD:2025-07-01:2025-09-30:0000018230-26-000057`:

> SEC Company Facts us-gaap:OperatingIncomeLoss 2025-07-01 to 2025-09-30: 3,052,000,000.00 USD (filed 2026-11-04)
> Code-computed figures that use this fact:
> - quarter_operating_income_growth_year_over_year (2026-09-30): value=0.380734
> - quarter_operating_margin_prior_year (2025-09-30): value=0.173035

Source `sec-fact:0000018230:us-gaap:ProfitLoss:USD:2026-07-01:2026-09-30:0000018230-26-000057`:

> SEC Company Facts us-gaap:ProfitLoss 2026-07-01 to 2026-09-30: 3,286,000,000.00 USD (filed 2026-11-04)
> Code-computed figures that use this fact:
> - quarter_net_income_growth_year_over_year (2026-09-30): value=0.429317

Source `sec-fact:0000018230:us-gaap:ProfitLoss:USD:2025-07-01:2025-09-30:0000018230-26-000057`:

> SEC Company Facts us-gaap:ProfitLoss 2025-07-01 to 2025-09-30: 2,299,000,000.00 USD (filed 2026-11-04)
> Code-computed figures that use this fact:
> - quarter_net_income_growth_year_over_year (2026-09-30): value=0.429317

label:
note:

---

## 19. JPM:thesis_risks_and_invalidation.risks[2]

<!-- claim {"claim_id": "JPM:thesis_risks_and_invalidation.risks[2]", "ticker": "JPM", "section": "risks", "text": "A successful cyber attack or significant inadequacy in risk management frameworks could disrupt operations, increase costs, or lead to reputational harm.", "evidence_ids": ["sec-chunk:sec-chunk-31e0b4b08c71ddcb632cbf68536ec796a1e15841abf668275e01890110c6a53a", "sec-chunk:sec-chunk-b91b83f8bacb885f043d35f63054668f622943048cacb9b16b30f67406ce0a21", "sec-chunk:sec-chunk-684e79fc38784a6a393b6182d0277987ec81f63b94fb10388fb2de1d755fcfb0"], "evidence": {"sec-chunk:sec-chunk-31e0b4b08c71ddcb632cbf68536ec796a1e15841abf668275e01890110c6a53a": "10-K filed 2026-02-13:\nEnhanced regulatory and other standards for the oversight of JPMorganChase’s vendors and other service providers could result in higher costs and other potential exposures.\nJPMorganChase must comply with enhanced regulatory and other standards when doing business with vendors and other service providers, including those relating to the outsourcing of functions as well as the performance of significant banking and other functions by subsidiaries. JPMorganChase’s failure to appropriately assess and manage these relationships, especially those involving significant banking functions, shared services or other critical activities, could materially and adversely affect JPMorganChase. Specifically, any such failure could result in:\n• potential harm to clients and customers, and any liability associated with that harm\n• lower revenues, and the opportunity cost from lost revenues\n• increased operational costs\n• the imposition of penalties, or\n• reputational harm.\nJPMorganChase could incur losses arising from any significant inadequacy or lapse in its risk management framework and control environment.\nJPMorganChase’s financial condition or results of operations could be materially and adversely affected by any significant inadequacy or lapse in its risk management framework, governance structure, practices, models, reporting systems or controls. Any such inadequacy or lapse could:\n• lead to inaccurate or delayed identification of risks\n• hinder the timely escalation of material risk issues to JPMorganChase’s senior management and Board of Directors", "sec-chunk:sec-chunk-b91b83f8bacb885f043d35f63054668f622943048cacb9b16b30f67406ce0a21": "10-K filed 2026-02-13:\nfrom the historical environments upon which the models were developed. Any heightened uncertainty associated with these estimates may necessitate a greater degree of judgment and analytics to inform any adjustments that JPMorganChase may make to model outputs.\nSome models and estimations used by JPMorganChase for managing risks require regulatory review and approval before JPMorganChase may use the models and estimations for calculating market risk RWA, credit risk RWA and operational risk RWA under Basel III. If JPMorganChase’s models and estimations are not approved by its regulators, it could be subject to higher capital charges, which could adversely affect its financial results or limit its ability to expand its businesses.\nA significant inadequacy in disclosure or financial reporting controls could negatively affect JPMorganChase’s business, operations and reputation.\nJPMorganChase is subject to complex global financial reporting obligations that require continuous enhancements to disclosures in its financial statements and regulatory reports. JPMorganChase’s disclosure and financial reporting controls may not always be effective, and a material weakness or significant deficiency in internal control over financial reporting could occur. Any such significant lapse, weakness or deficiency could result in inaccurate financial reporting which, in turn, could:\n• materially and adversely affect JPMorganChase’s business and results of operations or financial condition\n• restrict its ability to access the capital markets", "sec-chunk:sec-chunk-684e79fc38784a6a393b6182d0277987ec81f63b94fb10388fb2de1d755fcfb0": "10-K filed 2026-02-13:\nAny significant failure or disruption of JPMorganChase’s business and operations, or the occurrence of extraordinary events that are beyond its control, could:\n• hinder JPMorganChase’s ability to provide services to its clients and customers or to transact with its counterparties\n• require it to expend significant resources to correct the failure or disruption or to address the event\n• cause it to incur losses or liabilities, including from loss of revenue, property damage, or injuries\n• disrupt market infrastructure systems on which JPMorganChase’s businesses rely\n• expose it to litigation or penalties, and\n• cause reputational harm.\nThe occurrence of extraordinary events could also negatively impact the financial condition or creditworthiness of JPMorganChase’s clients and customers, and could lead to an increase in the allowance for credit losses and higher net charge-offs, which could reduce JPMorganChase’s earnings.\nAny failure to maintain adequate data management processes could adversely affect JPMorganChase’s ability to effectively manage its businesses, comply with applicable law or make informed business decisions.\nJPMorganChase relies on accurate, timely and complete data to effectively operate its systems and processes, including:\n• assessing risk exposures and limits\n• monitoring and detecting fraudulent transactions and cyber threats\n• developing or maintaining models and other analytical and judgment-based estimations\n• implementing and maintaining compliance programs, and"}} -->

**Claim (risks):** A successful cyber attack or significant inadequacy in risk management frameworks could disrupt operations, increase costs, or lead to reputational harm.

Source `sec-chunk:sec-chunk-31e0b4b08c71ddcb632cbf68536ec796a1e15841abf668275e01890110c6a53a`:

> 10-K filed 2026-02-13:
> Enhanced regulatory and other standards for the oversight of JPMorganChase’s vendors and other service providers could result in higher costs and other potential exposures.
> JPMorganChase must comply with enhanced regulatory and other standards when doing business with vendors and other service providers, including those relating to the outsourcing of functions as well as the performance of significant banking and other functions by subsidiaries. JPMorganChase’s failure to appropriately assess and manage these relationships, especially those involving significant banking functions, shared services or other critical activities, could materially and adversely affect JPMorganChase. Specifically, any such failure could result in:
> • potential harm to clients and customers, and any liability associated with that harm
> • lower revenues, and the opportunity cost from lost revenues
> • increased operational costs
> • the imposition of penalties, or
> • reputational harm.
> JPMorganChase could incur losses arising from any significant inadequacy or lapse in its risk management framework and control environment.
> JPMorganChase’s financial condition or results of operations could be materially and adversely affected by any significant inadequacy or lapse in its risk management framework, governance structure, practices, models, reporting systems or controls. Any such inadequacy or lapse could:
> • lead to inaccurate or delayed identification of risks
> • hinder the timely escalation of material risk issues to JPMorganChase’s senior management and Board of Directors

Source `sec-chunk:sec-chunk-b91b83f8bacb885f043d35f63054668f622943048cacb9b16b30f67406ce0a21`:

> 10-K filed 2026-02-13:
> from the historical environments upon which the models were developed. Any heightened uncertainty associated with these estimates may necessitate a greater degree of judgment and analytics to inform any adjustments that JPMorganChase may make to model outputs.
> Some models and estimations used by JPMorganChase for managing risks require regulatory review and approval before JPMorganChase may use the models and estimations for calculating market risk RWA, credit risk RWA and operational risk RWA under Basel III. If JPMorganChase’s models and estimations are not approved by its regulators, it could be subject to higher capital charges, which could adversely affect its financial results or limit its ability to expand its businesses.
> A significant inadequacy in disclosure or financial reporting controls could negatively affect JPMorganChase’s business, operations and reputation.
> JPMorganChase is subject to complex global financial reporting obligations that require continuous enhancements to disclosures in its financial statements and regulatory reports. JPMorganChase’s disclosure and financial reporting controls may not always be effective, and a material weakness or significant deficiency in internal control over financial reporting could occur. Any such significant lapse, weakness or deficiency could result in inaccurate financial reporting which, in turn, could:
> • materially and adversely affect JPMorganChase’s business and results of operations or financial condition
> • restrict its ability to access the capital markets

Source `sec-chunk:sec-chunk-684e79fc38784a6a393b6182d0277987ec81f63b94fb10388fb2de1d755fcfb0`:

> 10-K filed 2026-02-13:
> Any significant failure or disruption of JPMorganChase’s business and operations, or the occurrence of extraordinary events that are beyond its control, could:
> • hinder JPMorganChase’s ability to provide services to its clients and customers or to transact with its counterparties
> • require it to expend significant resources to correct the failure or disruption or to address the event
> • cause it to incur losses or liabilities, including from loss of revenue, property damage, or injuries
> • disrupt market infrastructure systems on which JPMorganChase’s businesses rely
> • expose it to litigation or penalties, and
> • cause reputational harm.
> The occurrence of extraordinary events could also negatively impact the financial condition or creditworthiness of JPMorganChase’s clients and customers, and could lead to an increase in the allowance for credit losses and higher net charge-offs, which could reduce JPMorganChase’s earnings.
> Any failure to maintain adequate data management processes could adversely affect JPMorganChase’s ability to effectively manage its businesses, comply with applicable law or make informed business decisions.
> JPMorganChase relies on accurate, timely and complete data to effectively operate its systems and processes, including:
> • assessing risk exposures and limits
> • monitoring and detecting fraudulent transactions and cyber threats
> • developing or maintaining models and other analytical and judgment-based estimations
> • implementing and maintaining compliance programs, and

label:
note:

---

## 20. NVDA:short_thesis_overview.stances[3].reasoning

<!-- claim {"claim_id": "NVDA:short_thesis_overview.stances[3].reasoning", "ticker": "NVDA", "section": "stances", "text": "Continued share repurchases (E13, E11) and the non-recurrence of H20 inventory charges (E3) are expected to sustain EPS growth. The working hypothesis also supports sustained performance in key segments.", "evidence_ids": ["sec-chunk:sec-chunk-ddfc46d18b3f7d57d77bcac5215a2623c1be3cbf41cfb5c4cf75396c643eeccf", "sec-chunk:sec-chunk-214c655566f53bd1e4ed05f5fc15a667bf6abf7d47f9df21c80007645b167b61"], "evidence": {"sec-chunk:sec-chunk-ddfc46d18b3f7d57d77bcac5215a2623c1be3cbf41cfb5c4cf75396c643eeccf": "10-Q filed 2026-12-09:\nCapital Return to Shareholders\nIn the third quarter and first nine months of fiscal year 2027, we repurchased 100 million and 303 million shares of our common stock for $22.2 billion and $62.1 billion, respectively.\nIn May and September 2026, our Board of Directors approved $80.0 billion and $150.0 billion in additional share repurchase authorizations, respectively, without expiration. As of October 25, 2026, we had, subject to certain specifications, $227.3 billion of share repurchase authorization remaining for our common stock.\nWe may execute repurchases from time to time, subject to market conditions, operating requirements and other investment opportunities, in the open market, in privately negotiated transactions, pursuant to a Rule 10b5-1 trading plan or in structured share repurchase agreements in compliance with Rule 10b-18 of the Exchange Act. Our share repurchase program may be suspended at any time at our discretion.\n36\nWe paid cash dividends of $6.0 billion and $12.3 billion to our shareholders during the third quarter and first nine months of fiscal year 2027, respectively. On May 18, 2026, we increased our quarterly cash dividend from $0.01 per share to $0.25 per share.\nThe payment of future cash dividends is subject to our Board of Directors’ continuing determination that the declaration of dividends is in the best interests of our shareholders.", "sec-chunk:sec-chunk-214c655566f53bd1e4ed05f5fc15a667bf6abf7d47f9df21c80007645b167b61": "10-Q filed 2026-12-09:\nCompute & Networking revenue – The year-over-year increase in the third quarter and first nine months of fiscal year 2027 was driven by demand for our Blackwell Ultra infrastructure and the introduction of our next-generation Rubin systems.\nGraphics revenue – The year-over-year increase in the third quarter and first nine months of fiscal year 2027 was driven by sales of our Blackwell architecture.\nReportable segment operating income – The year-over-year increase in Compute & Networking segment operating income in the third quarter of fiscal year 2027 was driven by the growth in revenue. The year-over-year increase in Compute & Networking segment operating income in the first nine months of fiscal year 2027 was driven by the growth in revenue and the non-recurrence of a $4.5 billion charge associated with H20 excess inventory and purchase obligations in the first quarter of fiscal year 2026. The year-over-year increase in Graphics segment operating income in the third quarter and first nine months of fiscal year 2027 was driven by the growth in revenue.\n33", "consensus:eps_next_year": "Analyst consensus (code-placed) for eps_next_year, fiscal year 2028, USD_per_share: average=16.6224, low=12.27, high=18.785, analysts=56, growth=0.722671"}} -->

**Claim (stances):** Continued share repurchases (E13, E11) and the non-recurrence of H20 inventory charges (E3) are expected to sustain EPS growth. The working hypothesis also supports sustained performance in key segments.

Source `sec-chunk:sec-chunk-ddfc46d18b3f7d57d77bcac5215a2623c1be3cbf41cfb5c4cf75396c643eeccf`:

> 10-Q filed 2026-12-09:
> Capital Return to Shareholders
> In the third quarter and first nine months of fiscal year 2027, we repurchased 100 million and 303 million shares of our common stock for $22.2 billion and $62.1 billion, respectively.
> In May and September 2026, our Board of Directors approved $80.0 billion and $150.0 billion in additional share repurchase authorizations, respectively, without expiration. As of October 25, 2026, we had, subject to certain specifications, $227.3 billion of share repurchase authorization remaining for our common stock.
> We may execute repurchases from time to time, subject to market conditions, operating requirements and other investment opportunities, in the open market, in privately negotiated transactions, pursuant to a Rule 10b5-1 trading plan or in structured share repurchase agreements in compliance with Rule 10b-18 of the Exchange Act. Our share repurchase program may be suspended at any time at our discretion.
> 36
> We paid cash dividends of $6.0 billion and $12.3 billion to our shareholders during the third quarter and first nine months of fiscal year 2027, respectively. On May 18, 2026, we increased our quarterly cash dividend from $0.01 per share to $0.25 per share.
> The payment of future cash dividends is subject to our Board of Directors’ continuing determination that the declaration of dividends is in the best interests of our shareholders.

Source `sec-chunk:sec-chunk-214c655566f53bd1e4ed05f5fc15a667bf6abf7d47f9df21c80007645b167b61`:

> 10-Q filed 2026-12-09:
> Compute & Networking revenue – The year-over-year increase in the third quarter and first nine months of fiscal year 2027 was driven by demand for our Blackwell Ultra infrastructure and the introduction of our next-generation Rubin systems.
> Graphics revenue – The year-over-year increase in the third quarter and first nine months of fiscal year 2027 was driven by sales of our Blackwell architecture.
> Reportable segment operating income – The year-over-year increase in Compute & Networking segment operating income in the third quarter of fiscal year 2027 was driven by the growth in revenue. The year-over-year increase in Compute & Networking segment operating income in the first nine months of fiscal year 2027 was driven by the growth in revenue and the non-recurrence of a $4.5 billion charge associated with H20 excess inventory and purchase obligations in the first quarter of fiscal year 2026. The year-over-year increase in Graphics segment operating income in the third quarter and first nine months of fiscal year 2027 was driven by the growth in revenue.
> 33

Source `consensus:eps_next_year`:

> Analyst consensus (code-placed) for eps_next_year, fiscal year 2028, USD_per_share: average=16.6224, low=12.27, high=18.785, analysts=56, growth=0.722671

label:
note:

---

## 21. CVX:short_thesis_overview.investment_thesis

<!-- claim {"claim_id": "CVX:short_thesis_overview.investment_thesis", "ticker": "CVX", "section": "synthesis", "text": "Chevron is an integrated energy company that produces and sells crude oil, natural gas, and LNG globally. The current stock price reflects analysts' expectations for FY2026 revenue and EPS growth, which evidence suggests may exceed consensus. However, FY2027 expectations remain unclear due to limited data. Key catalysts include the stock repurchase program, while risks like geopolitical tensions and production disruptions could impact results.", "evidence_ids": ["sec-chunk:sec-chunk-ffc5aaf612f9b95aa62e33c9664e70d507cd5e7204552d13839f49830353e54b", "expectations:yfinance:CVX:analyst_estimates:2026-12-17T21:31:30.258728+00:00", "sec-fact:0000093410:us-gaap:Revenues:USD:2026-07-01:2026-09-30:0000093410-26-000200", "sec-fact:0000093410:us-gaap:Revenues:USD:2025-07-01:2025-09-30:0000093410-26-000200", "sec-fact:0000093410:us-gaap:NetIncomeLoss:USD:2026-07-01:2026-09-30:0000093410-26-000200", "sec-fact:0000093410:us-gaap:NetIncomeLoss:USD:2025-07-01:2025-09-30:0000093410-26-000200"], "evidence": {"sec-chunk:sec-chunk-ffc5aaf612f9b95aa62e33c9664e70d507cd5e7204552d13839f49830353e54b": "10-K filed 2026-02-24:\nNote 14\nOperating Segments and Geographic Data\nAlthough each subsidiary of Chevron is responsible for its own affairs, Chevron Corporation manages its investments in these subsidiaries and their affiliates. The investments are grouped into two business segments, Upstream and Downstream, representing the company’s “reportable segments” and “operating segments.” Upstream operations consist primarily of exploring for, developing, producing and transporting crude oil and natural gas; liquefaction, transportation and regasification associated with LNG; transporting crude oil by major international oil export pipelines; processing, transporting, storage and marketing of natural gas; carbon capture and storage; and a gas-to-liquids plant. Downstream operations consist primarily of refining of crude oil into petroleum products; marketing of crude oil, refined products, and lubricants; manufacturing and marketing of renewable fuels; transporting of crude oil and refined products by pipeline, marine vessel, motor equipment and rail car; and manufacturing and marketing of commodity petrochemicals, plastics for industrial uses, and fuel and lubricant additives. “All Other” activities of the company include worldwide cash management and debt financing activities, corporate administrative functions, insurance operations, real estate activities, and technology activities.\nThe company’s segments are managed by “segment managers” who report to the “chief operating decision maker” (CODM), which is comprised of the company’s Executive Committee.", "expectations:yfinance:CVX:analyst_estimates:2026-12-17T21:31:30.258728+00:00": "Code-computed figures from this source:\n- consensus_revenue_growth_current_year (FY2026e vs FY2025): value=0.319505\n- revenue_growth_two_year_average (FY2024 to FY2026e, per year): value=0.109038\n- revenue_growth_acceleration (FY2026e growth minus FY2025 growth): value=0.387363\n- eps_revision_balance_30_days: value=0.0769231\n- revenue_current_year: fiscal_year=2026, average=2.49427e+11, low=2.38833e+11, high=2.57444e+11, analysts=13, growth=0.319505\n- revenue_next_year: fiscal_year=2027, average=2.36383e+11, low=2.05309e+11, high=2.70106e+11, analysts=13, growth=-0.0522954\n- eps_current_year: fiscal_year=2026, average=18.2679, low=17.21, high=20.78, analysts=25, growth=1.50588\n- eps_next_year: fiscal_year=2027, average=16.2529, low=12.4519, high=22.5, analysts=27, growth=-0.110303\n- points: fiscal_year=2026, revenue=2.49427e+11, low=2.38833e+11, high=2.57444e+11, analysts=13, growth=0.319505\n- points: fiscal_year=2027, revenue=2.36383e+11, low=2.05309e+11, high=2.70106e+11, analysts=13, growth=-0.0522954", "sec-fact:0000093410:us-gaap:Revenues:USD:2026-07-01:2026-09-30:0000093410-26-000200": "SEC Company Facts us-gaap:Revenues 2026-07-01 to 2026-09-30: 67,798,000,000.00 USD (filed 2026-11-05)\nCode-computed figures that use this fact:\n- quarter_revenue_growth_year_over_year (2026-09-30): value=0.363432", "sec-fact:0000093410:us-gaap:Revenues:USD:2025-07-01:2025-09-30:0000093410-26-000200": "SEC Company Facts us-gaap:Revenues 2025-07-01 to 2025-09-30: 49,726,000,000.00 USD (filed 2026-11-05)\nCode-computed figures that use this fact:\n- quarter_revenue_growth_year_over_year (2026-09-30): value=0.363432", "sec-fact:0000093410:us-gaap:NetIncomeLoss:USD:2026-07-01:2026-09-30:0000093410-26-000200": "SEC Company Facts us-gaap:NetIncomeLoss 2026-07-01 to 2026-09-30: 9,924,000,000.00 USD (filed 2026-11-05)\nCode-computed figures that use this fact:\n- quarter_net_income_growth_year_over_year (2026-09-30): value=1.80418", "sec-fact:0000093410:us-gaap:NetIncomeLoss:USD:2025-07-01:2025-09-30:0000093410-26-000200": "SEC Company Facts us-gaap:NetIncomeLoss 2025-07-01 to 2025-09-30: 3,539,000,000.00 USD (filed 2026-11-05)\nCode-computed figures that use this fact:\n- quarter_net_income_growth_year_over_year (2026-09-30): value=1.80418"}} -->

**Claim (synthesis):** Chevron is an integrated energy company that produces and sells crude oil, natural gas, and LNG globally. The current stock price reflects analysts' expectations for FY2026 revenue and EPS growth, which evidence suggests may exceed consensus. However, FY2027 expectations remain unclear due to limited data. Key catalysts include the stock repurchase program, while risks like geopolitical tensions and production disruptions could impact results.

Source `sec-chunk:sec-chunk-ffc5aaf612f9b95aa62e33c9664e70d507cd5e7204552d13839f49830353e54b`:

> 10-K filed 2026-02-24:
> Note 14
> Operating Segments and Geographic Data
> Although each subsidiary of Chevron is responsible for its own affairs, Chevron Corporation manages its investments in these subsidiaries and their affiliates. The investments are grouped into two business segments, Upstream and Downstream, representing the company’s “reportable segments” and “operating segments.” Upstream operations consist primarily of exploring for, developing, producing and transporting crude oil and natural gas; liquefaction, transportation and regasification associated with LNG; transporting crude oil by major international oil export pipelines; processing, transporting, storage and marketing of natural gas; carbon capture and storage; and a gas-to-liquids plant. Downstream operations consist primarily of refining of crude oil into petroleum products; marketing of crude oil, refined products, and lubricants; manufacturing and marketing of renewable fuels; transporting of crude oil and refined products by pipeline, marine vessel, motor equipment and rail car; and manufacturing and marketing of commodity petrochemicals, plastics for industrial uses, and fuel and lubricant additives. “All Other” activities of the company include worldwide cash management and debt financing activities, corporate administrative functions, insurance operations, real estate activities, and technology activities.
> The company’s segments are managed by “segment managers” who report to the “chief operating decision maker” (CODM), which is comprised of the company’s Executive Committee.

Source `expectations:yfinance:CVX:analyst_estimates:2026-12-17T21:31:30.258728+00:00`:

> Code-computed figures from this source:
> - consensus_revenue_growth_current_year (FY2026e vs FY2025): value=0.319505
> - revenue_growth_two_year_average (FY2024 to FY2026e, per year): value=0.109038
> - revenue_growth_acceleration (FY2026e growth minus FY2025 growth): value=0.387363
> - eps_revision_balance_30_days: value=0.0769231
> - revenue_current_year: fiscal_year=2026, average=2.49427e+11, low=2.38833e+11, high=2.57444e+11, analysts=13, growth=0.319505
> - revenue_next_year: fiscal_year=2027, average=2.36383e+11, low=2.05309e+11, high=2.70106e+11, analysts=13, growth=-0.0522954
> - eps_current_year: fiscal_year=2026, average=18.2679, low=17.21, high=20.78, analysts=25, growth=1.50588
> - eps_next_year: fiscal_year=2027, average=16.2529, low=12.4519, high=22.5, analysts=27, growth=-0.110303
> - points: fiscal_year=2026, revenue=2.49427e+11, low=2.38833e+11, high=2.57444e+11, analysts=13, growth=0.319505
> - points: fiscal_year=2027, revenue=2.36383e+11, low=2.05309e+11, high=2.70106e+11, analysts=13, growth=-0.0522954

Source `sec-fact:0000093410:us-gaap:Revenues:USD:2026-07-01:2026-09-30:0000093410-26-000200`:

> SEC Company Facts us-gaap:Revenues 2026-07-01 to 2026-09-30: 67,798,000,000.00 USD (filed 2026-11-05)
> Code-computed figures that use this fact:
> - quarter_revenue_growth_year_over_year (2026-09-30): value=0.363432

Source `sec-fact:0000093410:us-gaap:Revenues:USD:2025-07-01:2025-09-30:0000093410-26-000200`:

> SEC Company Facts us-gaap:Revenues 2025-07-01 to 2025-09-30: 49,726,000,000.00 USD (filed 2026-11-05)
> Code-computed figures that use this fact:
> - quarter_revenue_growth_year_over_year (2026-09-30): value=0.363432

Source `sec-fact:0000093410:us-gaap:NetIncomeLoss:USD:2026-07-01:2026-09-30:0000093410-26-000200`:

> SEC Company Facts us-gaap:NetIncomeLoss 2026-07-01 to 2026-09-30: 9,924,000,000.00 USD (filed 2026-11-05)
> Code-computed figures that use this fact:
> - quarter_net_income_growth_year_over_year (2026-09-30): value=1.80418

Source `sec-fact:0000093410:us-gaap:NetIncomeLoss:USD:2025-07-01:2025-09-30:0000093410-26-000200`:

> SEC Company Facts us-gaap:NetIncomeLoss 2025-07-01 to 2025-09-30: 3,539,000,000.00 USD (filed 2026-11-05)
> Code-computed figures that use this fact:
> - quarter_net_income_growth_year_over_year (2026-09-30): value=1.80418

label:
note:

---

## 22. HLIT:current_catalysts[1]

<!-- claim {"claim_id": "HLIT:current_catalysts[1]", "ticker": "HLIT", "section": "catalysts", "text": "Share Repurchase Program: The company repurchased 311,148 shares under its publicly announced plan during August 29 - October 2, 2026, with $74.4 million remaining in the program. Could lower share count, improving eps_current_year and eps_next_year through reduced dilution.", "evidence_ids": ["sec-chunk:sec-chunk-05c630af90aaf21cd7ff6c48120ad2777a001077ec069cbc5dab542921ecd6df", "sec-chunk:sec-chunk-d5b8acda058ca1be951657ca8622b269f921b5c3ba5e95e978ce5bfdef08d7f4"], "evidence": {"sec-chunk:sec-chunk-05c630af90aaf21cd7ff6c48120ad2777a001077ec069cbc5dab542921ecd6df": "10-Q filed 2026-11-06:\nPeriod | Total Number of Shares Purchased | Average Price Paid per Share (1) | Total Number of Shares Purchased as Part of Publicly Announced Plans or Programs | Approximate Dollar Value of Shares that May Yet Be Purchased Under Publicly Announced Plan or Program (in millions)\nJuly 4, 2026 - July 31, 2026 | — | $ | n/a | — | $ | 78.0\nAugust 1, 2026 - August 28, 2026 | — | $ | n/a | — | $ | 78.0\nAugust 29, 2026 - October 2, 2026 | 311,148 | $ | 11.67 | 311,148 | $ | 74.4\nTotal | 311,148 | 311,148", "sec-chunk:sec-chunk-d5b8acda058ca1be951657ca8622b269f921b5c3ba5e95e978ce5bfdef08d7f4": "10-K filed 2026-02-24:\nTotal Number of Shares Purchased | Average Price Paid per Share (1) | Total Number of Shares Purchased as Part of Publicly Announced Plans or Programs | Approximate Dollar Value of Shares that May Yet Be Purchased Under Publicly Announced Plan or Program (in millions)\nSeptember 27, 2025 - October 24, 2025 | — | n/a | — | $ | 134.2\nOctober 25, 2025 - November 21, 2025 | — | n/a | — | $ | 134.2\nNovember 22, 2025 - December 31, 2025 | 1,259,400 | $ | 10.54 | 1,259,400 | $ | 121.0\nTotal | 1,259,400 | 1,259,400"}} -->

**Claim (catalysts):** Share Repurchase Program: The company repurchased 311,148 shares under its publicly announced plan during August 29 - October 2, 2026, with $74.4 million remaining in the program. Could lower share count, improving eps_current_year and eps_next_year through reduced dilution.

Source `sec-chunk:sec-chunk-05c630af90aaf21cd7ff6c48120ad2777a001077ec069cbc5dab542921ecd6df`:

> 10-Q filed 2026-11-06:
> Period | Total Number of Shares Purchased | Average Price Paid per Share (1) | Total Number of Shares Purchased as Part of Publicly Announced Plans or Programs | Approximate Dollar Value of Shares that May Yet Be Purchased Under Publicly Announced Plan or Program (in millions)
> July 4, 2026 - July 31, 2026 | — | $ | n/a | — | $ | 78.0
> August 1, 2026 - August 28, 2026 | — | $ | n/a | — | $ | 78.0
> August 29, 2026 - October 2, 2026 | 311,148 | $ | 11.67 | 311,148 | $ | 74.4
> Total | 311,148 | 311,148

Source `sec-chunk:sec-chunk-d5b8acda058ca1be951657ca8622b269f921b5c3ba5e95e978ce5bfdef08d7f4`:

> 10-K filed 2026-02-24:
> Total Number of Shares Purchased | Average Price Paid per Share (1) | Total Number of Shares Purchased as Part of Publicly Announced Plans or Programs | Approximate Dollar Value of Shares that May Yet Be Purchased Under Publicly Announced Plan or Program (in millions)
> September 27, 2025 - October 24, 2025 | — | n/a | — | $ | 134.2
> October 25, 2025 - November 21, 2025 | — | n/a | — | $ | 134.2
> November 22, 2025 - December 31, 2025 | 1,259,400 | $ | 10.54 | 1,259,400 | $ | 121.0
> Total | 1,259,400 | 1,259,400

label:
note:

---

## 23. UNH:market_expectations.guidance[3]

<!-- claim {"claim_id": "UNH:market_expectations.guidance[3]", "ticker": "UNH", "section": "guidance", "text": "full-year 2026, eps: 2026 net earnings of ~$19.40 per share", "evidence_ids": ["sec-chunk:sec-chunk-c310dd7ade9482156d1647151283854659b1652592d8395dad9baccfeb330451"], "evidence": {"sec-chunk:sec-chunk-c310dd7ade9482156d1647151283854659b1652592d8395dad9baccfeb330451": "8-K filed 2026-12-15:\nItem 7.01 Regulation FD Disclosure.\nAs previously announced, UnitedHealth Group Incorporated (the “Company”) will host its 2026 Enterprise Summit on Wednesday, December 16, 2026. The Company will discuss its projected 2026 results at the summit and now expects 2026 net earnings of ~$19.40 per share and adjusted net earnings of ~$20.75 per share. The Company will also introduce its 2027 outlook, which includes revenues greater than $457 billion, net earnings greater than $22.30 per share and adjusted net earnings greater than $23.50 per share. Cash flows from operations are expected to be greater than $25 billion.\nThe Company will livestream the presentation and management question-and-answer portion of the summit beginning at 8:00 a.m. EST on its Investor Relations page at www.unitedhealthgroup.com, with meeting materials available beginning at 6:30 a.m. EST. A replay of the conference will be available on the Company web site."}} -->

**Claim (guidance):** full-year 2026, eps: 2026 net earnings of ~$19.40 per share

Source `sec-chunk:sec-chunk-c310dd7ade9482156d1647151283854659b1652592d8395dad9baccfeb330451`:

> 8-K filed 2026-12-15:
> Item 7.01 Regulation FD Disclosure.
> As previously announced, UnitedHealth Group Incorporated (the “Company”) will host its 2026 Enterprise Summit on Wednesday, December 16, 2026. The Company will discuss its projected 2026 results at the summit and now expects 2026 net earnings of ~$19.40 per share and adjusted net earnings of ~$20.75 per share. The Company will also introduce its 2027 outlook, which includes revenues greater than $457 billion, net earnings greater than $22.30 per share and adjusted net earnings greater than $23.50 per share. Cash flows from operations are expected to be greater than $25 billion.
> The Company will livestream the presentation and management question-and-answer portion of the summit beginning at 8:00 a.m. EST on its Investor Relations page at www.unitedhealthgroup.com, with meeting materials available beginning at 6:30 a.m. EST. A replay of the conference will be available on the Company web site.

label:
note:

---

## 24. MA:asset_overview.historical_financial_context[3]

<!-- claim {"claim_id": "MA:asset_overview.historical_financial_context[3]", "ticker": "MA", "section": "overview", "text": "Third-quarter 2026 revenue grew 14% year-over-year ($8.602B to $9.807B) and operating income increased 15.8% ($5.061B to $5.862B).", "evidence_ids": ["sec-fact:0001141391:us-gaap:Revenues:USD:2026-07-01:2026-09-30:0001141391-26-000124", "sec-fact:0001141391:us-gaap:Revenues:USD:2025-07-01:2025-09-30:0001141391-26-000124", "sec-fact:0001141391:us-gaap:OperatingIncomeLoss:USD:2026-07-01:2026-09-30:0001141391-26-000124", "sec-fact:0001141391:us-gaap:OperatingIncomeLoss:USD:2025-07-01:2025-09-30:0001141391-26-000124"], "evidence": {"sec-fact:0001141391:us-gaap:Revenues:USD:2026-07-01:2026-09-30:0001141391-26-000124": "SEC Company Facts us-gaap:Revenues 2026-07-01 to 2026-09-30: 9,807,000,000.00 USD (filed 2026-10-29)\nCode-computed figures that use this fact:\n- quarter_revenue_growth_year_over_year (2026-09-30): value=0.140084\n- quarter_operating_margin (2026-09-30): value=0.597736\n- exposure_map (2026-09-30): revenue_share=0.586214\n- exposure_map (2026-09-30): revenue_share=0.413786\n- exposure_map (2026-09-30): revenue_share=0.427246\n- exposure_map (2026-09-30): revenue_share=0.572754", "sec-fact:0001141391:us-gaap:Revenues:USD:2025-07-01:2025-09-30:0001141391-26-000124": "SEC Company Facts us-gaap:Revenues 2025-07-01 to 2025-09-30: 8,602,000,000.00 USD (filed 2026-10-29)\nCode-computed figures that use this fact:\n- quarter_revenue_growth_year_over_year (2026-09-30): value=0.140084\n- quarter_operating_margin_prior_year (2025-09-30): value=0.588352", "sec-fact:0001141391:us-gaap:OperatingIncomeLoss:USD:2026-07-01:2026-09-30:0001141391-26-000124": "SEC Company Facts us-gaap:OperatingIncomeLoss 2026-07-01 to 2026-09-30: 5,862,000,000.00 USD (filed 2026-10-29)\nCode-computed figures that use this fact:\n- quarter_operating_income_growth_year_over_year (2026-09-30): value=0.158269\n- quarter_operating_margin (2026-09-30): value=0.597736", "sec-fact:0001141391:us-gaap:OperatingIncomeLoss:USD:2025-07-01:2025-09-30:0001141391-26-000124": "SEC Company Facts us-gaap:OperatingIncomeLoss 2025-07-01 to 2025-09-30: 5,061,000,000.00 USD (filed 2026-10-29)\nCode-computed figures that use this fact:\n- quarter_operating_income_growth_year_over_year (2026-09-30): value=0.158269\n- quarter_operating_margin_prior_year (2025-09-30): value=0.588352"}} -->

**Claim (overview):** Third-quarter 2026 revenue grew 14% year-over-year ($8.602B to $9.807B) and operating income increased 15.8% ($5.061B to $5.862B).

Source `sec-fact:0001141391:us-gaap:Revenues:USD:2026-07-01:2026-09-30:0001141391-26-000124`:

> SEC Company Facts us-gaap:Revenues 2026-07-01 to 2026-09-30: 9,807,000,000.00 USD (filed 2026-10-29)
> Code-computed figures that use this fact:
> - quarter_revenue_growth_year_over_year (2026-09-30): value=0.140084
> - quarter_operating_margin (2026-09-30): value=0.597736
> - exposure_map (2026-09-30): revenue_share=0.586214
> - exposure_map (2026-09-30): revenue_share=0.413786
> - exposure_map (2026-09-30): revenue_share=0.427246
> - exposure_map (2026-09-30): revenue_share=0.572754

Source `sec-fact:0001141391:us-gaap:Revenues:USD:2025-07-01:2025-09-30:0001141391-26-000124`:

> SEC Company Facts us-gaap:Revenues 2025-07-01 to 2025-09-30: 8,602,000,000.00 USD (filed 2026-10-29)
> Code-computed figures that use this fact:
> - quarter_revenue_growth_year_over_year (2026-09-30): value=0.140084
> - quarter_operating_margin_prior_year (2025-09-30): value=0.588352

Source `sec-fact:0001141391:us-gaap:OperatingIncomeLoss:USD:2026-07-01:2026-09-30:0001141391-26-000124`:

> SEC Company Facts us-gaap:OperatingIncomeLoss 2026-07-01 to 2026-09-30: 5,862,000,000.00 USD (filed 2026-10-29)
> Code-computed figures that use this fact:
> - quarter_operating_income_growth_year_over_year (2026-09-30): value=0.158269
> - quarter_operating_margin (2026-09-30): value=0.597736

Source `sec-fact:0001141391:us-gaap:OperatingIncomeLoss:USD:2025-07-01:2025-09-30:0001141391-26-000124`:

> SEC Company Facts us-gaap:OperatingIncomeLoss 2025-07-01 to 2025-09-30: 5,061,000,000.00 USD (filed 2026-10-29)
> Code-computed figures that use this fact:
> - quarter_operating_income_growth_year_over_year (2026-09-30): value=0.158269
> - quarter_operating_margin_prior_year (2025-09-30): value=0.588352

label:
note:

---

## 25. INTC:current_position.business_health.summary

<!-- claim {"claim_id": "INTC:current_position.business_health.summary", "ticker": "INTC", "section": "position", "text": "Intel's FY2025 revenue grew -0.5% (F1, F2), but Q3 2026 revenue rose 20.9% YoY (F8, F9). Operating margin improved to 15.3% in Q3 2026 (F10, F8), up from 5.0% in Q3 2025 (F11, F9). Free cash flow was -$4.95 billion in FY2025 (F4, F5), and net debt stood at $24.47 billion as of 2026-09-26 (F6, F7).", "evidence_ids": ["sec-fact:0000050863:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2024-12-29:2025-12-27:0000050863-26-000011", "sec-fact:0000050863:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2023-12-31:2024-12-28:0000050863-26-000011", "sec-fact:0000050863:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2026-06-28:2026-09-26:0000050863-26-000191", "sec-fact:0000050863:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-06-29:2025-09-27:0000050863-26-000191", "sec-fact:0000050863:us-gaap:OperatingIncomeLoss:USD:2026-06-28:2026-09-26:0000050863-26-000191", "sec-fact:0000050863:us-gaap:OperatingIncomeLoss:USD:2025-06-29:2025-09-27:0000050863-26-000191", "sec-fact:0000050863:us-gaap:NetCashProvidedByUsedInOperatingActivities:USD:2024-12-29:2025-12-27:0000050863-26-000011", "sec-fact:0000050863:us-gaap:PaymentsToAcquirePropertyPlantAndEquipment:USD:2024-12-29:2025-12-27:0000050863-26-000011", "sec-fact:0000050863:us-gaap:LongTermDebtNoncurrent:USD:instant:2026-09-26:0000050863-26-000191", "sec-fact:0000050863:us-gaap:CashAndCashEquivalentsAtCarryingValue:USD:instant:2026-09-26:0000050863-26-000191"], "evidence": {"sec-fact:0000050863:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2024-12-29:2025-12-27:0000050863-26-000011": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2024-12-29 to 2025-12-27: 52,853,000,000.00 USD (filed 2026-01-23)\nCode-computed figures that use this fact:\n- revenue_growth_latest_fiscal_year (2025-12-27): value=-0.00467035\n- operating_margin_latest_fiscal_year (2025-12-27): value=-0.0418898\n- free_cash_flow_margin_latest_fiscal_year (2025-12-27): value=-0.0936371\n- consensus_revenue_growth_current_year (FY2026e vs FY2025): value=0.168998\n- reported_revenue_growth_last_year (FY2025 vs FY2024): value=-0.00467035\n- revenue_growth_acceleration (FY2026e growth minus FY2025 growth): value=0.173669\n- exposure_map (2025-12-27): revenue_share=0.609767\n- exposure_map (2025-12-27): revenue_share=0.320114\n- exposure_map (2025-12-27): revenue_share=0.337275\n- exposure_map (2025-12-27): revenue_share=0.0674134\n- points: fiscal_year=2025, revenue=5.2853e+10, growth=-0.00467035", "sec-fact:0000050863:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2023-12-31:2024-12-28:0000050863-26-000011": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2023-12-31 to 2024-12-28: 53,101,000,000.00 USD (filed 2026-01-23)\nCode-computed figures that use this fact:\n- revenue_growth_latest_fiscal_year (2025-12-27): value=-0.00467035\n- reported_revenue_growth_last_year (FY2025 vs FY2024): value=-0.00467035\n- revenue_growth_two_year_average (FY2024 to FY2026e, per year): value=0.0786746\n- points: fiscal_year=2024, revenue=5.3101e+10, growth=-0.0207826", "sec-fact:0000050863:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2026-06-28:2026-09-26:0000050863-26-000191": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2026-06-28 to 2026-09-26: 16,513,000,000.00 USD (filed 2026-10-30)\nCode-computed figures that use this fact:\n- quarter_revenue_growth_year_over_year (2026-09-26): value=0.209478\n- quarter_operating_margin (2026-09-26): value=0.152728", "sec-fact:0000050863:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-06-29:2025-09-27:0000050863-26-000191": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2025-06-29 to 2025-09-27: 13,653,000,000.00 USD (filed 2026-10-30)\nCode-computed figures that use this fact:\n- quarter_revenue_growth_year_over_year (2026-09-26): value=0.209478\n- quarter_operating_margin_prior_year (2025-09-27): value=0.0500256", "sec-fact:0000050863:us-gaap:OperatingIncomeLoss:USD:2026-06-28:2026-09-26:0000050863-26-000191": "SEC Company Facts us-gaap:OperatingIncomeLoss 2026-06-28 to 2026-09-26: 2,522,000,000.00 USD (filed 2026-10-30)\nCode-computed figures that use this fact:\n- quarter_operating_income_growth_year_over_year (2026-09-26): value=2.69253\n- quarter_operating_margin (2026-09-26): value=0.152728", "sec-fact:0000050863:us-gaap:OperatingIncomeLoss:USD:2025-06-29:2025-09-27:0000050863-26-000191": "SEC Company Facts us-gaap:OperatingIncomeLoss 2025-06-29 to 2025-09-27: 683,000,000.00 USD (filed 2026-10-30)\nCode-computed figures that use this fact:\n- quarter_operating_income_growth_year_over_year (2026-09-26): value=2.69253\n- quarter_operating_margin_prior_year (2025-09-27): value=0.0500256", "sec-fact:0000050863:us-gaap:NetCashProvidedByUsedInOperatingActivities:USD:2024-12-29:2025-12-27:0000050863-26-000011": "SEC Company Facts us-gaap:NetCashProvidedByUsedInOperatingActivities 2024-12-29 to 2025-12-27: 9,697,000,000.00 USD (filed 2026-01-23)\nCode-computed figures that use this fact:\n- free_cash_flow_latest_fiscal_year (2025-12-27): value=-4.949e+09\n- free_cash_flow_margin_latest_fiscal_year (2025-12-27): value=-0.0936371", "sec-fact:0000050863:us-gaap:PaymentsToAcquirePropertyPlantAndEquipment:USD:2024-12-29:2025-12-27:0000050863-26-000011": "SEC Company Facts us-gaap:PaymentsToAcquirePropertyPlantAndEquipment 2024-12-29 to 2025-12-27: 14,646,000,000.00 USD (filed 2026-01-23)\nCode-computed figures that use this fact:\n- free_cash_flow_latest_fiscal_year (2025-12-27): value=-4.949e+09\n- free_cash_flow_margin_latest_fiscal_year (2025-12-27): value=-0.0936371", "sec-fact:0000050863:us-gaap:LongTermDebtNoncurrent:USD:instant:2026-09-26:0000050863-26-000191": "SEC Company Facts us-gaap:LongTermDebtNoncurrent at 2026-09-26: 46,317,000,000.00 USD (filed 2026-10-30)\nCode-computed figures that use this fact:\n- net_debt_latest (2026-09-26): value=2.4471e+10", "sec-fact:0000050863:us-gaap:CashAndCashEquivalentsAtCarryingValue:USD:instant:2026-09-26:0000050863-26-000191": "SEC Company Facts us-gaap:CashAndCashEquivalentsAtCarryingValue at 2026-09-26: 21,846,000,000.00 USD (filed 2026-10-30)\nCode-computed figures that use this fact:\n- net_debt_latest (2026-09-26): value=2.4471e+10"}} -->

**Claim (position):** Intel's FY2025 revenue grew -0.5% (F1, F2), but Q3 2026 revenue rose 20.9% YoY (F8, F9). Operating margin improved to 15.3% in Q3 2026 (F10, F8), up from 5.0% in Q3 2025 (F11, F9). Free cash flow was -$4.95 billion in FY2025 (F4, F5), and net debt stood at $24.47 billion as of 2026-09-26 (F6, F7).

Source `sec-fact:0000050863:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2024-12-29:2025-12-27:0000050863-26-000011`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2024-12-29 to 2025-12-27: 52,853,000,000.00 USD (filed 2026-01-23)
> Code-computed figures that use this fact:
> - revenue_growth_latest_fiscal_year (2025-12-27): value=-0.00467035
> - operating_margin_latest_fiscal_year (2025-12-27): value=-0.0418898
> - free_cash_flow_margin_latest_fiscal_year (2025-12-27): value=-0.0936371
> - consensus_revenue_growth_current_year (FY2026e vs FY2025): value=0.168998
> - reported_revenue_growth_last_year (FY2025 vs FY2024): value=-0.00467035
> - revenue_growth_acceleration (FY2026e growth minus FY2025 growth): value=0.173669
> - exposure_map (2025-12-27): revenue_share=0.609767
> - exposure_map (2025-12-27): revenue_share=0.320114
> - exposure_map (2025-12-27): revenue_share=0.337275
> - exposure_map (2025-12-27): revenue_share=0.0674134
> - points: fiscal_year=2025, revenue=5.2853e+10, growth=-0.00467035

Source `sec-fact:0000050863:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2023-12-31:2024-12-28:0000050863-26-000011`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2023-12-31 to 2024-12-28: 53,101,000,000.00 USD (filed 2026-01-23)
> Code-computed figures that use this fact:
> - revenue_growth_latest_fiscal_year (2025-12-27): value=-0.00467035
> - reported_revenue_growth_last_year (FY2025 vs FY2024): value=-0.00467035
> - revenue_growth_two_year_average (FY2024 to FY2026e, per year): value=0.0786746
> - points: fiscal_year=2024, revenue=5.3101e+10, growth=-0.0207826

Source `sec-fact:0000050863:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2026-06-28:2026-09-26:0000050863-26-000191`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2026-06-28 to 2026-09-26: 16,513,000,000.00 USD (filed 2026-10-30)
> Code-computed figures that use this fact:
> - quarter_revenue_growth_year_over_year (2026-09-26): value=0.209478
> - quarter_operating_margin (2026-09-26): value=0.152728

Source `sec-fact:0000050863:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-06-29:2025-09-27:0000050863-26-000191`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2025-06-29 to 2025-09-27: 13,653,000,000.00 USD (filed 2026-10-30)
> Code-computed figures that use this fact:
> - quarter_revenue_growth_year_over_year (2026-09-26): value=0.209478
> - quarter_operating_margin_prior_year (2025-09-27): value=0.0500256

Source `sec-fact:0000050863:us-gaap:OperatingIncomeLoss:USD:2026-06-28:2026-09-26:0000050863-26-000191`:

> SEC Company Facts us-gaap:OperatingIncomeLoss 2026-06-28 to 2026-09-26: 2,522,000,000.00 USD (filed 2026-10-30)
> Code-computed figures that use this fact:
> - quarter_operating_income_growth_year_over_year (2026-09-26): value=2.69253
> - quarter_operating_margin (2026-09-26): value=0.152728

Source `sec-fact:0000050863:us-gaap:OperatingIncomeLoss:USD:2025-06-29:2025-09-27:0000050863-26-000191`:

> SEC Company Facts us-gaap:OperatingIncomeLoss 2025-06-29 to 2025-09-27: 683,000,000.00 USD (filed 2026-10-30)
> Code-computed figures that use this fact:
> - quarter_operating_income_growth_year_over_year (2026-09-26): value=2.69253
> - quarter_operating_margin_prior_year (2025-09-27): value=0.0500256

Source `sec-fact:0000050863:us-gaap:NetCashProvidedByUsedInOperatingActivities:USD:2024-12-29:2025-12-27:0000050863-26-000011`:

> SEC Company Facts us-gaap:NetCashProvidedByUsedInOperatingActivities 2024-12-29 to 2025-12-27: 9,697,000,000.00 USD (filed 2026-01-23)
> Code-computed figures that use this fact:
> - free_cash_flow_latest_fiscal_year (2025-12-27): value=-4.949e+09
> - free_cash_flow_margin_latest_fiscal_year (2025-12-27): value=-0.0936371

Source `sec-fact:0000050863:us-gaap:PaymentsToAcquirePropertyPlantAndEquipment:USD:2024-12-29:2025-12-27:0000050863-26-000011`:

> SEC Company Facts us-gaap:PaymentsToAcquirePropertyPlantAndEquipment 2024-12-29 to 2025-12-27: 14,646,000,000.00 USD (filed 2026-01-23)
> Code-computed figures that use this fact:
> - free_cash_flow_latest_fiscal_year (2025-12-27): value=-4.949e+09
> - free_cash_flow_margin_latest_fiscal_year (2025-12-27): value=-0.0936371

Source `sec-fact:0000050863:us-gaap:LongTermDebtNoncurrent:USD:instant:2026-09-26:0000050863-26-000191`:

> SEC Company Facts us-gaap:LongTermDebtNoncurrent at 2026-09-26: 46,317,000,000.00 USD (filed 2026-10-30)
> Code-computed figures that use this fact:
> - net_debt_latest (2026-09-26): value=2.4471e+10

Source `sec-fact:0000050863:us-gaap:CashAndCashEquivalentsAtCarryingValue:USD:instant:2026-09-26:0000050863-26-000191`:

> SEC Company Facts us-gaap:CashAndCashEquivalentsAtCarryingValue at 2026-09-26: 21,846,000,000.00 USD (filed 2026-10-30)
> Code-computed figures that use this fact:
> - net_debt_latest (2026-09-26): value=2.4471e+10

label:
note:

---

## 26. WING:thesis_risks_and_invalidation.risks[0]

<!-- claim {"claim_id": "WING:thesis_risks_and_invalidation.risks[0]", "ticker": "WING", "section": "risks", "text": "Geographic concentration in key states (Texas, California, Florida, Illinois) makes the business vulnerable to regional economic downturns or adverse events.", "evidence_ids": ["sec-chunk:sec-chunk-6f9c4e1cdd48de3e7fa16080420ded1dd8f1b0c0b8017daa17c59e3c4515565c"], "evidence": {"sec-chunk:sec-chunk-6f9c4e1cdd48de3e7fa16080420ded1dd8f1b0c0b8017daa17c59e3c4515565c": "10-K filed 2026-02-18:\nBecause many of our restaurants are concentrated in certain geographic areas, we are susceptible to economic and other trends and developments, including adverse weather conditions, in these areas.\nAs of December 27, 2025, 48% of our 2,586 domestic restaurants were spread across Texas (18%), California (18%), Florida (7%), and Illinois (5%). Given our geographic concentrations, economic conditions and other unforeseen events, including but not limited to negative publicity, local strikes, terrorist attacks, increases in energy prices, natural or man-made disasters, adverse weather conditions, or the enactment of more stringent state and local laws and regulations in these geographic areas, could have a disproportionate adverse effect on our business, financial condition, and results of operations.\nEconomic conditions have adversely affected and could continue to adversely affect our business, financial condition, and results of operations."}} -->

**Claim (risks):** Geographic concentration in key states (Texas, California, Florida, Illinois) makes the business vulnerable to regional economic downturns or adverse events.

Source `sec-chunk:sec-chunk-6f9c4e1cdd48de3e7fa16080420ded1dd8f1b0c0b8017daa17c59e3c4515565c`:

> 10-K filed 2026-02-18:
> Because many of our restaurants are concentrated in certain geographic areas, we are susceptible to economic and other trends and developments, including adverse weather conditions, in these areas.
> As of December 27, 2025, 48% of our 2,586 domestic restaurants were spread across Texas (18%), California (18%), Florida (7%), and Illinois (5%). Given our geographic concentrations, economic conditions and other unforeseen events, including but not limited to negative publicity, local strikes, terrorist attacks, increases in energy prices, natural or man-made disasters, adverse weather conditions, or the enactment of more stringent state and local laws and regulations in these geographic areas, could have a disproportionate adverse effect on our business, financial condition, and results of operations.
> Economic conditions have adversely affected and could continue to adversely affect our business, financial condition, and results of operations.

label:
note:

---

## 27. CROX:short_thesis_overview.stances[2].reasoning

<!-- claim {"claim_id": "CROX:short_thesis_overview.stances[2].reasoning", "ticker": "CROX", "section": "stances", "text": "Conflicting evidence exists: HEYDUDE impairment charges (E3) and no triggering events for intangible assets (E4) both impact EPS, but no specific figures quantify their net effect on FY2026 earnings.", "evidence_ids": ["sec-chunk:sec-chunk-1a9f0f55ae067c9981adc776a56904d9d768ea3c6fe0bf0761a2e63f5df091d7", "sec-chunk:sec-chunk-3e997eb6614cc1510d27ba13f37c651edf893cc9622871479e44d2fd414eeaad"], "evidence": {"sec-chunk:sec-chunk-1a9f0f55ae067c9981adc776a56904d9d768ea3c6fe0bf0761a2e63f5df091d7": "10-Q filed 2026-10-29:\nSG&A expenses increased $39.5 million, or 3.6%, during the nine months ended September 30, 2026, compared to the same period in 2025, primarily due to higher DTC costs of $29.4 million, driven by increased share of marketplaces and rent expense as a result of investments in the channel. Increased compensation costs of $9.8 million and other net increases in other costs of $9.3 million also contributed to the increase. The overall increase in SG&A was partially offset by reduced marketing costs of $9.0 million, driven by the HEYDUDE Brand as part of our previously announced cost savings initiatives.\nGoodwill and Asset impairments. In the three months ended September 30, 2026, and 2025, there were no impairments. During the nine months ended September 30, 2026, there were impairment charges of $3.3 million related to HEYDUDE leasehold improvement assets. Impairments were $738.1 million during the nine months ended September 30, 2025, primarily due to non-cash impairment charges of $430.0 million related to the indefinite-lived HEYDUDE trademark and $307.0 million for HEYDUDE Brand reporting unit goodwill. For additional information, refer to Note 3 — Goodwill and Intangible Assets, Net in the accompanying notes to the condensed consolidated financial statements included in Part I - Item 1. Financial Statements of this Quarterly Report on Form 10-Q.", "sec-chunk:sec-chunk-3e997eb6614cc1510d27ba13f37c651edf893cc9622871479e44d2fd414eeaad": "10-Q filed 2026-10-29:\nCritical Accounting Policies and Estimates\nThe preparation of our condensed consolidated financial statements requires us to make estimates and judgments that affect the reported amounts of assets, liabilities, sales, and expenses, and related disclosure of contingent assets and liabilities. We evaluate our assumptions and estimates on an on-going basis. We base our estimates on historical experience and on various other assumptions that we believe to be reasonable under the circumstances, the results of which form the basis for making judgments about the carrying values of assets and liabilities that are not readily apparent from other sources.\nImpairment of Goodwill and Indefinite-Lived Intangible Assets\nWe evaluate the carrying value of our indefinite-lived intangible assets and goodwill at least annually or when an interim triggering event has occurred indicating potential impairment. During the nine months ended September 30, 2026, there were no triggering events for the HEYDUDE Brand indefinite-lived intangible assets (which consists solely of the HEYDUDE trademark) (the “trademark”) and the HEYDUDE Brand reporting unit (the “reporting unit”) goodwill. Certain factors, such as failure to achieve forecasted revenue growth rates, EBITDA, or increases in the discount rates, have the potential to create variances in the estimated fair values of our goodwill and indefinite-lived intangible assets that could result in impairment charges in future periods.\n27", "consensus:eps_current_year": "Analyst consensus (code-placed) for eps_current_year, fiscal year 2026, USD_per_share: average=14.6275, low=14.55, high=14.69, analysts=15, growth=0.169268"}} -->

**Claim (stances):** Conflicting evidence exists: HEYDUDE impairment charges (E3) and no triggering events for intangible assets (E4) both impact EPS, but no specific figures quantify their net effect on FY2026 earnings.

Source `sec-chunk:sec-chunk-1a9f0f55ae067c9981adc776a56904d9d768ea3c6fe0bf0761a2e63f5df091d7`:

> 10-Q filed 2026-10-29:
> SG&A expenses increased $39.5 million, or 3.6%, during the nine months ended September 30, 2026, compared to the same period in 2025, primarily due to higher DTC costs of $29.4 million, driven by increased share of marketplaces and rent expense as a result of investments in the channel. Increased compensation costs of $9.8 million and other net increases in other costs of $9.3 million also contributed to the increase. The overall increase in SG&A was partially offset by reduced marketing costs of $9.0 million, driven by the HEYDUDE Brand as part of our previously announced cost savings initiatives.
> Goodwill and Asset impairments. In the three months ended September 30, 2026, and 2025, there were no impairments. During the nine months ended September 30, 2026, there were impairment charges of $3.3 million related to HEYDUDE leasehold improvement assets. Impairments were $738.1 million during the nine months ended September 30, 2025, primarily due to non-cash impairment charges of $430.0 million related to the indefinite-lived HEYDUDE trademark and $307.0 million for HEYDUDE Brand reporting unit goodwill. For additional information, refer to Note 3 — Goodwill and Intangible Assets, Net in the accompanying notes to the condensed consolidated financial statements included in Part I - Item 1. Financial Statements of this Quarterly Report on Form 10-Q.

Source `sec-chunk:sec-chunk-3e997eb6614cc1510d27ba13f37c651edf893cc9622871479e44d2fd414eeaad`:

> 10-Q filed 2026-10-29:
> Critical Accounting Policies and Estimates
> The preparation of our condensed consolidated financial statements requires us to make estimates and judgments that affect the reported amounts of assets, liabilities, sales, and expenses, and related disclosure of contingent assets and liabilities. We evaluate our assumptions and estimates on an on-going basis. We base our estimates on historical experience and on various other assumptions that we believe to be reasonable under the circumstances, the results of which form the basis for making judgments about the carrying values of assets and liabilities that are not readily apparent from other sources.
> Impairment of Goodwill and Indefinite-Lived Intangible Assets
> We evaluate the carrying value of our indefinite-lived intangible assets and goodwill at least annually or when an interim triggering event has occurred indicating potential impairment. During the nine months ended September 30, 2026, there were no triggering events for the HEYDUDE Brand indefinite-lived intangible assets (which consists solely of the HEYDUDE trademark) (the “trademark”) and the HEYDUDE Brand reporting unit (the “reporting unit”) goodwill. Certain factors, such as failure to achieve forecasted revenue growth rates, EBITDA, or increases in the discount rates, have the potential to create variances in the estimated fair values of our goodwill and indefinite-lived intangible assets that could result in impairment charges in future periods.
> 27

Source `consensus:eps_current_year`:

> Analyst consensus (code-placed) for eps_current_year, fiscal year 2026, USD_per_share: average=14.6275, low=14.55, high=14.69, analysts=15, growth=0.169268

label:
note:

---

## 28. ETSY:short_thesis_overview.investment_thesis

<!-- claim {"claim_id": "ETSY:short_thesis_overview.investment_thesis", "ticker": "ETSY", "section": "synthesis", "text": "Etsy operates an online marketplace for handmade and unique items, generating revenue through transaction fees and services. The current stock price reflects analysts' expectations, but evidence suggests revenue growth may be below consensus due to seller retention challenges and GMS decline. The main catalyst is the potential impact of the Depop sale on EPS, while risks include the non-recurring nature of the Q3 2026 gain and ongoing seller engagement issues.", "evidence_ids": [], "evidence": {}} -->

**Claim (synthesis):** Etsy operates an online marketplace for handmade and unique items, generating revenue through transaction fees and services. The current stock price reflects analysts' expectations, but evidence suggests revenue growth may be below consensus due to seller retention challenges and GMS decline. The main catalyst is the potential impact of the Depop sale on EPS, while risks include the non-recurring nature of the Q3 2026 gain and ongoing seller engagement issues.

Source `-`:

> (no source cited)

label:
note:

---

## 29. KOSS:current_catalysts[1]

<!-- claim {"claim_id": "KOSS:current_catalysts[1]", "ticker": "KOSS", "section": "catalysts", "text": "Freight Rate Increases: Expected increase in freight rates during the first quarter of fiscal 2027 due to General Rate Increases (GRI) and Peak Season Surcharges (PSS). Could increase shipment costs, affecting margins and EPS.", "evidence_ids": ["sec-chunk:sec-chunk-283c9a5fa4263fe94380939ed2175c23490a4c1c9550637630bc41ca3d12f5c1", "sec-chunk:sec-chunk-a5c680a8c9c0512cc0c8052411da49b0a2f9d9e5393e03aba32a27e3b21e5e98"], "evidence": {"sec-chunk:sec-chunk-283c9a5fa4263fe94380939ed2175c23490a4c1c9550637630bc41ca3d12f5c1": "10-K filed 2026-08-27:\nGross margins vary by customer, product, and markets and, as a result, any shifts in the mix can impact the overall gross margin.\nThe current year’s increase in gross margins is largely fueled by the tariff refunds received during the year for some of the refunds paid between March 2025 and February 2026, along with a favorable customer mix, which included higher volumes of higher margin DTC and sales to certain of our domestic distributors, and a higher margin custom headphone order delivered in the first quarter of fiscal 2026.\nThe adverse impact of the tariffs paid during fiscal year 2026 for product from China and included in the value of the inventory sold throughout the year partially offset the positive margin impacts.\nGlobal freight rates rose from July 2025 to June 2026, driven by regulatory capacity tightening, front-loaded import volumes ahead of the Section 122 tariff expiration on July 24, 2026 and potentially higher imposed tariffs, and elevated fuel costs.\nThe Company maintained stable freight costs throughout the year through its relationship with a dedicated freight forwarder and because nearly 10% of fiscal year sales were custom headphones shipped directly from China with freight costs paid by the customer.\nRates are expected to rise during the first quarter of the coming fiscal year due to General Rate Increases (GRI) and Peak Season Surcharges (PSS).\nThe Company renewed its partnership agreement with the dedicated freight forwarder in May 2026, which will continue to provide access to lower freight rates even if market rates go up.", "sec-chunk:sec-chunk-a5c680a8c9c0512cc0c8052411da49b0a2f9d9e5393e03aba32a27e3b21e5e98": "10-Q filed 2026-10-29:\nShipment costs increased during the first quarter of fiscal 2027 due to general freight rate increases and peak season surcharges driven by heavy early holiday front-loading, peak-season demand, capacity crunches, and geopolitical route pressures from the ongoing Middle East crisis. The Company expects costs of shipments to be consistent or increase in the coming quarter as additional peak season surcharges are assessed. The Company continues its relationship with a dedicated freight forwarder to help mitigate the impact of higher rates. The Company continues to monitor current events and further supply chain and tariff developments in order to be prepared to react as necessary to maintain product availability."}} -->

**Claim (catalysts):** Freight Rate Increases: Expected increase in freight rates during the first quarter of fiscal 2027 due to General Rate Increases (GRI) and Peak Season Surcharges (PSS). Could increase shipment costs, affecting margins and EPS.

Source `sec-chunk:sec-chunk-283c9a5fa4263fe94380939ed2175c23490a4c1c9550637630bc41ca3d12f5c1`:

> 10-K filed 2026-08-27:
> Gross margins vary by customer, product, and markets and, as a result, any shifts in the mix can impact the overall gross margin.
> The current year’s increase in gross margins is largely fueled by the tariff refunds received during the year for some of the refunds paid between March 2025 and February 2026, along with a favorable customer mix, which included higher volumes of higher margin DTC and sales to certain of our domestic distributors, and a higher margin custom headphone order delivered in the first quarter of fiscal 2026.
> The adverse impact of the tariffs paid during fiscal year 2026 for product from China and included in the value of the inventory sold throughout the year partially offset the positive margin impacts.
> Global freight rates rose from July 2025 to June 2026, driven by regulatory capacity tightening, front-loaded import volumes ahead of the Section 122 tariff expiration on July 24, 2026 and potentially higher imposed tariffs, and elevated fuel costs.
> The Company maintained stable freight costs throughout the year through its relationship with a dedicated freight forwarder and because nearly 10% of fiscal year sales were custom headphones shipped directly from China with freight costs paid by the customer.
> Rates are expected to rise during the first quarter of the coming fiscal year due to General Rate Increases (GRI) and Peak Season Surcharges (PSS).
> The Company renewed its partnership agreement with the dedicated freight forwarder in May 2026, which will continue to provide access to lower freight rates even if market rates go up.

Source `sec-chunk:sec-chunk-a5c680a8c9c0512cc0c8052411da49b0a2f9d9e5393e03aba32a27e3b21e5e98`:

> 10-Q filed 2026-10-29:
> Shipment costs increased during the first quarter of fiscal 2027 due to general freight rate increases and peak season surcharges driven by heavy early holiday front-loading, peak-season demand, capacity crunches, and geopolitical route pressures from the ongoing Middle East crisis. The Company expects costs of shipments to be consistent or increase in the coming quarter as additional peak season surcharges are assessed. The Company continues its relationship with a dedicated freight forwarder to help mitigate the impact of higher rates. The Company continues to monitor current events and further supply chain and tariff developments in order to be prepared to react as necessary to maintain product availability.

label:
note:

---

## 30. NKE:market_expectations.guidance[1]

<!-- claim {"claim_id": "NKE:market_expectations.guidance[1]", "ticker": "NKE", "section": "guidance", "text": "fiscal 2027, eps: adjusted diluted earnings per share to be in the range of $1.15 to $1.35", "evidence_ids": ["sec-chunk:sec-chunk-bc3fd9184a537859fe65095ff02ea10dcd05c09a5da80e09ae4e6c4c2903ba98", "sec-chunk:sec-chunk-02f3492d916dc6a552008801bd1f5719ad7d6745f4fbdf4e5e9354e7e26a9bb6", "sec-chunk:sec-chunk-743263ea52d14752dd26dfdaf28a481680754335c2fe979355408fcc75cbe335"], "evidence": {"sec-chunk:sec-chunk-bc3fd9184a537859fe65095ff02ea10dcd05c09a5da80e09ae4e6c4c2903ba98": "8-K filed 2026-11-17:\nFiscal 2027 Outlook\nNIKE, Inc. is reaffirming its guidance for fiscal 2027. The Company continues to expect fiscal 2027 revenue to decline in the high-single digit range and operating income** to decline faster than revenue, resulting in an adjusted operating margin(2) of approximately 6% and adjusted EPS of $1.15 to $1.35, which excludes approximately $0.15 per share of restructuring expenses related to Pace*** for fiscal 2027. The Company expects to return approximately $2.4 billion to shareholders through dividends in fiscal 2027.\n2031 Financial Framework\nNIKE's 2031 financial framework establishes a path to sustainable, profitable growth. Using fiscal 2027 as the base, by fiscal 2031, the Company is targeting approximately $5 billion in incremental revenue growth. Performance Sports are expected to be the primary engine of growth, contributing approximately $4 billion of the incremental $5 billion of revenue growth, with Sportswear contributing approximately $1 billion.\nFiscal 2027 and fiscal 2028 represent a period of investment toward growth, focused on strengthening the underlying quality of the business. Revenue declines are expected to moderate in fiscal 2028, with NIKE targeting a return to market-level revenue growth in fiscal 2029. In fiscal 2030 and fiscal 2031, the Company expects revenue growth to accelerate and exceed market growth as its strategic investments gain traction, revenue quality improves and previously announced productivity initiatives contribute more fully to financial performance.", "sec-chunk:sec-chunk-02f3492d916dc6a552008801bd1f5719ad7d6745f4fbdf4e5e9354e7e26a9bb6": "8-K filed 2026-12-17:\nPace\nIn October 2026, NIKE announced Pace, which is expected to drive approximately $2.5 billion of annualized run-rate savings by fiscal 2031 with benefits beginning in fiscal 2027 and ramping up in fiscal 2029 and fiscal 2030. NIKE expects to incur approximately $1.3 billion in pre-tax charges associated with implementing Pace, which includes $0.3 billion recognized in fiscal 2026 and $0.3 billion expected in fiscal 2027 for severance-related costs.\nThe savings estimate is stated before the expected pre-tax charges described above and any future reinvestment. The expected savings, pre-tax charges and future cash expenditures are estimates and are subject to a number of assumptions, including local law requirements in various jurisdictions. Actual savings, charges and cash expenditures may differ, possibly materially, from these estimates.\nOutlook\nNIKE, Inc. is reaffirming its guidance for fiscal 2027 and continues to expect:\n• Revenues to decline in the high-single digit range.\n• Operating income to decline faster than revenue, resulting in an adjusted operating margin* of approximately 6 percent.\n• Effective tax rate to be in the mid-20 percent range, subject to changes in earnings mix and discrete tax items.\n• Adjusted diluted earnings per share* to be in the range of $1.15 to $1.35, which excludes approximately $0.15 of restructuring expenses related to Pace for fiscal 2027.\n• Shareholder returns of approximately $2.4 billion through dividends.\nConference Call", "sec-chunk:sec-chunk-743263ea52d14752dd26dfdaf28a481680754335c2fe979355408fcc75cbe335": "8-K filed 2026-10-01:\nNIKE expects Pace to deliver approximately $2.5 billion in cumulative savings through fiscal 2031, with approximately $1.0 billion of pre-tax charges, primarily consisting of employee-related costs, through fiscal 2031, in addition to approximately $0.3 billion of severance costs recognized in fiscal 2026. NIKE expects approximately $0.3 billion to be recognized in fiscal 2027.\nThe savings estimate is stated before the expected pre-tax charges described above and any future reinvestment. The expected savings, pre-tax charges and future cash expenditures are estimates and are subject to a number of assumptions, including local law requirements in various jurisdictions. Actual savings, charges and cash expenditures may differ, possibly materially, from these estimates.\nOutlook\n• Revenues are expected to decline high-single digits in fiscal 2027.\n• Effective tax rate for fiscal 2027 is expected to be in the mid-20 percent range, subject to changes in earnings mix and discrete tax items.\n• Adjusted Diluted earnings per share** is expected to be in the range of $1.15 to $1.35, which excludes approximately $0.15 of restructuring expenses related to Pace for fiscal 2027.\nConference Call"}} -->

**Claim (guidance):** fiscal 2027, eps: adjusted diluted earnings per share to be in the range of $1.15 to $1.35

Source `sec-chunk:sec-chunk-bc3fd9184a537859fe65095ff02ea10dcd05c09a5da80e09ae4e6c4c2903ba98`:

> 8-K filed 2026-11-17:
> Fiscal 2027 Outlook
> NIKE, Inc. is reaffirming its guidance for fiscal 2027. The Company continues to expect fiscal 2027 revenue to decline in the high-single digit range and operating income** to decline faster than revenue, resulting in an adjusted operating margin(2) of approximately 6% and adjusted EPS of $1.15 to $1.35, which excludes approximately $0.15 per share of restructuring expenses related to Pace*** for fiscal 2027. The Company expects to return approximately $2.4 billion to shareholders through dividends in fiscal 2027.
> 2031 Financial Framework
> NIKE's 2031 financial framework establishes a path to sustainable, profitable growth. Using fiscal 2027 as the base, by fiscal 2031, the Company is targeting approximately $5 billion in incremental revenue growth. Performance Sports are expected to be the primary engine of growth, contributing approximately $4 billion of the incremental $5 billion of revenue growth, with Sportswear contributing approximately $1 billion.
> Fiscal 2027 and fiscal 2028 represent a period of investment toward growth, focused on strengthening the underlying quality of the business. Revenue declines are expected to moderate in fiscal 2028, with NIKE targeting a return to market-level revenue growth in fiscal 2029. In fiscal 2030 and fiscal 2031, the Company expects revenue growth to accelerate and exceed market growth as its strategic investments gain traction, revenue quality improves and previously announced productivity initiatives contribute more fully to financial performance.

Source `sec-chunk:sec-chunk-02f3492d916dc6a552008801bd1f5719ad7d6745f4fbdf4e5e9354e7e26a9bb6`:

> 8-K filed 2026-12-17:
> Pace
> In October 2026, NIKE announced Pace, which is expected to drive approximately $2.5 billion of annualized run-rate savings by fiscal 2031 with benefits beginning in fiscal 2027 and ramping up in fiscal 2029 and fiscal 2030. NIKE expects to incur approximately $1.3 billion in pre-tax charges associated with implementing Pace, which includes $0.3 billion recognized in fiscal 2026 and $0.3 billion expected in fiscal 2027 for severance-related costs.
> The savings estimate is stated before the expected pre-tax charges described above and any future reinvestment. The expected savings, pre-tax charges and future cash expenditures are estimates and are subject to a number of assumptions, including local law requirements in various jurisdictions. Actual savings, charges and cash expenditures may differ, possibly materially, from these estimates.
> Outlook
> NIKE, Inc. is reaffirming its guidance for fiscal 2027 and continues to expect:
> • Revenues to decline in the high-single digit range.
> • Operating income to decline faster than revenue, resulting in an adjusted operating margin* of approximately 6 percent.
> • Effective tax rate to be in the mid-20 percent range, subject to changes in earnings mix and discrete tax items.
> • Adjusted diluted earnings per share* to be in the range of $1.15 to $1.35, which excludes approximately $0.15 of restructuring expenses related to Pace for fiscal 2027.
> • Shareholder returns of approximately $2.4 billion through dividends.
> Conference Call

Source `sec-chunk:sec-chunk-743263ea52d14752dd26dfdaf28a481680754335c2fe979355408fcc75cbe335`:

> 8-K filed 2026-10-01:
> NIKE expects Pace to deliver approximately $2.5 billion in cumulative savings through fiscal 2031, with approximately $1.0 billion of pre-tax charges, primarily consisting of employee-related costs, through fiscal 2031, in addition to approximately $0.3 billion of severance costs recognized in fiscal 2026. NIKE expects approximately $0.3 billion to be recognized in fiscal 2027.
> The savings estimate is stated before the expected pre-tax charges described above and any future reinvestment. The expected savings, pre-tax charges and future cash expenditures are estimates and are subject to a number of assumptions, including local law requirements in various jurisdictions. Actual savings, charges and cash expenditures may differ, possibly materially, from these estimates.
> Outlook
> • Revenues are expected to decline high-single digits in fiscal 2027.
> • Effective tax rate for fiscal 2027 is expected to be in the mid-20 percent range, subject to changes in earnings mix and discrete tax items.
> • Adjusted Diluted earnings per share** is expected to be in the range of $1.15 to $1.35, which excludes approximately $0.15 of restructuring expenses related to Pace for fiscal 2027.
> Conference Call

label:
note:

---

## 31. AAPL:asset_overview.historical_financial_context[0]

<!-- claim {"claim_id": "AAPL:asset_overview.historical_financial_context[0]", "ticker": "AAPL", "section": "overview", "text": "Revenue grew by 15.1% in FY2026 compared to FY2025, reaching $478.8 billion (F1, F6).", "evidence_ids": ["sec-fact:0000320193:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-09-28:2026-09-26:0000320193-26-000026", "sec-fact:0000320193:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2024-09-29:2025-09-27:0000320193-26-000026"], "evidence": {"sec-fact:0000320193:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-09-28:2026-09-26:0000320193-26-000026": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2025-09-28 to 2026-09-26: 478,834,000,000.00 USD (filed 2026-11-03)\nCode-computed figures that use this fact:\n- revenue_growth_latest_fiscal_year (2026-09-26): value=0.150598\n- operating_margin_latest_fiscal_year (2026-09-26): value=0.3301\n- free_cash_flow_margin_latest_fiscal_year (2026-09-26): value=0.28414\n- consensus_revenue_growth_current_year (FY2027e vs FY2026): value=0.104063\n- reported_revenue_growth_last_year (FY2026 vs FY2025): value=0.150598\n- revenue_growth_acceleration (FY2027e growth minus FY2026 growth): value=-0.0465352\n- exposure_map (2026-09-26): revenue_share=0.53066\n- exposure_map (2026-09-26): revenue_share=0.0792112\n- exposure_map (2026-09-26): revenue_share=0.0583271\n- exposure_map (2026-09-26): revenue_share=0.0742992\n- exposure_map (2026-09-26): revenue_share=0.257503\n- points: fiscal_year=2026, revenue=4.78834e+11, growth=0.150598", "sec-fact:0000320193:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2024-09-29:2025-09-27:0000320193-26-000026": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2024-09-29 to 2025-09-27: 416,161,000,000.00 USD (filed 2026-11-03)\nCode-computed figures that use this fact:\n- revenue_growth_latest_fiscal_year (2026-09-26): value=0.150598\n- reported_revenue_growth_last_year (FY2026 vs FY2025): value=0.150598\n- revenue_growth_two_year_average (FY2025 to FY2027e, per year): value=0.12709\n- points: fiscal_year=2025, revenue=4.16161e+11, growth=0.0642551"}} -->

**Claim (overview):** Revenue grew by 15.1% in FY2026 compared to FY2025, reaching $478.8 billion (F1, F6).

Source `sec-fact:0000320193:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-09-28:2026-09-26:0000320193-26-000026`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2025-09-28 to 2026-09-26: 478,834,000,000.00 USD (filed 2026-11-03)
> Code-computed figures that use this fact:
> - revenue_growth_latest_fiscal_year (2026-09-26): value=0.150598
> - operating_margin_latest_fiscal_year (2026-09-26): value=0.3301
> - free_cash_flow_margin_latest_fiscal_year (2026-09-26): value=0.28414
> - consensus_revenue_growth_current_year (FY2027e vs FY2026): value=0.104063
> - reported_revenue_growth_last_year (FY2026 vs FY2025): value=0.150598
> - revenue_growth_acceleration (FY2027e growth minus FY2026 growth): value=-0.0465352
> - exposure_map (2026-09-26): revenue_share=0.53066
> - exposure_map (2026-09-26): revenue_share=0.0792112
> - exposure_map (2026-09-26): revenue_share=0.0583271
> - exposure_map (2026-09-26): revenue_share=0.0742992
> - exposure_map (2026-09-26): revenue_share=0.257503
> - points: fiscal_year=2026, revenue=4.78834e+11, growth=0.150598

Source `sec-fact:0000320193:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2024-09-29:2025-09-27:0000320193-26-000026`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2024-09-29 to 2025-09-27: 416,161,000,000.00 USD (filed 2026-11-03)
> Code-computed figures that use this fact:
> - revenue_growth_latest_fiscal_year (2026-09-26): value=0.150598
> - reported_revenue_growth_last_year (FY2026 vs FY2025): value=0.150598
> - revenue_growth_two_year_average (FY2025 to FY2027e, per year): value=0.12709
> - points: fiscal_year=2025, revenue=4.16161e+11, growth=0.0642551

label:
note:

---

## 32. HLIT:current_position.business_health.summary

<!-- claim {"claim_id": "HLIT:current_position.business_health.summary", "ticker": "HLIT", "section": "position", "text": "FY2025 revenue fell by 26.2%, but Q4 2026 revenue grew 64.5% YoY, and operating margin improved to 17.6% from 4.5% the prior year.", "evidence_ids": ["sec-fact:0000851310:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-01-01:2025-12-31:0001193125-26-067506", "sec-fact:0000851310:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2024-01-01:2024-12-31:0001193125-26-067506", "sec-fact:0000851310:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2026-07-04:2026-10-02:0001193125-26-451855", "sec-fact:0000851310:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-06-28:2025-09-26:0001193125-26-451855", "sec-fact:0000851310:us-gaap:OperatingIncomeLoss:USD:2026-07-04:2026-10-02:0001193125-26-451855", "sec-fact:0000851310:us-gaap:OperatingIncomeLoss:USD:2025-06-28:2025-09-26:0001193125-26-451855"], "evidence": {"sec-fact:0000851310:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-01-01:2025-12-31:0001193125-26-067506": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2025-01-01 to 2025-12-31: 360,523,000.00 USD (filed 2026-02-24)\nCode-computed figures that use this fact:\n- revenue_growth_latest_fiscal_year (2025-12-31): value=-0.261526\n- operating_margin_latest_fiscal_year (2025-12-31): value=0.0390544\n- free_cash_flow_margin_latest_fiscal_year (2025-12-31): value=0.268737\n- consensus_revenue_growth_current_year (FY2026e vs FY2025): value=0.510624\n- reported_revenue_growth_last_year (FY2025 vs FY2024): value=-0.261526\n- revenue_growth_acceleration (FY2026e growth minus FY2025 growth): value=0.77215\n- points: fiscal_year=2025, revenue=3.60523e+08, growth=-0.261526", "sec-fact:0000851310:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2024-01-01:2024-12-31:0001193125-26-067506": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2024-01-01 to 2024-12-31: 488,200,000.00 USD (filed 2026-02-24)\nCode-computed figures that use this fact:\n- revenue_growth_latest_fiscal_year (2025-12-31): value=-0.261526\n- reported_revenue_growth_last_year (FY2025 vs FY2024): value=-0.261526\n- revenue_growth_two_year_average (FY2024 to FY2026e, per year): value=0.0561992\n- points: fiscal_year=2024, revenue=4.882e+08, growth=0.256686", "sec-fact:0000851310:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2026-07-04:2026-10-02:0001193125-26-451855": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2026-07-04 to 2026-10-02: 148,838,000.00 USD (filed 2026-11-06)\nCode-computed figures that use this fact:\n- quarter_revenue_growth_year_over_year (2026-10-02): value=0.644764\n- quarter_operating_margin (2026-10-02): value=0.175755", "sec-fact:0000851310:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-06-28:2025-09-26:0001193125-26-451855": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2025-06-28 to 2025-09-26: 90,492,000.00 USD (filed 2026-11-06)\nCode-computed figures that use this fact:\n- quarter_revenue_growth_year_over_year (2026-10-02): value=0.644764\n- quarter_operating_margin_prior_year (2025-09-26): value=0.0445343", "sec-fact:0000851310:us-gaap:OperatingIncomeLoss:USD:2026-07-04:2026-10-02:0001193125-26-451855": "SEC Company Facts us-gaap:OperatingIncomeLoss 2026-07-04 to 2026-10-02: 26,159,000.00 USD (filed 2026-11-06)\nCode-computed figures that use this fact:\n- quarter_operating_income_growth_year_over_year (2026-10-02): value=5.49107\n- quarter_operating_margin (2026-10-02): value=0.175755", "sec-fact:0000851310:us-gaap:OperatingIncomeLoss:USD:2025-06-28:2025-09-26:0001193125-26-451855": "SEC Company Facts us-gaap:OperatingIncomeLoss 2025-06-28 to 2025-09-26: 4,030,000.00 USD (filed 2026-11-06)\nCode-computed figures that use this fact:\n- quarter_operating_income_growth_year_over_year (2026-10-02): value=5.49107\n- quarter_operating_margin_prior_year (2025-09-26): value=0.0445343"}} -->

**Claim (position):** FY2025 revenue fell by 26.2%, but Q4 2026 revenue grew 64.5% YoY, and operating margin improved to 17.6% from 4.5% the prior year.

Source `sec-fact:0000851310:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-01-01:2025-12-31:0001193125-26-067506`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2025-01-01 to 2025-12-31: 360,523,000.00 USD (filed 2026-02-24)
> Code-computed figures that use this fact:
> - revenue_growth_latest_fiscal_year (2025-12-31): value=-0.261526
> - operating_margin_latest_fiscal_year (2025-12-31): value=0.0390544
> - free_cash_flow_margin_latest_fiscal_year (2025-12-31): value=0.268737
> - consensus_revenue_growth_current_year (FY2026e vs FY2025): value=0.510624
> - reported_revenue_growth_last_year (FY2025 vs FY2024): value=-0.261526
> - revenue_growth_acceleration (FY2026e growth minus FY2025 growth): value=0.77215
> - points: fiscal_year=2025, revenue=3.60523e+08, growth=-0.261526

Source `sec-fact:0000851310:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2024-01-01:2024-12-31:0001193125-26-067506`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2024-01-01 to 2024-12-31: 488,200,000.00 USD (filed 2026-02-24)
> Code-computed figures that use this fact:
> - revenue_growth_latest_fiscal_year (2025-12-31): value=-0.261526
> - reported_revenue_growth_last_year (FY2025 vs FY2024): value=-0.261526
> - revenue_growth_two_year_average (FY2024 to FY2026e, per year): value=0.0561992
> - points: fiscal_year=2024, revenue=4.882e+08, growth=0.256686

Source `sec-fact:0000851310:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2026-07-04:2026-10-02:0001193125-26-451855`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2026-07-04 to 2026-10-02: 148,838,000.00 USD (filed 2026-11-06)
> Code-computed figures that use this fact:
> - quarter_revenue_growth_year_over_year (2026-10-02): value=0.644764
> - quarter_operating_margin (2026-10-02): value=0.175755

Source `sec-fact:0000851310:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-06-28:2025-09-26:0001193125-26-451855`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2025-06-28 to 2025-09-26: 90,492,000.00 USD (filed 2026-11-06)
> Code-computed figures that use this fact:
> - quarter_revenue_growth_year_over_year (2026-10-02): value=0.644764
> - quarter_operating_margin_prior_year (2025-09-26): value=0.0445343

Source `sec-fact:0000851310:us-gaap:OperatingIncomeLoss:USD:2026-07-04:2026-10-02:0001193125-26-451855`:

> SEC Company Facts us-gaap:OperatingIncomeLoss 2026-07-04 to 2026-10-02: 26,159,000.00 USD (filed 2026-11-06)
> Code-computed figures that use this fact:
> - quarter_operating_income_growth_year_over_year (2026-10-02): value=5.49107
> - quarter_operating_margin (2026-10-02): value=0.175755

Source `sec-fact:0000851310:us-gaap:OperatingIncomeLoss:USD:2025-06-28:2025-09-26:0001193125-26-451855`:

> SEC Company Facts us-gaap:OperatingIncomeLoss 2025-06-28 to 2025-09-26: 4,030,000.00 USD (filed 2026-11-06)
> Code-computed figures that use this fact:
> - quarter_operating_income_growth_year_over_year (2026-10-02): value=5.49107
> - quarter_operating_margin_prior_year (2025-09-26): value=0.0445343

label:
note:

---

## 33. CAT:thesis_risks_and_invalidation.risks[1]

<!-- claim {"claim_id": "CAT:thesis_risks_and_invalidation.risks[1]", "ticker": "CAT", "section": "risks", "text": "Significant legal proceedings, investigations, or tax exposures could result in fines, penalties, or settlements that reduce earnings.", "evidence_ids": ["sec-chunk:sec-chunk-f1bb506dbe1606e9da3bbf61ed5e045d43f4363a3f14a6a7f0cee17354bcb95f"], "evidence": {"sec-chunk:sec-chunk-f1bb506dbe1606e9da3bbf61ed5e045d43f4363a3f14a6a7f0cee17354bcb95f": "10-K filed 2026-02-13:\nFor information regarding additional legal matters related to our taxes, please see Note 6 — “Income taxes” and Note 22 — “Environmental and legal matters” of Part II, Item 8 “Financial Statements and Supplementary Data” to this Annual Report on Form 10-K.\nCosts associated with lawsuits or investigations or adverse rulings in enforcement or other legal proceedings may have an adverse effect on our results of operations.\nWe are subject to a variety of legal proceedings and legal compliance risks in virtually every part of the world. We face risk of exposure to various types of claims, lawsuits and government investigations. We are involved in various claims and lawsuits related to product design, manufacture and performance liability (including claimed asbestos exposure), contracts, employment issues, environmental matters, intellectual property rights, tax, securities and other legal proceedings that arise in and outside of the ordinary course of our business. The industries in which we operate are also periodically reviewed or investigated by regulators, which could lead to enforcement actions, fines and penalties or the assertion of private litigation claims. It is not possible to predict with certainty the outcome of claims, investigations and lawsuits, and we could in the future incur judgments, fines or penalties or enter into settlements of lawsuits and claims that could have an adverse effect on our reputation, business, results of operations or financial condition in any particular period."}} -->

**Claim (risks):** Significant legal proceedings, investigations, or tax exposures could result in fines, penalties, or settlements that reduce earnings.

Source `sec-chunk:sec-chunk-f1bb506dbe1606e9da3bbf61ed5e045d43f4363a3f14a6a7f0cee17354bcb95f`:

> 10-K filed 2026-02-13:
> For information regarding additional legal matters related to our taxes, please see Note 6 — “Income taxes” and Note 22 — “Environmental and legal matters” of Part II, Item 8 “Financial Statements and Supplementary Data” to this Annual Report on Form 10-K.
> Costs associated with lawsuits or investigations or adverse rulings in enforcement or other legal proceedings may have an adverse effect on our results of operations.
> We are subject to a variety of legal proceedings and legal compliance risks in virtually every part of the world. We face risk of exposure to various types of claims, lawsuits and government investigations. We are involved in various claims and lawsuits related to product design, manufacture and performance liability (including claimed asbestos exposure), contracts, employment issues, environmental matters, intellectual property rights, tax, securities and other legal proceedings that arise in and outside of the ordinary course of our business. The industries in which we operate are also periodically reviewed or investigated by regulators, which could lead to enforcement actions, fines and penalties or the assertion of private litigation claims. It is not possible to predict with certainty the outcome of claims, investigations and lawsuits, and we could in the future incur judgments, fines or penalties or enter into settlements of lawsuits and claims that could have an adverse effect on our reputation, business, results of operations or financial condition in any particular period.

label:
note:

---

## 34. JPM:short_thesis_overview.stances[3].reasoning

<!-- claim {"claim_id": "JPM:short_thesis_overview.stances[3].reasoning", "ticker": "JPM", "section": "stances", "text": "No evidence directly supports whether FY2027 EPS will be above, below, or in line with the consensus range of $24.05 to $27.54 per share.", "evidence_ids": [], "evidence": {"consensus:eps_next_year": "Analyst consensus (code-placed) for eps_next_year, fiscal year 2027, USD_per_share: average=25.6414, low=24.05, high=27.54, analysts=15, growth=0.0742063"}} -->

**Claim (stances):** No evidence directly supports whether FY2027 EPS will be above, below, or in line with the consensus range of $24.05 to $27.54 per share.

Source `consensus:eps_next_year`:

> Analyst consensus (code-placed) for eps_next_year, fiscal year 2027, USD_per_share: average=25.6414, low=24.05, high=27.54, analysts=15, growth=0.0742063

label:
note:

---

## 35. AAPL:short_thesis_overview.principal_limitations[3]

<!-- claim {"claim_id": "AAPL:short_thesis_overview.principal_limitations[3]", "ticker": "AAPL", "section": "synthesis", "text": "No clarity on how the company plans to mitigate AI-related privacy risks.", "evidence_ids": ["sec-chunk:sec-chunk-695fc6865d2a829526e8bca22cc281548bf86f2fbc566e32276ab11aed9c1d3a"], "evidence": {"sec-chunk:sec-chunk-695fc6865d2a829526e8bca22cc281548bf86f2fbc566e32276ab11aed9c1d3a": "10-K filed 2026-11-03:\nThird-party developers may also engage in fraudulent, deceptive or illegal conduct that could harm the Company’s business, customers and reputation. Despite the Company’s significant investment in review processes, security measures and other controls designed to prevent abuse of its platforms, some third-party developers have engaged, and may in the future engage, in fraudulent activity or other illegal or improper behavior and the Company may not be able to timely or effectively prevent, detect or remediate such conduct. These risks may be exacerbated by the use of artificial intelligence by bad actors seeking to circumvent the Company’s review processes, security measures and other controls. Any such conduct, or the perception that the Company has failed to adequately prevent, detect or respond to such risks, could damage customer trust and the Company’s brand and reputation, result in a decline in customer use of the Company’s products and services, and subject the Company to litigation, regulatory investigations, fines or other legal liability.\nAny of the foregoing can materially adversely affect the Company’s business, reputation, revenue, gross margin, results of operations, financial condition and stock price.\nThe Company may be unable to obtain or create digital content that appeals to the Company’s customers or to make such content available on commercially reasonable terms."}} -->

**Claim (synthesis):** No clarity on how the company plans to mitigate AI-related privacy risks.

Source `sec-chunk:sec-chunk-695fc6865d2a829526e8bca22cc281548bf86f2fbc566e32276ab11aed9c1d3a`:

> 10-K filed 2026-11-03:
> Third-party developers may also engage in fraudulent, deceptive or illegal conduct that could harm the Company’s business, customers and reputation. Despite the Company’s significant investment in review processes, security measures and other controls designed to prevent abuse of its platforms, some third-party developers have engaged, and may in the future engage, in fraudulent activity or other illegal or improper behavior and the Company may not be able to timely or effectively prevent, detect or remediate such conduct. These risks may be exacerbated by the use of artificial intelligence by bad actors seeking to circumvent the Company’s review processes, security measures and other controls. Any such conduct, or the perception that the Company has failed to adequately prevent, detect or respond to such risks, could damage customer trust and the Company’s brand and reputation, result in a decline in customer use of the Company’s products and services, and subject the Company to litigation, regulatory investigations, fines or other legal liability.
> Any of the foregoing can materially adversely affect the Company’s business, reputation, revenue, gross margin, results of operations, financial condition and stock price.
> The Company may be unable to obtain or create digital content that appeals to the Company’s customers or to make such content available on commercially reasonable terms.

label:
note:

---

## 36. MA:current_catalysts[3]

<!-- claim {"claim_id": "MA:current_catalysts[3]", "ticker": "MA", "section": "catalysts", "text": "Brand Partnership with McLaren Formula 1 Team: The company became the official naming partner of the McLaren Formula 1 Team starting with the 2026 season. Could increase revenue_current_year and revenue_next_year through enhanced brand visibility and customer engagement.", "evidence_ids": ["sec-chunk:sec-chunk-84a403cedf93f94d4e0f82bff803bf65185d25410b9b406d20b124f06763ae35"], "evidence": {"sec-chunk:sec-chunk-84a403cedf93f94d4e0f82bff803bf65185d25410b9b406d20b124f06763ae35": "10-K filed 2026-02-11:\nBrand\nOur brand plays an important role in building preference for our products and services, from the primary Mastercard brand to Maestro and Cirrus. We manage our brands across all aspects of our strategic priorities – consumer payments, commercial and new payment flows, and services and other solutions – to reinforce the connectivity and value of our offerings across our broad customer base. We bring our brand to life through a range of activities, including advertising, promotions and sponsorships, customer events, digital marketing, mobile marketing and social media initiatives. Over the course of nearly 30 years, “Priceless®” has evolved from an advertising campaign in more than 120 countries worldwide to a broader platform that reinforces special memories, passions and experiences in people’s personal and business lives. In all of its forms, the brand delivers a consistent, recognizable message that supports and promotes the benefits, acceptance and usage of our products and services around the globe. | Key 2025 Developments\n• In 2025, Mastercard announced it would become the official naming partner of the McLaren Formula 1 Team, starting with the 2026 season."}} -->

**Claim (catalysts):** Brand Partnership with McLaren Formula 1 Team: The company became the official naming partner of the McLaren Formula 1 Team starting with the 2026 season. Could increase revenue_current_year and revenue_next_year through enhanced brand visibility and customer engagement.

Source `sec-chunk:sec-chunk-84a403cedf93f94d4e0f82bff803bf65185d25410b9b406d20b124f06763ae35`:

> 10-K filed 2026-02-11:
> Brand
> Our brand plays an important role in building preference for our products and services, from the primary Mastercard brand to Maestro and Cirrus. We manage our brands across all aspects of our strategic priorities – consumer payments, commercial and new payment flows, and services and other solutions – to reinforce the connectivity and value of our offerings across our broad customer base. We bring our brand to life through a range of activities, including advertising, promotions and sponsorships, customer events, digital marketing, mobile marketing and social media initiatives. Over the course of nearly 30 years, “Priceless®” has evolved from an advertising campaign in more than 120 countries worldwide to a broader platform that reinforces special memories, passions and experiences in people’s personal and business lives. In all of its forms, the brand delivers a consistent, recognizable message that supports and promotes the benefits, acceptance and usage of our products and services around the globe. | Key 2025 Developments
> • In 2025, Mastercard announced it would become the official naming partner of the McLaren Formula 1 Team, starting with the 2026 season.

label:
note:

---

## 37. UNH:market_expectations.guidance[0]

<!-- claim {"claim_id": "UNH:market_expectations.guidance[0]", "ticker": "UNH", "section": "guidance", "text": "full-year 2027, revenue: revenues greater than $457 billion", "evidence_ids": ["sec-chunk:sec-chunk-c310dd7ade9482156d1647151283854659b1652592d8395dad9baccfeb330451"], "evidence": {"sec-chunk:sec-chunk-c310dd7ade9482156d1647151283854659b1652592d8395dad9baccfeb330451": "8-K filed 2026-12-15:\nItem 7.01 Regulation FD Disclosure.\nAs previously announced, UnitedHealth Group Incorporated (the “Company”) will host its 2026 Enterprise Summit on Wednesday, December 16, 2026. The Company will discuss its projected 2026 results at the summit and now expects 2026 net earnings of ~$19.40 per share and adjusted net earnings of ~$20.75 per share. The Company will also introduce its 2027 outlook, which includes revenues greater than $457 billion, net earnings greater than $22.30 per share and adjusted net earnings greater than $23.50 per share. Cash flows from operations are expected to be greater than $25 billion.\nThe Company will livestream the presentation and management question-and-answer portion of the summit beginning at 8:00 a.m. EST on its Investor Relations page at www.unitedhealthgroup.com, with meeting materials available beginning at 6:30 a.m. EST. A replay of the conference will be available on the Company web site."}} -->

**Claim (guidance):** full-year 2027, revenue: revenues greater than $457 billion

Source `sec-chunk:sec-chunk-c310dd7ade9482156d1647151283854659b1652592d8395dad9baccfeb330451`:

> 8-K filed 2026-12-15:
> Item 7.01 Regulation FD Disclosure.
> As previously announced, UnitedHealth Group Incorporated (the “Company”) will host its 2026 Enterprise Summit on Wednesday, December 16, 2026. The Company will discuss its projected 2026 results at the summit and now expects 2026 net earnings of ~$19.40 per share and adjusted net earnings of ~$20.75 per share. The Company will also introduce its 2027 outlook, which includes revenues greater than $457 billion, net earnings greater than $22.30 per share and adjusted net earnings greater than $23.50 per share. Cash flows from operations are expected to be greater than $25 billion.
> The Company will livestream the presentation and management question-and-answer portion of the summit beginning at 8:00 a.m. EST on its Investor Relations page at www.unitedhealthgroup.com, with meeting materials available beginning at 6:30 a.m. EST. A replay of the conference will be available on the Company web site.

label:
note:

---

## 38. WING:asset_overview.main_economic_drivers[4]

<!-- claim {"claim_id": "WING:asset_overview.main_economic_drivers[4]", "ticker": "WING", "section": "overview", "text": "Macroeconomic conditions affecting consumer discretionary spending, which could impact restaurant sales and franchisee profitability.", "evidence_ids": ["sec-chunk:sec-chunk-9062c9b9e0e23c5f7f5391a5379c6e12d9fe683577bc0fb1a9bb652e2718e2a5"], "evidence": {"sec-chunk:sec-chunk-9062c9b9e0e23c5f7f5391a5379c6e12d9fe683577bc0fb1a9bb652e2718e2a5": "10-K filed 2026-02-18:\nEconomic conditions have adversely affected and could continue to adversely affect our business, financial condition, and results of operations.\nOur business, financial condition, and results of operations have been, and could continue to be, adversely affected by changes in macroeconomic conditions beyond our control, which have impacted consumer behavior, including consumers’ ability or willingness to spend discretionary income on dining away from home. As a restaurant company dependent on consumer discretionary spending, our business and financial results are sensitive to changes in, or uncertainty about, macroeconomic conditions. An economic slowdown or recession may cause consumers to reduce dining frequency, limit or reduce overall spending, or shift toward lower-priced alternatives. Consumer discretionary spending may be adversely affected by factors such as changes in income, job losses, inflation, changes in interest rates, reduced access to credit, changes in economic policy, or geopolitical instability. If adverse economic conditions or uncertainty persist or worsen, consumers may make longer-lasting changes to their discretionary purchasing behavior, including dining out less frequently. These and other macroeconomic factors could adversely affect restaurant sales, growth, franchisee profitability, and our development plans, which could harm our business, financial condition, and results of operations.\nUnexpected events have impacted and may in the future impact our business, financial condition and results of operations."}} -->

**Claim (overview):** Macroeconomic conditions affecting consumer discretionary spending, which could impact restaurant sales and franchisee profitability.

Source `sec-chunk:sec-chunk-9062c9b9e0e23c5f7f5391a5379c6e12d9fe683577bc0fb1a9bb652e2718e2a5`:

> 10-K filed 2026-02-18:
> Economic conditions have adversely affected and could continue to adversely affect our business, financial condition, and results of operations.
> Our business, financial condition, and results of operations have been, and could continue to be, adversely affected by changes in macroeconomic conditions beyond our control, which have impacted consumer behavior, including consumers’ ability or willingness to spend discretionary income on dining away from home. As a restaurant company dependent on consumer discretionary spending, our business and financial results are sensitive to changes in, or uncertainty about, macroeconomic conditions. An economic slowdown or recession may cause consumers to reduce dining frequency, limit or reduce overall spending, or shift toward lower-priced alternatives. Consumer discretionary spending may be adversely affected by factors such as changes in income, job losses, inflation, changes in interest rates, reduced access to credit, changes in economic policy, or geopolitical instability. If adverse economic conditions or uncertainty persist or worsen, consumers may make longer-lasting changes to their discretionary purchasing behavior, including dining out less frequently. These and other macroeconomic factors could adversely affect restaurant sales, growth, franchisee profitability, and our development plans, which could harm our business, financial condition, and results of operations.
> Unexpected events have impacted and may in the future impact our business, financial condition and results of operations.

label:
note:

---

## 39. NVDA:current_position.business_health.summary

<!-- claim {"claim_id": "NVDA:current_position.business_health.summary", "ticker": "NVDA", "section": "position", "text": "NVIDIA's latest fiscal year showed 65.5% revenue growth and 60.4% operating margin. Free cash flow was $96.68 billion, with a 44.8% margin. Net debt was $3.28 billion, and net debt to operating income was 2.5%. Share count history is unavailable.", "evidence_ids": ["sec-fact:0001045810:us-gaap:Revenues:USD:2025-01-27:2026-01-25:0001045810-26-000021", "sec-fact:0001045810:us-gaap:Revenues:USD:2024-01-29:2025-01-26:0001045810-26-000021", "sec-fact:0001045810:us-gaap:OperatingIncomeLoss:USD:2025-01-27:2026-01-25:0001045810-26-000021", "sec-fact:0001045810:us-gaap:NetCashProvidedByUsedInOperatingActivities:USD:2025-01-27:2026-01-25:0001045810-26-000021", "sec-fact:0001045810:us-gaap:PaymentsToAcquireProductiveAssets:USD:2025-01-27:2026-01-25:0001045810-26-000021", "sec-fact:0001045810:us-gaap:LongTermDebt:USD:instant:2026-10-25:0001045810-26-000101", "sec-fact:0001045810:us-gaap:CashAndCashEquivalentsAtCarryingValue:USD:instant:2026-10-25:0001045810-26-000101"], "evidence": {"sec-fact:0001045810:us-gaap:Revenues:USD:2025-01-27:2026-01-25:0001045810-26-000021": "SEC Company Facts us-gaap:Revenues 2025-01-27 to 2026-01-25: 215,938,000,000.00 USD (filed 2026-02-25)\nCode-computed figures that use this fact:\n- revenue_growth_latest_fiscal_year (2026-01-25): value=0.654735\n- operating_margin_latest_fiscal_year (2026-01-25): value=0.603817\n- free_cash_flow_margin_latest_fiscal_year (2026-01-25): value=0.447703\n- consensus_revenue_growth_current_year (FY2027e vs FY2026): value=0.959906\n- reported_revenue_growth_last_year (FY2026 vs FY2025): value=0.654735\n- revenue_growth_acceleration (FY2027e growth minus FY2026 growth): value=0.305171\n- exposure_map (2026-01-25): revenue_share=0.895993\n- exposure_map (2026-01-25): revenue_share=0.104007\n- points: fiscal_year=2026, revenue=2.15938e+11, growth=0.654735", "sec-fact:0001045810:us-gaap:Revenues:USD:2024-01-29:2025-01-26:0001045810-26-000021": "SEC Company Facts us-gaap:Revenues 2024-01-29 to 2025-01-26: 130,497,000,000.00 USD (filed 2026-02-25)\nCode-computed figures that use this fact:\n- revenue_growth_latest_fiscal_year (2026-01-25): value=0.654735\n- reported_revenue_growth_last_year (FY2026 vs FY2025): value=0.654735\n- revenue_growth_two_year_average (FY2025 to FY2027e, per year): value=0.800868\n- points: fiscal_year=2025, revenue=1.30497e+11, growth=1.14203", "sec-fact:0001045810:us-gaap:OperatingIncomeLoss:USD:2025-01-27:2026-01-25:0001045810-26-000021": "SEC Company Facts us-gaap:OperatingIncomeLoss 2025-01-27 to 2026-01-25: 130,387,000,000.00 USD (filed 2026-02-25)\nCode-computed figures that use this fact:\n- operating_margin_latest_fiscal_year (2026-01-25): value=0.603817\n- net_debt_to_operating_income (2026-10-25): value=0.0251712", "sec-fact:0001045810:us-gaap:NetCashProvidedByUsedInOperatingActivities:USD:2025-01-27:2026-01-25:0001045810-26-000021": "SEC Company Facts us-gaap:NetCashProvidedByUsedInOperatingActivities 2025-01-27 to 2026-01-25: 102,718,000,000.00 USD (filed 2026-02-25)\nCode-computed figures that use this fact:\n- free_cash_flow_latest_fiscal_year (2026-01-25): value=9.6676e+10\n- free_cash_flow_margin_latest_fiscal_year (2026-01-25): value=0.447703", "sec-fact:0001045810:us-gaap:PaymentsToAcquireProductiveAssets:USD:2025-01-27:2026-01-25:0001045810-26-000021": "SEC Company Facts us-gaap:PaymentsToAcquireProductiveAssets 2025-01-27 to 2026-01-25: 6,042,000,000.00 USD (filed 2026-02-25)\nCode-computed figures that use this fact:\n- free_cash_flow_latest_fiscal_year (2026-01-25): value=9.6676e+10\n- free_cash_flow_margin_latest_fiscal_year (2026-01-25): value=0.447703", "sec-fact:0001045810:us-gaap:LongTermDebt:USD:instant:2026-10-25:0001045810-26-000101": "SEC Company Facts us-gaap:LongTermDebt at 2026-10-25: 32,371,000,000.00 USD (filed 2026-12-09)\nCode-computed figures that use this fact:\n- net_debt_latest (2026-10-25): value=3.282e+09\n- net_debt_to_operating_income (2026-10-25): value=0.0251712", "sec-fact:0001045810:us-gaap:CashAndCashEquivalentsAtCarryingValue:USD:instant:2026-10-25:0001045810-26-000101": "SEC Company Facts us-gaap:CashAndCashEquivalentsAtCarryingValue at 2026-10-25: 29,089,000,000.00 USD (filed 2026-12-09)\nCode-computed figures that use this fact:\n- net_debt_latest (2026-10-25): value=3.282e+09\n- net_debt_to_operating_income (2026-10-25): value=0.0251712"}} -->

**Claim (position):** NVIDIA's latest fiscal year showed 65.5% revenue growth and 60.4% operating margin. Free cash flow was $96.68 billion, with a 44.8% margin. Net debt was $3.28 billion, and net debt to operating income was 2.5%. Share count history is unavailable.

Source `sec-fact:0001045810:us-gaap:Revenues:USD:2025-01-27:2026-01-25:0001045810-26-000021`:

> SEC Company Facts us-gaap:Revenues 2025-01-27 to 2026-01-25: 215,938,000,000.00 USD (filed 2026-02-25)
> Code-computed figures that use this fact:
> - revenue_growth_latest_fiscal_year (2026-01-25): value=0.654735
> - operating_margin_latest_fiscal_year (2026-01-25): value=0.603817
> - free_cash_flow_margin_latest_fiscal_year (2026-01-25): value=0.447703
> - consensus_revenue_growth_current_year (FY2027e vs FY2026): value=0.959906
> - reported_revenue_growth_last_year (FY2026 vs FY2025): value=0.654735
> - revenue_growth_acceleration (FY2027e growth minus FY2026 growth): value=0.305171
> - exposure_map (2026-01-25): revenue_share=0.895993
> - exposure_map (2026-01-25): revenue_share=0.104007
> - points: fiscal_year=2026, revenue=2.15938e+11, growth=0.654735

Source `sec-fact:0001045810:us-gaap:Revenues:USD:2024-01-29:2025-01-26:0001045810-26-000021`:

> SEC Company Facts us-gaap:Revenues 2024-01-29 to 2025-01-26: 130,497,000,000.00 USD (filed 2026-02-25)
> Code-computed figures that use this fact:
> - revenue_growth_latest_fiscal_year (2026-01-25): value=0.654735
> - reported_revenue_growth_last_year (FY2026 vs FY2025): value=0.654735
> - revenue_growth_two_year_average (FY2025 to FY2027e, per year): value=0.800868
> - points: fiscal_year=2025, revenue=1.30497e+11, growth=1.14203

Source `sec-fact:0001045810:us-gaap:OperatingIncomeLoss:USD:2025-01-27:2026-01-25:0001045810-26-000021`:

> SEC Company Facts us-gaap:OperatingIncomeLoss 2025-01-27 to 2026-01-25: 130,387,000,000.00 USD (filed 2026-02-25)
> Code-computed figures that use this fact:
> - operating_margin_latest_fiscal_year (2026-01-25): value=0.603817
> - net_debt_to_operating_income (2026-10-25): value=0.0251712

Source `sec-fact:0001045810:us-gaap:NetCashProvidedByUsedInOperatingActivities:USD:2025-01-27:2026-01-25:0001045810-26-000021`:

> SEC Company Facts us-gaap:NetCashProvidedByUsedInOperatingActivities 2025-01-27 to 2026-01-25: 102,718,000,000.00 USD (filed 2026-02-25)
> Code-computed figures that use this fact:
> - free_cash_flow_latest_fiscal_year (2026-01-25): value=9.6676e+10
> - free_cash_flow_margin_latest_fiscal_year (2026-01-25): value=0.447703

Source `sec-fact:0001045810:us-gaap:PaymentsToAcquireProductiveAssets:USD:2025-01-27:2026-01-25:0001045810-26-000021`:

> SEC Company Facts us-gaap:PaymentsToAcquireProductiveAssets 2025-01-27 to 2026-01-25: 6,042,000,000.00 USD (filed 2026-02-25)
> Code-computed figures that use this fact:
> - free_cash_flow_latest_fiscal_year (2026-01-25): value=9.6676e+10
> - free_cash_flow_margin_latest_fiscal_year (2026-01-25): value=0.447703

Source `sec-fact:0001045810:us-gaap:LongTermDebt:USD:instant:2026-10-25:0001045810-26-000101`:

> SEC Company Facts us-gaap:LongTermDebt at 2026-10-25: 32,371,000,000.00 USD (filed 2026-12-09)
> Code-computed figures that use this fact:
> - net_debt_latest (2026-10-25): value=3.282e+09
> - net_debt_to_operating_income (2026-10-25): value=0.0251712

Source `sec-fact:0001045810:us-gaap:CashAndCashEquivalentsAtCarryingValue:USD:instant:2026-10-25:0001045810-26-000101`:

> SEC Company Facts us-gaap:CashAndCashEquivalentsAtCarryingValue at 2026-10-25: 29,089,000,000.00 USD (filed 2026-12-09)
> Code-computed figures that use this fact:
> - net_debt_latest (2026-10-25): value=3.282e+09
> - net_debt_to_operating_income (2026-10-25): value=0.0251712

label:
note:

---

## 40. CROX:thesis_risks_and_invalidation.risks[3]

<!-- claim {"claim_id": "CROX:thesis_risks_and_invalidation.risks[3]", "ticker": "CROX", "section": "risks", "text": "Uncertainty in social commerce platforms' policies and algorithms could disrupt HEYDUDE's digital sales growth and customer acquisition strategies.", "evidence_ids": ["sec-chunk:sec-chunk-45348b8e2be3ba60db9b43a7724485e1b8738d017f417ee59fc4c4f403c1d9a1", "sec-chunk:sec-chunk-791e8635a194dc6bbd7fe61c7ada058cd08c034e0783aa9d07de949cf605e415"], "evidence": {"sec-chunk:sec-chunk-45348b8e2be3ba60db9b43a7724485e1b8738d017f417ee59fc4c4f403c1d9a1": "10-K filed 2026-02-12:\nFurthermore, the economics of social commerce remain uncertain. Platforms may, among other things, raise fees, reduce incentives or subsidies, revise revenue‑share arrangements, or introduce paid placement requirements that increase our customer acquisition costs or compress margins. Shifts in platform algorithms and consumer behavior can rapidly change traffic patterns and demand, and our investments in content, creative, and influencer relationships may not yield the anticipated returns. We depend on access to accurate, timely, and sufficiently granular data from these platforms to optimize marketing and inventory and restrictions on data availability, quality, or portability, whether due to platform policy, privacy laws, or technical changes, could also have a negative impact on our ability to measure performance and manage our business.\nAny significant disruption, degradation, or change affecting one or more key social commerce platforms, or our inability to adapt to platform dynamics, could materially and adversely affect our revenue growth, brand perception, customer acquisition\n22\nTable of Contents\nand retention, operating expenses, and overall results of operations. Given the rapid pace of change in this channel and our growing reliance on it, these risks could be exacerbated over time.\nOur financial success depends in part on the strength of our relationships with, and the success of, our wholesale and distributor customers.", "sec-chunk:sec-chunk-791e8635a194dc6bbd7fe61c7ada058cd08c034e0783aa9d07de949cf605e415": "10-K filed 2026-02-12:\nWe are also exposed to evolving legal, regulatory, and geopolitical developments that may materially impact social commerce channels. Governmental actions, investigations, or restrictions targeting specific platforms or their parent companies, including potential bans, limitations on app store availability, forced divestitures, or heightened data‑privacy and content‑moderation requirements, could impair or eliminate our access to certain platforms, reduce user engagement, or necessitate costly changes to our operations and technology. Increased scrutiny of youth marketing, endorsements and influencer advertising, data collection and cross‑border data transfers, and artificial intelligence–driven recommendations may also lead to new compliance obligations, enforcement actions, fines, or litigation, including class actions and claims under consumer protection, privacy, advertising, or intellectual property laws. If we or our influencers, affiliates, or vendors fail to comply with applicable platform terms or legal requirements, we could face account suspensions, content removals, monetization limits, or termination."}} -->

**Claim (risks):** Uncertainty in social commerce platforms' policies and algorithms could disrupt HEYDUDE's digital sales growth and customer acquisition strategies.

Source `sec-chunk:sec-chunk-45348b8e2be3ba60db9b43a7724485e1b8738d017f417ee59fc4c4f403c1d9a1`:

> 10-K filed 2026-02-12:
> Furthermore, the economics of social commerce remain uncertain. Platforms may, among other things, raise fees, reduce incentives or subsidies, revise revenue‑share arrangements, or introduce paid placement requirements that increase our customer acquisition costs or compress margins. Shifts in platform algorithms and consumer behavior can rapidly change traffic patterns and demand, and our investments in content, creative, and influencer relationships may not yield the anticipated returns. We depend on access to accurate, timely, and sufficiently granular data from these platforms to optimize marketing and inventory and restrictions on data availability, quality, or portability, whether due to platform policy, privacy laws, or technical changes, could also have a negative impact on our ability to measure performance and manage our business.
> Any significant disruption, degradation, or change affecting one or more key social commerce platforms, or our inability to adapt to platform dynamics, could materially and adversely affect our revenue growth, brand perception, customer acquisition
> 22
> Table of Contents
> and retention, operating expenses, and overall results of operations. Given the rapid pace of change in this channel and our growing reliance on it, these risks could be exacerbated over time.
> Our financial success depends in part on the strength of our relationships with, and the success of, our wholesale and distributor customers.

Source `sec-chunk:sec-chunk-791e8635a194dc6bbd7fe61c7ada058cd08c034e0783aa9d07de949cf605e415`:

> 10-K filed 2026-02-12:
> We are also exposed to evolving legal, regulatory, and geopolitical developments that may materially impact social commerce channels. Governmental actions, investigations, or restrictions targeting specific platforms or their parent companies, including potential bans, limitations on app store availability, forced divestitures, or heightened data‑privacy and content‑moderation requirements, could impair or eliminate our access to certain platforms, reduce user engagement, or necessitate costly changes to our operations and technology. Increased scrutiny of youth marketing, endorsements and influencer advertising, data collection and cross‑border data transfers, and artificial intelligence–driven recommendations may also lead to new compliance obligations, enforcement actions, fines, or litigation, including class actions and claims under consumer protection, privacy, advertising, or intellectual property laws. If we or our influencers, affiliates, or vendors fail to comply with applicable platform terms or legal requirements, we could face account suspensions, content removals, monetization limits, or termination.

label:
note:

---

## 41. ETSY:short_thesis_overview.stances[0].reasoning

<!-- claim {"claim_id": "ETSY:short_thesis_overview.stances[0].reasoning", "ticker": "ETSY", "section": "stances", "text": "Reported revenue growth last year was 2.7%, and the consensus expects 0.4% growth for FY2026. The acceleration in revenue growth is -2.3 percentage points, indicating slower growth than analysts anticipate.", "evidence_ids": ["sec-fact:0001370637:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-01-01:2025-12-31:0001370637-26-000019", "sec-fact:0001370637:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2024-01-01:2024-12-31:0001370637-26-000019"], "evidence": {"sec-fact:0001370637:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-01-01:2025-12-31:0001370637-26-000019": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2025-01-01 to 2025-12-31: 2,883,501,000.00 USD (filed 2026-02-19)\nCode-computed figures that use this fact:\n- revenue_growth_latest_fiscal_year (2025-12-31): value=0.0267664\n- operating_margin_latest_fiscal_year (2025-12-31): value=0.0923218\n- free_cash_flow_margin_latest_fiscal_year (2025-12-31): value=0.235141\n- consensus_revenue_growth_current_year (FY2026e vs FY2025): value=0.00405399\n- reported_revenue_growth_last_year (FY2025 vs FY2024): value=0.0267664\n- revenue_growth_acceleration (FY2026e growth minus FY2025 growth): value=-0.0227124\n- points: fiscal_year=2025, revenue=2.8835e+09, growth=0.0267664", "sec-fact:0001370637:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2024-01-01:2024-12-31:0001370637-26-000019": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2024-01-01 to 2024-12-31: 2,808,332,000.00 USD (filed 2026-02-19)\nCode-computed figures that use this fact:\n- revenue_growth_latest_fiscal_year (2025-12-31): value=0.0267664\n- reported_revenue_growth_last_year (FY2025 vs FY2024): value=0.0267664\n- revenue_growth_two_year_average (FY2024 to FY2026e, per year): value=0.0153467\n- points: fiscal_year=2024, revenue=2.80833e+09, growth=0.0218147", "consensus:revenue_current_year": "Analyst consensus (code-placed) for revenue_current_year, fiscal year 2026, USD: average=2.89519e+09, low=2.8842e+09, high=3.028e+09, analysts=28, growth=0.00405399"}} -->

**Claim (stances):** Reported revenue growth last year was 2.7%, and the consensus expects 0.4% growth for FY2026. The acceleration in revenue growth is -2.3 percentage points, indicating slower growth than analysts anticipate.

Source `sec-fact:0001370637:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-01-01:2025-12-31:0001370637-26-000019`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2025-01-01 to 2025-12-31: 2,883,501,000.00 USD (filed 2026-02-19)
> Code-computed figures that use this fact:
> - revenue_growth_latest_fiscal_year (2025-12-31): value=0.0267664
> - operating_margin_latest_fiscal_year (2025-12-31): value=0.0923218
> - free_cash_flow_margin_latest_fiscal_year (2025-12-31): value=0.235141
> - consensus_revenue_growth_current_year (FY2026e vs FY2025): value=0.00405399
> - reported_revenue_growth_last_year (FY2025 vs FY2024): value=0.0267664
> - revenue_growth_acceleration (FY2026e growth minus FY2025 growth): value=-0.0227124
> - points: fiscal_year=2025, revenue=2.8835e+09, growth=0.0267664

Source `sec-fact:0001370637:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2024-01-01:2024-12-31:0001370637-26-000019`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2024-01-01 to 2024-12-31: 2,808,332,000.00 USD (filed 2026-02-19)
> Code-computed figures that use this fact:
> - revenue_growth_latest_fiscal_year (2025-12-31): value=0.0267664
> - reported_revenue_growth_last_year (FY2025 vs FY2024): value=0.0267664
> - revenue_growth_two_year_average (FY2024 to FY2026e, per year): value=0.0153467
> - points: fiscal_year=2024, revenue=2.80833e+09, growth=0.0218147

Source `consensus:revenue_current_year`:

> Analyst consensus (code-placed) for revenue_current_year, fiscal year 2026, USD: average=2.89519e+09, low=2.8842e+09, high=3.028e+09, analysts=28, growth=0.00405399

label:
note:

---

## 42. KOSS:short_thesis_overview.investment_thesis

<!-- claim {"claim_id": "KOSS:short_thesis_overview.investment_thesis", "ticker": "KOSS", "section": "synthesis", "text": "KOSS CORP designs and sells high-fidelity headphones and related accessories. The stock price reflects what analysts expect, though no analyst price targets are available. Evidence suggests revenue growth may be below expectations due to the absence of a large Education segment order, while risks like reliance on Chinese manufacturing and potential legal issues could impact results. A key catalyst to watch is the Education segment recovering sales to prior-year levels (10-K).", "evidence_ids": ["sec-chunk:sec-chunk-5fa261ab83666331bf21f2c902a2c559a8a66f8e299e8fdc01c4524df6967f75", "sec-chunk:sec-chunk-82bb7ddcd023dc1f361ceef95c1129b3f9a69d364481b1cc6b8a2b0e19fb3cae", "sec-chunk:sec-chunk-0a8543b28776272227edb48c051f08efb5b4945fa8f840629e65ea31427d58c4", "sec-chunk:sec-chunk-29a698d6b6078718b40fcc80a8cd8ac8f3c102f4330150d97c692c34ca398652", "sec-chunk:sec-chunk-218498eea1bb485f929936bd800b96e87ced6b9d92d127185695d258c73239b3", "sec-chunk:sec-chunk-be36a0ff74edbb8651575c927f75b52826b0b91e02aa20d1a18cb15f8e823efe", "sec-chunk:sec-chunk-520091bac6b0d82ca960ebba3130cea4132f550d50cbe2c28f090ddb265e0023"], "evidence": {"sec-chunk:sec-chunk-5fa261ab83666331bf21f2c902a2c559a8a66f8e299e8fdc01c4524df6967f75": "10-Q filed 2026-10-29:\n10. SEGMENT INFORMATION\nThe Company has a single reportable segment, the design, manufacture and sale of headphones and related accessories, which reflects the manner in which the Company’s Chief Executive Officer, who is the Company’s chief operating decision maker (“CODM”), regularly reviews financial information to manage the business, allocate resources and assess performance. The headphones are sold through retailers and distributors both domestically and internationally, as well as direct-to-consumer. ‎\n13\nTable of Contents\nThe CODM regularly reviews revenue, certain significant expense categories, net (loss) income and select balance sheet items in evaluating segment performance. The significant segment expense categories and other segment items provided to the CODM and included in the measure of segment profit or loss are presented below.", "sec-chunk:sec-chunk-82bb7ddcd023dc1f361ceef95c1129b3f9a69d364481b1cc6b8a2b0e19fb3cae": "10-K filed 2026-08-27:\nThe Company uses contract manufacturing facilities in the People’s Republic of China and Taiwan. The majority of the contract manufacturing was done by two vendors with one vendor representing approximately 71% and 68% of the manufacturing costs in fiscal years 2026 and 2025, respectively. The Company has a long-term relationship with this vendor. However, increased costs from the vendor or an interruption of supply from this vendor could have a material adverse effect on the Company's profit margins and profitability.\n19. SEGMENT INFORMATION\nThe Company has a single reportable segment, the design, manufacture and sale of headphones and related accessories, which reflects the manner in which the Company’s Chief Executive Officer, who is the Company’s CODM, regularly reviews financial information to manage the business, allocate resources and assess performance. The headphones are sold through retailers and distributors both domestically and internationally, as well as direct-to-consumer.\n‎\n53\nTable of Contents\nThe CODM regularly reviews revenue, certain significant expense categories, net income and select balance sheet items in evaluating segment performance. The significant segment expense categories and other segment items provided to the CODM and included in the measure of segment profit or loss are presented below.", "sec-chunk:sec-chunk-0a8543b28776272227edb48c051f08efb5b4945fa8f840629e65ea31427d58c4": "8-K filed 2026-10-29:\n﻿\nKoss Corporation Reports First Quarter Results\nMilwaukee, Wisconsin: Koss Corporation (NASDAQ: KOSS) (the “Company”), the U.S. based high-fidelity headphone company, has reported its results for the first quarter ended September 30, 2026.\nNet sales for the first quarter ended September 30, 2026 were $3,094,078, a decline of $976,700, or 24.0%, compared to net sales of $4,070,778 for the three months ended September 30, 2025. A net loss of $234,168 was generated for the three months ended September 30, 2026 compared to net income of $243,729 for the same period in the prior year. Basic and diluted net loss per common share for the first quarter of fiscal year 2027 was $0.02 compared to basic and diluted net income per common share of $0.03 for the same three-month period one year ago.\n﻿\n“Sales to certain domestic distributors were strong in the first quarter of fiscal year 2027 compared with the prior-year period. However, the significant custom order that shipped in the first quarter of last year for an Education customer’s new product launch did not recur this year. European distributor sales for the three months ended September 30, 2026 were on par to those for the same period in the prior year, supported by necessary inventory replenishment orders,” Michael J. Koss, Chairman and CEO, said today. “Direct-to-consumer (DTC) sales continue to positively impact sales growth and now represent approximately 37% of the Company’s total turnover.”\n﻿", "sec-chunk:sec-chunk-29a698d6b6078718b40fcc80a8cd8ac8f3c102f4330150d97c692c34ca398652": "10-Q filed 2026-10-29:\n‎\n16\nTable of Contents\nFiscal 2027 Period Results Compared with Fiscal 2026 Period\n(comments refer to the three- month periods ended September 30, 2026 and 2025 unless otherwise noted)\nNet sales for the three months ended September 30, 2026 were $3,094,000 compared to $4,071,000 for the three months ended September 30, 2025, a decrease of $977,000, or 24.0%. The prior year’s first quarter included a considerable sale involving a new product introduction and rollout in the Education segment that did not require a repeat in the first quarter of fiscal 2027. Increased sales to certain domestic distributors during the first quarter of fiscal 2027 helped to offset some of that decline.\nExport sales for the current quarter were relatively consistent with those for the same period in the prior year, with sales of $727,000 for the three months ended September 30, 2026 compared to the prior year’s first quarter sales of $749,000, a slight decrease of $22,000, or 2.9%. An approximately 17% increase in sales to European distributors over the prior year was more than offset by a decline in sales to Asia as a result of a smaller reorder in the early part of the year compared to the same period in the prior year.", "sec-chunk:sec-chunk-218498eea1bb485f929936bd800b96e87ced6b9d92d127185695d258c73239b3": "10-Q filed 2026-10-29:\nFor the three months ended September 30, 2026, sales to the domestic markets totaled $2,367,000, a decline of $955,000, or 28.7%, compared to sales of $3,322,000 for the same period in the prior year. The significant sale to a particular Education customer during the first three months of the prior year did not recur in the same period in the current year. However, increased sales to other customers in the Education segment helped to slightly offset that decline, along with higher sales to certain of the Company’s domestic distributors, representing a continued demand for specialty headphones.\nGross profit as a percentage of net sales for the three months ended September 30, 2026 was 39.5% against a gross profit percentage of 40.0% for the comparable period in the prior year, a decrease of 50 basis points. The impact of fixed overhead manufacturing costs for a lower sales base, coupled with increased freight rates due to general rate increases and peak season surcharges, was mostly offset by the recognition of approximately $76,000 of the final tranche of refunds of the International Emergency Economic Powers Act (IEEPA) and reciprocal tariffs on product sourced from China. These tariffs were received in the fourth quarter of the prior year but were not recognized in the condensed consolidated financial statements until they could be clearly matched to specific duties paid after further research by the U.S. Customs and Border Protection (CBP) and company personnel. No other refunds for IEEPA tariffs are expected.", "sec-chunk:sec-chunk-be36a0ff74edbb8651575c927f75b52826b0b91e02aa20d1a18cb15f8e823efe": "10-K filed 2026-08-27:\n2026 Results of Operations Compared with 2025\nNet sales for the year ended June 30, 2026 were up $396,603, or 3.1%, from $12,624,170 in the prior fiscal year to $13,020,733. A 200% increase in sales to the Education market due to a significant custom order, combined with a 36.4% increase in sales to certain domestic distributors and a 21% increase in DTC sales, were partially offset by lagging Europe sales which were down nearly 60%.\nGrowth in domestic sales for the fiscal year 2026 of $1,901,027, or 21.2% from $8,968,799 to $10,869,826, were predominately a result of the custom sale to the Education customer, along with a 20.6% increase in DTC sales and a 36.4% increase in sales to certain of the domestic distributors. Online marketing campaigns and social media initiatives continue to boost DTC sales and the distributors stepped up orders after a lag in stocking inventory in the prior fiscal year. Domestic distributor and DTC sales represent approximately 37% and 30%, respectively, of the Company’s total sales in fiscal year 2026.\nFor the year ended June 30, 2026, export sales declined $1,504,424, or 41.2%, from prior year export sales of $3,655,371. European distributors are the drivers of this significant decline as they have been reluctant to carry more than the bare minimum inventory levels, which is driving down order volumes. New or larger orders from some of the distributors in Asia helped slightly counteract some of the decrease in order volume.", "sec-chunk:sec-chunk-520091bac6b0d82ca960ebba3130cea4132f550d50cbe2c28f090ddb265e0023": "10-K filed 2026-08-27:\nUncertainty associated with the current U.S. presidential administration and changes in government policies that have occurred and will continue to occur may affect operations, cost structure, and competitive environment. For example, the recent changes to corporate tax laws and rates, environmental regulations, international trade agreements and tariffs could increase operating costs or reduce access to key markets. Furthermore, political polarization within the United States and the possibility of policy reversals or delayed legislative action may contribute to economic volatility and reduce business and consumer confidence.\nPrimarily all of the Company’s contract manufacturing facilities are located in China and we do not currently have arrangements with contract manufacturers in other countries that may be acceptable substitutes.\nSignificant increases in wages or wage taxes paid by contract manufacturing facilities may increase the cost of goods manufactured in China which could have a material adverse effect on the Company’s profit margins and profitability.\nAdditionally, restrictions on international trade, the imposition of further tariffs, sanctions and other controls on imports or exports of goods, technology or data, can materially adversely impact the Company’s business and supply chain."}} -->

**Claim (synthesis):** KOSS CORP designs and sells high-fidelity headphones and related accessories. The stock price reflects what analysts expect, though no analyst price targets are available. Evidence suggests revenue growth may be below expectations due to the absence of a large Education segment order, while risks like reliance on Chinese manufacturing and potential legal issues could impact results. A key catalyst to watch is the Education segment recovering sales to prior-year levels (10-K).

Source `sec-chunk:sec-chunk-5fa261ab83666331bf21f2c902a2c559a8a66f8e299e8fdc01c4524df6967f75`:

> 10-Q filed 2026-10-29:
> 10. SEGMENT INFORMATION
> The Company has a single reportable segment, the design, manufacture and sale of headphones and related accessories, which reflects the manner in which the Company’s Chief Executive Officer, who is the Company’s chief operating decision maker (“CODM”), regularly reviews financial information to manage the business, allocate resources and assess performance. The headphones are sold through retailers and distributors both domestically and internationally, as well as direct-to-consumer. ‎
> 13
> Table of Contents
> The CODM regularly reviews revenue, certain significant expense categories, net (loss) income and select balance sheet items in evaluating segment performance. The significant segment expense categories and other segment items provided to the CODM and included in the measure of segment profit or loss are presented below.

Source `sec-chunk:sec-chunk-82bb7ddcd023dc1f361ceef95c1129b3f9a69d364481b1cc6b8a2b0e19fb3cae`:

> 10-K filed 2026-08-27:
> The Company uses contract manufacturing facilities in the People’s Republic of China and Taiwan. The majority of the contract manufacturing was done by two vendors with one vendor representing approximately 71% and 68% of the manufacturing costs in fiscal years 2026 and 2025, respectively. The Company has a long-term relationship with this vendor. However, increased costs from the vendor or an interruption of supply from this vendor could have a material adverse effect on the Company's profit margins and profitability.
> 19. SEGMENT INFORMATION
> The Company has a single reportable segment, the design, manufacture and sale of headphones and related accessories, which reflects the manner in which the Company’s Chief Executive Officer, who is the Company’s CODM, regularly reviews financial information to manage the business, allocate resources and assess performance. The headphones are sold through retailers and distributors both domestically and internationally, as well as direct-to-consumer.
> ‎
> 53
> Table of Contents
> The CODM regularly reviews revenue, certain significant expense categories, net income and select balance sheet items in evaluating segment performance. The significant segment expense categories and other segment items provided to the CODM and included in the measure of segment profit or loss are presented below.

Source `sec-chunk:sec-chunk-0a8543b28776272227edb48c051f08efb5b4945fa8f840629e65ea31427d58c4`:

> 8-K filed 2026-10-29:
> ﻿
> Koss Corporation Reports First Quarter Results
> Milwaukee, Wisconsin: Koss Corporation (NASDAQ: KOSS) (the “Company”), the U.S. based high-fidelity headphone company, has reported its results for the first quarter ended September 30, 2026.
> Net sales for the first quarter ended September 30, 2026 were $3,094,078, a decline of $976,700, or 24.0%, compared to net sales of $4,070,778 for the three months ended September 30, 2025. A net loss of $234,168 was generated for the three months ended September 30, 2026 compared to net income of $243,729 for the same period in the prior year. Basic and diluted net loss per common share for the first quarter of fiscal year 2027 was $0.02 compared to basic and diluted net income per common share of $0.03 for the same three-month period one year ago.
> ﻿
> “Sales to certain domestic distributors were strong in the first quarter of fiscal year 2027 compared with the prior-year period. However, the significant custom order that shipped in the first quarter of last year for an Education customer’s new product launch did not recur this year. European distributor sales for the three months ended September 30, 2026 were on par to those for the same period in the prior year, supported by necessary inventory replenishment orders,” Michael J. Koss, Chairman and CEO, said today. “Direct-to-consumer (DTC) sales continue to positively impact sales growth and now represent approximately 37% of the Company’s total turnover.”
> ﻿

Source `sec-chunk:sec-chunk-29a698d6b6078718b40fcc80a8cd8ac8f3c102f4330150d97c692c34ca398652`:

> 10-Q filed 2026-10-29:
> ‎
> 16
> Table of Contents
> Fiscal 2027 Period Results Compared with Fiscal 2026 Period
> (comments refer to the three- month periods ended September 30, 2026 and 2025 unless otherwise noted)
> Net sales for the three months ended September 30, 2026 were $3,094,000 compared to $4,071,000 for the three months ended September 30, 2025, a decrease of $977,000, or 24.0%. The prior year’s first quarter included a considerable sale involving a new product introduction and rollout in the Education segment that did not require a repeat in the first quarter of fiscal 2027. Increased sales to certain domestic distributors during the first quarter of fiscal 2027 helped to offset some of that decline.
> Export sales for the current quarter were relatively consistent with those for the same period in the prior year, with sales of $727,000 for the three months ended September 30, 2026 compared to the prior year’s first quarter sales of $749,000, a slight decrease of $22,000, or 2.9%. An approximately 17% increase in sales to European distributors over the prior year was more than offset by a decline in sales to Asia as a result of a smaller reorder in the early part of the year compared to the same period in the prior year.

Source `sec-chunk:sec-chunk-218498eea1bb485f929936bd800b96e87ced6b9d92d127185695d258c73239b3`:

> 10-Q filed 2026-10-29:
> For the three months ended September 30, 2026, sales to the domestic markets totaled $2,367,000, a decline of $955,000, or 28.7%, compared to sales of $3,322,000 for the same period in the prior year. The significant sale to a particular Education customer during the first three months of the prior year did not recur in the same period in the current year. However, increased sales to other customers in the Education segment helped to slightly offset that decline, along with higher sales to certain of the Company’s domestic distributors, representing a continued demand for specialty headphones.
> Gross profit as a percentage of net sales for the three months ended September 30, 2026 was 39.5% against a gross profit percentage of 40.0% for the comparable period in the prior year, a decrease of 50 basis points. The impact of fixed overhead manufacturing costs for a lower sales base, coupled with increased freight rates due to general rate increases and peak season surcharges, was mostly offset by the recognition of approximately $76,000 of the final tranche of refunds of the International Emergency Economic Powers Act (IEEPA) and reciprocal tariffs on product sourced from China. These tariffs were received in the fourth quarter of the prior year but were not recognized in the condensed consolidated financial statements until they could be clearly matched to specific duties paid after further research by the U.S. Customs and Border Protection (CBP) and company personnel. No other refunds for IEEPA tariffs are expected.

Source `sec-chunk:sec-chunk-be36a0ff74edbb8651575c927f75b52826b0b91e02aa20d1a18cb15f8e823efe`:

> 10-K filed 2026-08-27:
> 2026 Results of Operations Compared with 2025
> Net sales for the year ended June 30, 2026 were up $396,603, or 3.1%, from $12,624,170 in the prior fiscal year to $13,020,733. A 200% increase in sales to the Education market due to a significant custom order, combined with a 36.4% increase in sales to certain domestic distributors and a 21% increase in DTC sales, were partially offset by lagging Europe sales which were down nearly 60%.
> Growth in domestic sales for the fiscal year 2026 of $1,901,027, or 21.2% from $8,968,799 to $10,869,826, were predominately a result of the custom sale to the Education customer, along with a 20.6% increase in DTC sales and a 36.4% increase in sales to certain of the domestic distributors. Online marketing campaigns and social media initiatives continue to boost DTC sales and the distributors stepped up orders after a lag in stocking inventory in the prior fiscal year. Domestic distributor and DTC sales represent approximately 37% and 30%, respectively, of the Company’s total sales in fiscal year 2026.
> For the year ended June 30, 2026, export sales declined $1,504,424, or 41.2%, from prior year export sales of $3,655,371. European distributors are the drivers of this significant decline as they have been reluctant to carry more than the bare minimum inventory levels, which is driving down order volumes. New or larger orders from some of the distributors in Asia helped slightly counteract some of the decrease in order volume.

Source `sec-chunk:sec-chunk-520091bac6b0d82ca960ebba3130cea4132f550d50cbe2c28f090ddb265e0023`:

> 10-K filed 2026-08-27:
> Uncertainty associated with the current U.S. presidential administration and changes in government policies that have occurred and will continue to occur may affect operations, cost structure, and competitive environment. For example, the recent changes to corporate tax laws and rates, environmental regulations, international trade agreements and tariffs could increase operating costs or reduce access to key markets. Furthermore, political polarization within the United States and the possibility of policy reversals or delayed legislative action may contribute to economic volatility and reduce business and consumer confidence.
> Primarily all of the Company’s contract manufacturing facilities are located in China and we do not currently have arrangements with contract manufacturers in other countries that may be acceptable substitutes.
> Significant increases in wages or wage taxes paid by contract manufacturing facilities may increase the cost of goods manufactured in China which could have a material adverse effect on the Company’s profit margins and profitability.
> Additionally, restrictions on international trade, the imposition of further tariffs, sanctions and other controls on imports or exports of goods, technology or data, can materially adversely impact the Company’s business and supply chain.

label:
note:

---

## 43. INTC:current_catalysts[1]

<!-- claim {"claim_id": "INTC:current_catalysts[1]", "ticker": "INTC", "section": "catalysts", "text": "European Commission Competition Matter: Pending legal proceedings with the European Commission could result in injunctions or fines affecting product sales and business practices. May lead to material adverse impacts on revenue, operations, and financial position.", "evidence_ids": ["sec-chunk:sec-chunk-83ad3abf53ab070598631a340adda1843a30508baee1911f5e70e32510e6ebc3"], "evidence": {"sec-chunk:sec-chunk-83ad3abf53ab070598631a340adda1843a30508baee1911f5e70e32510e6ebc3": "10-Q filed 2026-10-29:\nCertain of these outstanding matters include speculative, substantial, or indeterminate monetary awards.\nIn addition, in matters for which injunctive relief or other conduct remedies are sought, unfavorable resolutions could include an injunction or other order prohibiting us from selling one or more products at all or in particular ways, precluding particular business practices, or requiring other remedies.\nAn unfavorable outcome may result in a material adverse impact on our business, results of operations, financial position, and overall trends.\nWe might also conclude that settling one or more such matters is in the best interests of our stockholders, employees, and customers, and any such settlement could include substantial payments.\nUnless specifically described below, we have not concluded that settlement of any of the legal proceedings noted in this section is appropriate at this time.\nEuropean Commission Competition Matter"}} -->

**Claim (catalysts):** European Commission Competition Matter: Pending legal proceedings with the European Commission could result in injunctions or fines affecting product sales and business practices. May lead to material adverse impacts on revenue, operations, and financial position.

Source `sec-chunk:sec-chunk-83ad3abf53ab070598631a340adda1843a30508baee1911f5e70e32510e6ebc3`:

> 10-Q filed 2026-10-29:
> Certain of these outstanding matters include speculative, substantial, or indeterminate monetary awards.
> In addition, in matters for which injunctive relief or other conduct remedies are sought, unfavorable resolutions could include an injunction or other order prohibiting us from selling one or more products at all or in particular ways, precluding particular business practices, or requiring other remedies.
> An unfavorable outcome may result in a material adverse impact on our business, results of operations, financial position, and overall trends.
> We might also conclude that settling one or more such matters is in the best interests of our stockholders, employees, and customers, and any such settlement could include substantial payments.
> Unless specifically described below, we have not concluded that settlement of any of the legal proceedings noted in this section is appropriate at this time.
> European Commission Competition Matter

label:
note:

---

## 44. HLIT:market_expectations.guidance[0]

<!-- claim {"claim_id": "HLIT:market_expectations.guidance[0]", "ticker": "HLIT", "section": "guidance", "text": "full-year 2026, revenue: Company raises full-year 2026 revenue outlook to $545 million - $555 million", "evidence_ids": ["sec-chunk:sec-chunk-dd226030f1dbb2bff351b9c9a2c7f11acd38bbb49620474485cfcfd92b4bc40c"], "evidence": {"sec-chunk:sec-chunk-dd226030f1dbb2bff351b9c9a2c7f11acd38bbb49620474485cfcfd92b4bc40c": "8-K filed 2026-11-02:\nExhibit 99.1\nFOR IMMEDIATE RELEASE\nHarmonic Announces Third Quarter 2026 Results\nRevenue increased 64% year over year to $148.8 million, well above the high end of guidance\nRest-of-Market revenue more than doubled year over year to a record 46% of total revenue\nCompany raises full-year 2026 revenue outlook to $545 million - $555 million\nSAN JOSE, California, November 2, 2026 - Harmonic Inc. (Nasdaq: HLIT) today announced its unaudited results for the third quarter ended October 2, 2026.\n“Our accelerating momentum led to a breakout third quarter with revenue growing 64% year over year, driven mainly by Rest-of-Market growth which more than doubled year over year,” said Nimrod Ben-Natan, president and chief executive officer of Harmonic. “Additionally, we continued executing on our strategy by introducing new fiber and intelligence products including our Recon platform, Oyster+, cOS LoopTM and cOS SensAITM. We remain confident in our ability to deliver sustainable, profitable growth while simultaneously investing to significantly increase our addressable markets as outlined in our recent Investor Day.”\nFinancial and Business Highlights for Continuing Operations1"}} -->

**Claim (guidance):** full-year 2026, revenue: Company raises full-year 2026 revenue outlook to $545 million - $555 million

Source `sec-chunk:sec-chunk-dd226030f1dbb2bff351b9c9a2c7f11acd38bbb49620474485cfcfd92b4bc40c`:

> 8-K filed 2026-11-02:
> Exhibit 99.1
> FOR IMMEDIATE RELEASE
> Harmonic Announces Third Quarter 2026 Results
> Revenue increased 64% year over year to $148.8 million, well above the high end of guidance
> Rest-of-Market revenue more than doubled year over year to a record 46% of total revenue
> Company raises full-year 2026 revenue outlook to $545 million - $555 million
> SAN JOSE, California, November 2, 2026 - Harmonic Inc. (Nasdaq: HLIT) today announced its unaudited results for the third quarter ended October 2, 2026.
> “Our accelerating momentum led to a breakout third quarter with revenue growing 64% year over year, driven mainly by Rest-of-Market growth which more than doubled year over year,” said Nimrod Ben-Natan, president and chief executive officer of Harmonic. “Additionally, we continued executing on our strategy by introducing new fiber and intelligence products including our Recon platform, Oyster+, cOS LoopTM and cOS SensAITM. We remain confident in our ability to deliver sustainable, profitable growth while simultaneously investing to significantly increase our addressable markets as outlined in our recent Investor Day.”
> Financial and Business Highlights for Continuing Operations1

label:
note:

---

## 45. CVX:asset_overview.main_economic_drivers[2]

<!-- claim {"claim_id": "CVX:asset_overview.main_economic_drivers[2]", "ticker": "CVX", "section": "overview", "text": "Production volumes, which affect upstream earnings (E5).", "evidence_ids": ["sec-chunk:sec-chunk-63432fcac337d8a277f5acc2d4be40a89c6aa56eaed11438631031d9491ee55b"], "evidence": {"sec-chunk:sec-chunk-63432fcac337d8a277f5acc2d4be40a89c6aa56eaed11438631031d9491ee55b": "8-K filed 2026-10-30:\nFinancial Highlights\n• Reported earnings increased compared to third quarter 2025 primarily due to reliable operations with higher margins on refined product sales and higher crude oil realizations, partially offset by unfavorable timing effects resulting from the rising price environment.\n• Production in the third quarter of 2026 was lower than a year ago primarily due to lower entitlements from higher prices and impacts from the Middle East conflict, partly offset by record production at operated assets in Australia, higher production in the Gulf of America and the inclusion of one month of Venezuela production following a change to equity accounting in the quarter.\n• U.S. refinery crude unit throughput set a new record of 1.09 million barrels per day, reflecting reliable crude unit capacity utilization of nearly 98 percent.\n• Cash flow from operations in the third quarter of 2026 was higher than a year ago, driven by higher earnings and increased cash distributions from Tengizchevroil LLP (TCO). Adjusted free cash flow benefited from a $1 billion loan repayment from TCO and proceeds from asset sales.\n• Capex in the third quarter of 2026 was lower than last year largely due to lower spend in the Permian Basin.\n• Total debt was reduced by an additional $3.5 billion and net debt was down $7.8 billion in the quarter, further strengthening Chevron’s balance sheet."}} -->

**Claim (overview):** Production volumes, which affect upstream earnings (E5).

Source `sec-chunk:sec-chunk-63432fcac337d8a277f5acc2d4be40a89c6aa56eaed11438631031d9491ee55b`:

> 8-K filed 2026-10-30:
> Financial Highlights
> • Reported earnings increased compared to third quarter 2025 primarily due to reliable operations with higher margins on refined product sales and higher crude oil realizations, partially offset by unfavorable timing effects resulting from the rising price environment.
> • Production in the third quarter of 2026 was lower than a year ago primarily due to lower entitlements from higher prices and impacts from the Middle East conflict, partly offset by record production at operated assets in Australia, higher production in the Gulf of America and the inclusion of one month of Venezuela production following a change to equity accounting in the quarter.
> • U.S. refinery crude unit throughput set a new record of 1.09 million barrels per day, reflecting reliable crude unit capacity utilization of nearly 98 percent.
> • Cash flow from operations in the third quarter of 2026 was higher than a year ago, driven by higher earnings and increased cash distributions from Tengizchevroil LLP (TCO). Adjusted free cash flow benefited from a $1 billion loan repayment from TCO and proceeds from asset sales.
> • Capex in the third quarter of 2026 was lower than last year largely due to lower spend in the Permian Basin.
> • Total debt was reduced by an additional $3.5 billion and net debt was down $7.8 billion in the quarter, further strengthening Chevron’s balance sheet.

label:
note:

---

## 46. TSM:current_position.business_health.summary

<!-- claim {"claim_id": "TSM:current_position.business_health.summary", "ticker": "TSM", "section": "position", "text": "All financial health metrics (revenue growth, operating margin, free cash flow, etc.) are unavailable due to missing SEC Company Facts data.", "evidence_ids": [], "evidence": {}} -->

**Claim (position):** All financial health metrics (revenue growth, operating margin, free cash flow, etc.) are unavailable due to missing SEC Company Facts data.

Source `-`:

> (no source cited)

label:
note:

---

## 47. CAT:thesis_risks_and_invalidation.risks[2]

<!-- claim {"claim_id": "CAT:thesis_risks_and_invalidation.risks[2]", "ticker": "CAT", "section": "risks", "text": "Catastrophic events, including pandemics or natural disasters, could disrupt operations, supply chains, or demand for products and services.", "evidence_ids": ["sec-chunk:sec-chunk-44e052ee7957c466dd430fc798d50d0c288d706a36ae0b51b9738de6e900a3d0"], "evidence": {"sec-chunk:sec-chunk-44e052ee7957c466dd430fc798d50d0c288d706a36ae0b51b9738de6e900a3d0": "10-K filed 2026-02-13:\nCatastrophic events could materially adversely affect our business, results of operations and/or financial condition.\nThe occurrence of a major earthquake, fire, flood, tsunami or other weather event, power loss, telecommunications failure, software or hardware malfunctions, pandemics, cyber-attack, war, terrorist attack or other catastrophic event that our disaster recovery plans do not adequately address, could adversely affect our employees, our systems, our ability to produce and distribute our products, and our reputation. Pandemics can have a significant impact around the world, prompting governments and businesses to take unprecedented measures in response. Such measures could include travel bans and restrictions, quarantines, shelter in place orders and shutdowns. Those measures could impact all or portions of our workforce and operations and the operations of our customers, dealers and suppliers. Material and component shortages, logistics constraints and labor inefficiencies could limit our ability to meet customer demand, which could have a material adverse effect on our business, results of operations and/or financial condition."}} -->

**Claim (risks):** Catastrophic events, including pandemics or natural disasters, could disrupt operations, supply chains, or demand for products and services.

Source `sec-chunk:sec-chunk-44e052ee7957c466dd430fc798d50d0c288d706a36ae0b51b9738de6e900a3d0`:

> 10-K filed 2026-02-13:
> Catastrophic events could materially adversely affect our business, results of operations and/or financial condition.
> The occurrence of a major earthquake, fire, flood, tsunami or other weather event, power loss, telecommunications failure, software or hardware malfunctions, pandemics, cyber-attack, war, terrorist attack or other catastrophic event that our disaster recovery plans do not adequately address, could adversely affect our employees, our systems, our ability to produce and distribute our products, and our reputation. Pandemics can have a significant impact around the world, prompting governments and businesses to take unprecedented measures in response. Such measures could include travel bans and restrictions, quarantines, shelter in place orders and shutdowns. Those measures could impact all or portions of our workforce and operations and the operations of our customers, dealers and suppliers. Material and component shortages, logistics constraints and labor inefficiencies could limit our ability to meet customer demand, which could have a material adverse effect on our business, results of operations and/or financial condition.

label:
note:

---

## 48. CROX:short_thesis_overview.stances[1].reasoning

<!-- claim {"claim_id": "CROX:short_thesis_overview.stances[1].reasoning", "ticker": "CROX", "section": "stances", "text": "No specific evidence is provided for FY2027 revenue growth, and the consensus range is not directly supported or contradicted by available data.", "evidence_ids": [], "evidence": {"consensus:revenue_next_year": "Analyst consensus (code-placed) for revenue_next_year, fiscal year 2027, USD: average=4.33864e+09, low=4.28213e+09, high=4.3695e+09, analysts=13, growth=0.0381227"}} -->

**Claim (stances):** No specific evidence is provided for FY2027 revenue growth, and the consensus range is not directly supported or contradicted by available data.

Source `consensus:revenue_next_year`:

> Analyst consensus (code-placed) for revenue_next_year, fiscal year 2027, USD: average=4.33864e+09, low=4.28213e+09, high=4.3695e+09, analysts=13, growth=0.0381227

label:
note:

---

## 49. NKE:short_thesis_overview.investment_thesis

<!-- claim {"claim_id": "NKE:short_thesis_overview.investment_thesis", "ticker": "NKE", "section": "synthesis", "text": "Nike designs and sells athletic footwear and apparel globally. The stock price reflects analyst expectations for revenue and EPS declines in fiscal 2027, with management guidance aligning with consensus for revenue and EPS. The main catalyst is the Pace program's potential to improve efficiency, while risks include delays, legal charges, and regional performance issues.", "evidence_ids": ["sec-fact:0000320187:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-06-01:2026-05-31:0000320187-26-000088", "sec-fact:0000320187:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2024-06-01:2025-05-31:0000320187-26-000088", "sec-chunk:sec-chunk-bc3fd9184a537859fe65095ff02ea10dcd05c09a5da80e09ae4e6c4c2903ba98", "sec-chunk:sec-chunk-02f3492d916dc6a552008801bd1f5719ad7d6745f4fbdf4e5e9354e7e26a9bb6", "sec-chunk:sec-chunk-743263ea52d14752dd26dfdaf28a481680754335c2fe979355408fcc75cbe335", "sec-chunk:sec-chunk-8023ae1aa1fd0d97ec73ae62f1d0524494c07e365ee9f59d271539166506e004"], "evidence": {"sec-fact:0000320187:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-06-01:2026-05-31:0000320187-26-000088": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2025-06-01 to 2026-05-31: 46,398,000,000.00 USD (filed 2026-07-15)\nCode-computed figures that use this fact:\n- revenue_growth_latest_fiscal_year (2026-05-31): value=0.00192187\n- free_cash_flow_margin_latest_fiscal_year (2026-05-31): value=0.047071\n- consensus_revenue_growth_current_year (FY2027e vs FY2026): value=-0.079738\n- reported_revenue_growth_last_year (FY2026 vs FY2025): value=0.00192187\n- revenue_growth_acceleration (FY2027e growth minus FY2026 growth): value=-0.0816599\n- points: fiscal_year=2026, revenue=4.6398e+10, growth=0.00192187", "sec-fact:0000320187:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2024-06-01:2025-05-31:0000320187-26-000088": "SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2024-06-01 to 2025-05-31: 46,309,000,000.00 USD (filed 2026-07-15)\nCode-computed figures that use this fact:\n- revenue_growth_latest_fiscal_year (2026-05-31): value=0.00192187\n- reported_revenue_growth_last_year (FY2026 vs FY2025): value=0.00192187\n- revenue_growth_two_year_average (FY2025 to FY2027e, per year): value=-0.0397758\n- points: fiscal_year=2025, revenue=4.6309e+10, growth=-0.0983801", "sec-chunk:sec-chunk-bc3fd9184a537859fe65095ff02ea10dcd05c09a5da80e09ae4e6c4c2903ba98": "8-K filed 2026-11-17:\nFiscal 2027 Outlook\nNIKE, Inc. is reaffirming its guidance for fiscal 2027. The Company continues to expect fiscal 2027 revenue to decline in the high-single digit range and operating income** to decline faster than revenue, resulting in an adjusted operating margin(2) of approximately 6% and adjusted EPS of $1.15 to $1.35, which excludes approximately $0.15 per share of restructuring expenses related to Pace*** for fiscal 2027. The Company expects to return approximately $2.4 billion to shareholders through dividends in fiscal 2027.\n2031 Financial Framework\nNIKE's 2031 financial framework establishes a path to sustainable, profitable growth. Using fiscal 2027 as the base, by fiscal 2031, the Company is targeting approximately $5 billion in incremental revenue growth. Performance Sports are expected to be the primary engine of growth, contributing approximately $4 billion of the incremental $5 billion of revenue growth, with Sportswear contributing approximately $1 billion.\nFiscal 2027 and fiscal 2028 represent a period of investment toward growth, focused on strengthening the underlying quality of the business. Revenue declines are expected to moderate in fiscal 2028, with NIKE targeting a return to market-level revenue growth in fiscal 2029. In fiscal 2030 and fiscal 2031, the Company expects revenue growth to accelerate and exceed market growth as its strategic investments gain traction, revenue quality improves and previously announced productivity initiatives contribute more fully to financial performance.", "sec-chunk:sec-chunk-02f3492d916dc6a552008801bd1f5719ad7d6745f4fbdf4e5e9354e7e26a9bb6": "8-K filed 2026-12-17:\nPace\nIn October 2026, NIKE announced Pace, which is expected to drive approximately $2.5 billion of annualized run-rate savings by fiscal 2031 with benefits beginning in fiscal 2027 and ramping up in fiscal 2029 and fiscal 2030. NIKE expects to incur approximately $1.3 billion in pre-tax charges associated with implementing Pace, which includes $0.3 billion recognized in fiscal 2026 and $0.3 billion expected in fiscal 2027 for severance-related costs.\nThe savings estimate is stated before the expected pre-tax charges described above and any future reinvestment. The expected savings, pre-tax charges and future cash expenditures are estimates and are subject to a number of assumptions, including local law requirements in various jurisdictions. Actual savings, charges and cash expenditures may differ, possibly materially, from these estimates.\nOutlook\nNIKE, Inc. is reaffirming its guidance for fiscal 2027 and continues to expect:\n• Revenues to decline in the high-single digit range.\n• Operating income to decline faster than revenue, resulting in an adjusted operating margin* of approximately 6 percent.\n• Effective tax rate to be in the mid-20 percent range, subject to changes in earnings mix and discrete tax items.\n• Adjusted diluted earnings per share* to be in the range of $1.15 to $1.35, which excludes approximately $0.15 of restructuring expenses related to Pace for fiscal 2027.\n• Shareholder returns of approximately $2.4 billion through dividends.\nConference Call", "sec-chunk:sec-chunk-743263ea52d14752dd26dfdaf28a481680754335c2fe979355408fcc75cbe335": "8-K filed 2026-10-01:\nNIKE expects Pace to deliver approximately $2.5 billion in cumulative savings through fiscal 2031, with approximately $1.0 billion of pre-tax charges, primarily consisting of employee-related costs, through fiscal 2031, in addition to approximately $0.3 billion of severance costs recognized in fiscal 2026. NIKE expects approximately $0.3 billion to be recognized in fiscal 2027.\nThe savings estimate is stated before the expected pre-tax charges described above and any future reinvestment. The expected savings, pre-tax charges and future cash expenditures are estimates and are subject to a number of assumptions, including local law requirements in various jurisdictions. Actual savings, charges and cash expenditures may differ, possibly materially, from these estimates.\nOutlook\n• Revenues are expected to decline high-single digits in fiscal 2027.\n• Effective tax rate for fiscal 2027 is expected to be in the mid-20 percent range, subject to changes in earnings mix and discrete tax items.\n• Adjusted Diluted earnings per share** is expected to be in the range of $1.15 to $1.35, which excludes approximately $0.15 of restructuring expenses related to Pace for fiscal 2027.\nConference Call", "sec-chunk:sec-chunk-8023ae1aa1fd0d97ec73ae62f1d0524494c07e365ee9f59d271539166506e004": "8-K filed 2026-11-17:\n* | If you have a body, you are an athlete.\n** | During the second quarter of fiscal 2027, the Company began presenting its outlook based on Operating income and Operating margin rather than earnings before interest and taxes (“EBIT”) and EBIT margin. Operating income and Operating margin are U.S. GAAP financial measures that exclude Other (income) expense, net, while EBIT and EBIT margin are non-GAAP financial measures that include Other (income) expense, net. The differences between these measures are immaterial to the Company's fiscal 2027 outlook.\n*** | The approximate $2.5 billion of expected Pace savings reflects cumulative savings through fiscal 2031 upon full implementation and thereafter as an annualized run-rate savings. The savings estimate is stated before the expected pre-tax charges described above and any future reinvestment. The expected savings, pre-tax charges and future cash expenditures are estimates and are subject to a number of assumptions, including local law requirements in various jurisdictions. Actual savings, charges and cash expenditures may differ, possibly materially, from these estimates."}} -->

**Claim (synthesis):** Nike designs and sells athletic footwear and apparel globally. The stock price reflects analyst expectations for revenue and EPS declines in fiscal 2027, with management guidance aligning with consensus for revenue and EPS. The main catalyst is the Pace program's potential to improve efficiency, while risks include delays, legal charges, and regional performance issues.

Source `sec-fact:0000320187:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2025-06-01:2026-05-31:0000320187-26-000088`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2025-06-01 to 2026-05-31: 46,398,000,000.00 USD (filed 2026-07-15)
> Code-computed figures that use this fact:
> - revenue_growth_latest_fiscal_year (2026-05-31): value=0.00192187
> - free_cash_flow_margin_latest_fiscal_year (2026-05-31): value=0.047071
> - consensus_revenue_growth_current_year (FY2027e vs FY2026): value=-0.079738
> - reported_revenue_growth_last_year (FY2026 vs FY2025): value=0.00192187
> - revenue_growth_acceleration (FY2027e growth minus FY2026 growth): value=-0.0816599
> - points: fiscal_year=2026, revenue=4.6398e+10, growth=0.00192187

Source `sec-fact:0000320187:us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax:USD:2024-06-01:2025-05-31:0000320187-26-000088`:

> SEC Company Facts us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax 2024-06-01 to 2025-05-31: 46,309,000,000.00 USD (filed 2026-07-15)
> Code-computed figures that use this fact:
> - revenue_growth_latest_fiscal_year (2026-05-31): value=0.00192187
> - reported_revenue_growth_last_year (FY2026 vs FY2025): value=0.00192187
> - revenue_growth_two_year_average (FY2025 to FY2027e, per year): value=-0.0397758
> - points: fiscal_year=2025, revenue=4.6309e+10, growth=-0.0983801

Source `sec-chunk:sec-chunk-bc3fd9184a537859fe65095ff02ea10dcd05c09a5da80e09ae4e6c4c2903ba98`:

> 8-K filed 2026-11-17:
> Fiscal 2027 Outlook
> NIKE, Inc. is reaffirming its guidance for fiscal 2027. The Company continues to expect fiscal 2027 revenue to decline in the high-single digit range and operating income** to decline faster than revenue, resulting in an adjusted operating margin(2) of approximately 6% and adjusted EPS of $1.15 to $1.35, which excludes approximately $0.15 per share of restructuring expenses related to Pace*** for fiscal 2027. The Company expects to return approximately $2.4 billion to shareholders through dividends in fiscal 2027.
> 2031 Financial Framework
> NIKE's 2031 financial framework establishes a path to sustainable, profitable growth. Using fiscal 2027 as the base, by fiscal 2031, the Company is targeting approximately $5 billion in incremental revenue growth. Performance Sports are expected to be the primary engine of growth, contributing approximately $4 billion of the incremental $5 billion of revenue growth, with Sportswear contributing approximately $1 billion.
> Fiscal 2027 and fiscal 2028 represent a period of investment toward growth, focused on strengthening the underlying quality of the business. Revenue declines are expected to moderate in fiscal 2028, with NIKE targeting a return to market-level revenue growth in fiscal 2029. In fiscal 2030 and fiscal 2031, the Company expects revenue growth to accelerate and exceed market growth as its strategic investments gain traction, revenue quality improves and previously announced productivity initiatives contribute more fully to financial performance.

Source `sec-chunk:sec-chunk-02f3492d916dc6a552008801bd1f5719ad7d6745f4fbdf4e5e9354e7e26a9bb6`:

> 8-K filed 2026-12-17:
> Pace
> In October 2026, NIKE announced Pace, which is expected to drive approximately $2.5 billion of annualized run-rate savings by fiscal 2031 with benefits beginning in fiscal 2027 and ramping up in fiscal 2029 and fiscal 2030. NIKE expects to incur approximately $1.3 billion in pre-tax charges associated with implementing Pace, which includes $0.3 billion recognized in fiscal 2026 and $0.3 billion expected in fiscal 2027 for severance-related costs.
> The savings estimate is stated before the expected pre-tax charges described above and any future reinvestment. The expected savings, pre-tax charges and future cash expenditures are estimates and are subject to a number of assumptions, including local law requirements in various jurisdictions. Actual savings, charges and cash expenditures may differ, possibly materially, from these estimates.
> Outlook
> NIKE, Inc. is reaffirming its guidance for fiscal 2027 and continues to expect:
> • Revenues to decline in the high-single digit range.
> • Operating income to decline faster than revenue, resulting in an adjusted operating margin* of approximately 6 percent.
> • Effective tax rate to be in the mid-20 percent range, subject to changes in earnings mix and discrete tax items.
> • Adjusted diluted earnings per share* to be in the range of $1.15 to $1.35, which excludes approximately $0.15 of restructuring expenses related to Pace for fiscal 2027.
> • Shareholder returns of approximately $2.4 billion through dividends.
> Conference Call

Source `sec-chunk:sec-chunk-743263ea52d14752dd26dfdaf28a481680754335c2fe979355408fcc75cbe335`:

> 8-K filed 2026-10-01:
> NIKE expects Pace to deliver approximately $2.5 billion in cumulative savings through fiscal 2031, with approximately $1.0 billion of pre-tax charges, primarily consisting of employee-related costs, through fiscal 2031, in addition to approximately $0.3 billion of severance costs recognized in fiscal 2026. NIKE expects approximately $0.3 billion to be recognized in fiscal 2027.
> The savings estimate is stated before the expected pre-tax charges described above and any future reinvestment. The expected savings, pre-tax charges and future cash expenditures are estimates and are subject to a number of assumptions, including local law requirements in various jurisdictions. Actual savings, charges and cash expenditures may differ, possibly materially, from these estimates.
> Outlook
> • Revenues are expected to decline high-single digits in fiscal 2027.
> • Effective tax rate for fiscal 2027 is expected to be in the mid-20 percent range, subject to changes in earnings mix and discrete tax items.
> • Adjusted Diluted earnings per share** is expected to be in the range of $1.15 to $1.35, which excludes approximately $0.15 of restructuring expenses related to Pace for fiscal 2027.
> Conference Call

Source `sec-chunk:sec-chunk-8023ae1aa1fd0d97ec73ae62f1d0524494c07e365ee9f59d271539166506e004`:

> 8-K filed 2026-11-17:
> * | If you have a body, you are an athlete.
> ** | During the second quarter of fiscal 2027, the Company began presenting its outlook based on Operating income and Operating margin rather than earnings before interest and taxes (“EBIT”) and EBIT margin. Operating income and Operating margin are U.S. GAAP financial measures that exclude Other (income) expense, net, while EBIT and EBIT margin are non-GAAP financial measures that include Other (income) expense, net. The differences between these measures are immaterial to the Company's fiscal 2027 outlook.
> *** | The approximate $2.5 billion of expected Pace savings reflects cumulative savings through fiscal 2031 upon full implementation and thereafter as an annualized run-rate savings. The savings estimate is stated before the expected pre-tax charges described above and any future reinvestment. The expected savings, pre-tax charges and future cash expenditures are estimates and are subject to a number of assumptions, including local law requirements in various jurisdictions. Actual savings, charges and cash expenditures may differ, possibly materially, from these estimates.

label:
note:

---

## 50. JPM:current_catalysts[0]

<!-- claim {"claim_id": "JPM:current_catalysts[0]", "ticker": "JPM", "section": "catalysts", "text": "Management Outlook for 2026: Management expects net interest income to be approximately $28 billion for Q4 2026 and $106.2 billion for full-year 2026, with adjusted expenses of $27.5 billion and $108.6 billion respectively. Could impact revenue and expenses, affecting both revenue_current_year, revenue_next_year, eps_current_year, and eps_next_year.", "evidence_ids": ["sec-chunk:sec-chunk-8486c1156e0a2a133ee694a86ca9b342d65254529b4f9d0b43d6d9424cbd3b22"], "evidence": {"sec-chunk:sec-chunk-8486c1156e0a2a133ee694a86ca9b342d65254529b4f9d0b43d6d9424cbd3b22": "10-Q filed 2026-11-03:\nJPMorganChase’s outlook for the fourth quarter and full year 2026 should be viewed against the backdrop of the global and U.S. economies, financial markets activity, the geopolitical environment, the competitive environment, client and customer activity levels, and regulatory and legislative developments in the U.S. and other countries where the Firm does business. Each of these factors will affect the performance of the Firm. The Firm will continue to make appropriate adjustments to its businesses and operations in response to ongoing developments in the business, economic, regulatory and legal environments in which it operates.\nThe Firm provided the following outlook information on October 13, 2026 in connection with announcing its results for the quarter ended September 30, 2026:\nFourth quarter 2026\n• Management expects net interest income to be approximately $28 billion and net interest income excluding Markets to be approximately $25.5 billion, market dependent.\n• Management expects adjusted expense to be approximately $27.5 billion, market dependent.\nFull-year 2026\n• Management expects net interest income to be approximately $106.2 billion and net interest income excluding Markets to be approximately $97.2 billion, market dependent.\n• Management expects adjusted expense to be approximately $108.6 billion, market dependent.\n• Management expects the net charge-off rate in Card Services to be approximately 3.2%."}} -->

**Claim (catalysts):** Management Outlook for 2026: Management expects net interest income to be approximately $28 billion for Q4 2026 and $106.2 billion for full-year 2026, with adjusted expenses of $27.5 billion and $108.6 billion respectively. Could impact revenue and expenses, affecting both revenue_current_year, revenue_next_year, eps_current_year, and eps_next_year.

Source `sec-chunk:sec-chunk-8486c1156e0a2a133ee694a86ca9b342d65254529b4f9d0b43d6d9424cbd3b22`:

> 10-Q filed 2026-11-03:
> JPMorganChase’s outlook for the fourth quarter and full year 2026 should be viewed against the backdrop of the global and U.S. economies, financial markets activity, the geopolitical environment, the competitive environment, client and customer activity levels, and regulatory and legislative developments in the U.S. and other countries where the Firm does business. Each of these factors will affect the performance of the Firm. The Firm will continue to make appropriate adjustments to its businesses and operations in response to ongoing developments in the business, economic, regulatory and legal environments in which it operates.
> The Firm provided the following outlook information on October 13, 2026 in connection with announcing its results for the quarter ended September 30, 2026:
> Fourth quarter 2026
> • Management expects net interest income to be approximately $28 billion and net interest income excluding Markets to be approximately $25.5 billion, market dependent.
> • Management expects adjusted expense to be approximately $27.5 billion, market dependent.
> Full-year 2026
> • Management expects net interest income to be approximately $106.2 billion and net interest income excluding Markets to be approximately $97.2 billion, market dependent.
> • Management expects adjusted expense to be approximately $108.6 billion, market dependent.
> • Management expects the net charge-off rate in Card Services to be approximately 3.2%.

label:
note:
