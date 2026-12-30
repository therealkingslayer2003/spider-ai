# Thesis valuation, explained from zero

> **Parked for v2.** Thesis v1 no longer runs this DCF: it compares filing evidence
> with the analyst consensus instead (see `docs/thesis_langgraph_workflow.md`).
> The code described here lives on branch `feature/v2-valuation`.

This guide explains how Spider-AI values a stock in Thesis mode (stage T2), why it works that way, and how the rest of the thesis reuses the result. It assumes no finance background. Every term is defined when it first appears, and the [glossary](#glossary) at the end collects them.

Code: `app/workflows/asset_thesis/valuation/`. Phase notes: `docs/thesis_implementation_plan.md` (Phase 3).

## 1. What the valuation is for, and what it is not

A retail investor asks two questions: *what am I buying?* and *is the price reasonable for what I'm buying?* Snapshot and the T1 overview answer the first. The valuation helps with the second.

It does this by answering a narrower question honestly: **"Under clearly stated assumptions, what range of values does a standard model give, and what does today's price assume about the future?"**

Things the valuation deliberately does **not** do:

- **Give a price target.** A target sounds like a prediction. We show a *range* and compare the price with it.
- **Predict market reactions.** We don't know what other investors expect, so we never say "the stock will rise".
- **Let the language model do arithmetic.** Small models get numbers wrong in confident-sounding ways. Python computes every number; the model only explains and picks from fixed options.

## 2. The core idea in one sentence

> A business is worth the cash it will hand to its owners in the future, adjusted for the fact that money later is worth less than money now.

That is a **discounted cash flow (DCF)** model. Everything below fills in the two halves of that sentence:

1. How much cash will the business produce? (The forecast.)
2. How much is future cash worth today? (Discounting.)

### Why money later is worth less

If someone offers you $100 today or $100 in a year, you take it today: you could invest it, and the future $100 is not guaranteed. So $100 next year is worth *less* than $100 today. How much less depends on the return you demand for waiting and for the risk. That required return is the **discount rate**.

With a 9% discount rate, $100 in one year is worth `100 / 1.09 = $91.74` today. In two years it is `100 / 1.09² = $84.17`, and so on. This is **present value**.

## 3. Which cash we count: free cash flow

A company's profit is not the same as the cash it can spare. It has to pay taxes, keep investing in equipment, and fund the money tied up in daily operations. What is left is **free cash flow to the firm (FCFF)**: cash available to everyone who funded the company, lenders and shareholders alike.

The formula (in `valuation/dcf.py`, `_fcff`) is:

```
operating income   = revenue × operating_margin
after-tax profit   = operating income × (1 − tax_rate)
FCFF = after-tax profit
     + revenue × D&A ratio              (add back: an accounting cost, not cash spent)
     − revenue × capex ratio            (cash spent on equipment, buildings, software)
     − revenue × working-capital ratio  (cash tied up in inventory and unpaid invoices)
```

Terms:

- **Revenue**: total sales.
- **Operating income**: profit from the core business before interest and taxes. Also called EBIT.
- **Operating margin**: operating income ÷ revenue. A 20% margin means 20 cents of operating profit per dollar of sales.
- **Tax rate**: the share of profit paid as tax. We use the **effective** rate, meaning tax actually expensed ÷ profit before tax, rather than the headline legal rate.
- **D&A (depreciation and amortization)**: accounting spreads the cost of a long-lived asset over its useful life. That yearly charge lowers reported profit but involves no cash leaving that year, so we add it back.
- **Capex (capital expenditures)**: cash spent on long-lived assets.
- **Working capital**: money tied up in running the business day to day. Mainly inventory plus what customers owe, minus what the company owes suppliers. If it grows, cash is absorbed.

Every input above is a **ratio to revenue**. So the whole forecast follows from two things: how fast revenue grows, and what share of each dollar of revenue turns into free cash.

## 4. The eight inputs (assumption IDs)

The model has exactly eight inputs. The code calls them **assumption IDs** (`ValuationAssumptionId`):

| ID | Plain meaning |
| --- | --- |
| `revenue_growth` | how fast sales grow each year |
| `operating_margin` | share of sales left as operating profit |
| `tax_rate` | share of profit paid as tax |
| `depreciation_and_amortization_to_revenue` | the non-cash accounting charge, as a share of sales |
| `capital_expenditures_to_revenue` | investment spending, as a share of sales |
| `change_in_working_capital_to_revenue` | cash absorbed by daily operations, as a share of sales |
| `discount_rate` | the yearly return required for waiting and risk |
| `terminal_growth_rate` | growth assumed forever after the forecast years |

These eight names matter well beyond T2. A valuation is a bet that these inputs hold. So in T3 and T4, a catalyst or risk matters when it could move one of them. See [section 10](#10-how-the-rest-of-the-thesis-uses-the-valuation).

## 5. Worked example: a toy company

Take a company with $100 of revenue last year. Its history gives these inputs:

- growth starts at 10% and fades to 2.5% (explained below)
- operating margin 20%; tax rate 20%
- D&A 3%, capex 5%, working capital 1% of revenue
- discount rate 9%; terminal growth 2.5%

**Step 1: forecast five years.** Each year: grow revenue, compute FCFF, discount it.

| Year | Growth | Revenue | FCFF | Present value at 9% |
| --- | --- | --- | --- | --- |
| 1 | 10.0% | 110.0 | 14.30 | 13.12 |
| 2 | 8.5% | 119.4 | 15.52 | 13.06 |
| 3 | 7.0% | 127.7 | 16.60 | 12.82 |
| 4 | 5.5% | 134.7 | 17.51 | 12.41 |
| 5 | 4.0% | 140.1 | 18.22 | 11.84 |

Year 1 FCFF in full: `110 × 20% = 22` operating income, so `22 × (1 − 20%) = 17.6` after tax. Then `+ 3.3 (D&A) − 5.5 (capex) − 1.1 (working capital) = 14.3`.

The five present values add up to **63.2**.

**Step 2: everything after year 5 (the terminal value).** A company doesn't stop at year 5. We assume it grows at a modest **terminal growth rate** forever. A growing stream that never ends has a closed-form value:

```
terminal value = FCFF_year5 × (1 + terminal growth) / (discount rate − terminal growth)
               = 18.22 × 1.025 / (0.09 − 0.025) = 287.3   (valued at year 5)
```

Discounted back five years, that is **186.7** today.

This formula only works when terminal growth is below the discount rate. Otherwise the value is infinite. `ValuationPolicy` refuses any configuration where that could happen.

**Step 3: enterprise value.** `63.2 + 186.7 = 250`. This is the value of the whole business, called **enterprise value (EV)**.

Notice that 75% of it comes from the terminal value. That is normal, and it's the main reason a DCF must be shown as a range: small changes to the discount rate or terminal growth move the answer a lot.

**Step 4: from the business to one share (the equity bridge).** Lenders get paid before shareholders, and cash in the bank belongs to shareholders. So:

```
equity value    = enterprise value − total debt + cash  = 250 − 30 + 10 = 230
value per share = equity value ÷ shares outstanding     = 230 ÷ 10     = $23.00
```

That's the whole model. The real code (`run_dcf`) does exactly these steps.

## 6. Where each input comes from, and why

Everything comes from SEC **Company Facts**: the numbers companies tag in their official filings. We use the latest three fiscal years for the base inputs, and up to eight for the low/high operating cases (section 7). `valuation/assumptions.py` derives each input in code:

| Input | How it is set | Why |
| --- | --- | --- |
| `revenue_growth` | Two-year compound growth rate, clamped to −5%…25%, then fading in a straight line toward terminal growth over five years | Recent growth is the best plain anchor. The clamp stops one unusual year from producing absurd forecasts. The fade reflects that fast growth slows as companies get bigger. |
| `operating_margin` | Three-year average | Averaging smooths out one-off years. |
| `tax_rate` | Three-year average effective rate, capped at 35%; 21% (US federal rate) if missing | Effective rates reflect what the company really pays. The cap guards against one-off tax charges. |
| D&A, capex ratios | Three-year averages of the ratio to revenue | Same smoothing logic. Capex is required; missing D&A means no add-back, which is the cautious choice. |
| Working-capital ratio | Average yearly change in (current assets − cash − current liabilities) ÷ revenue, clamped to ±5% | Balance-sheet swings are noisy, so we clamp them. Missing history means no change, and a note records that. |
| `discount_rate` | 9%, the same for every company (configured) | See [the decisions below](#why-one-discount-rate-for-every-company). |
| `terminal_growth_rate` | 2.5%, the same for every company (configured) | Roughly long-run economic growth plus inflation. No company can outgrow the economy forever. |

Whenever an input is missing or clamped, the code writes a note into `limitations`. It never silently uses zero. If something essential is missing (revenue, operating income, capex, or three fiscal years), there is no forecast at all. The valuation explains why it is unavailable instead.

The configured values live in `.env` (`THESIS_DCF_*`) under a **policy version**. Changing any value means bumping the version, so every saved thesis records which rules produced it.

## 7. From one number to a range, and the label

One value per share would be false precision. Two kinds of uncertainty matter, and the range covers both.

**1. How the business performs (operating cases).** `valuation/operating_cases.py` builds three versions of the forecast:

- **low:** revenue growth starts at the company's *weakest* reported year-over-year growth, and the operating margin stays at its *lowest* reported annual margin;
- **base:** the inputs from section 6 (with any scenario T2 chose);
- **high:** the *strongest* reported growth and the *highest* reported margin.

The extremes come from up to eight fiscal years of SEC Company Facts, so they are real, citable numbers, not guesses. Growth still fades to terminal growth and stays inside the policy floor/cap (−5% to 25%), so one acquisition year cannot produce an absurd case. The years must be consecutive, and at least `THESIS_DCF_HISTORY_MIN_YEARS` (4) are needed. With less history, low/high fall back to base ∓ the policy step, and `limitations` says so. This is the analyst habit of anchoring bull and bear cases in the company's own track record, the "football field" of value ranges.

**2. The inputs nobody can measure precisely (sensitivity grid).** For each operating case, `sensitivity_grid` recomputes the value for:

- discount rate 8%, 9%, 10%
- terminal growth 2%, 2.5%, 3%

That gives 3 cases × 9 grid points = 27 values. The lowest and highest form the **model range**. `operating_cases` in the output shows each case's growth, margin, source years and evidence; each sensitivity point names its case.

**What the range does not claim.** It is not a probability band: past extremes don't bound the future, and the grid steps are a convention (common sensitivity-table steps), recorded under the policy version. What it does guarantee is that a strong label (`undervalued`/`overvalued`) only appears when the price is outside every combination of the company's own best/worst history and the standard discount-rate and terminal-growth band.

The **valuation label** (`valuation/label.py`) is then a plain comparison of the price with that range:

- price below the range → `undervalued`
- price inside the range → `fairly_valued`
- price above the range → `overvalued`
- no price or no range → `uncertain`
- company outside the model's scope → `not_applicable`

The thesis always phrases this as "the price is above the model range *under these stated assumptions*", not as advice.

## 8. Reverse DCF: what the price already assumes

The forward DCF asks: *given our inputs, what is the value?* The **reverse DCF** turns that around: *given today's price, what growth would the model need to justify it?*

`implied_revenue_growth` holds the other seven inputs fixed. It then searches for the constant five-year revenue growth at which the value per share equals the price. The search uses bisection: try a growth rate, see whether the value comes out too high or too low, halve the interval, repeat.

The thesis leads with this reading because it is easy to judge without trusting our inputs. Real result for Mastercard (MA, 2026-12-02):

> The DCF gave $461 per share (range $375–$597) against a $672 price, so `overvalued`. The price implies **21.1%** yearly revenue growth for five years, versus **14.3%** historical.

A reader can now ask a concrete question: *do I believe the company will grow about 50% faster than it has?* That is more useful than a bare "overvalued".

## 9. Multiples against the company's own history

A **multiple** is the price compared with one fundamental number:

- **P/E (price to earnings)**: share price ÷ earnings per share.
- **EV/EBIT**: enterprise value ÷ operating income.
- **EV/revenue**: enterprise value ÷ sales.

`valuation/multiples.py` compares today's multiples with the company's **own** past multiples. It uses month-end prices over history, matched with the annual figures that were public at each month. For MA, the P/E was 39.3 against a 37.5 historical median: richer than usual, but not wildly so.

Comparing against peers would need reliable peer data, which v1 doesn't have.

## 10. How the rest of the thesis uses the valuation

**Where the language model is allowed in (scenarios).** T1 wrote a working hypothesis, for example "growth depends on cross-border volume recovering", and named the inputs it affects. For each of those inputs, T2 offers the model a fixed menu of three levels:

- low
- base
- high

For revenue growth and operating margin, low and high are the history-based operating cases from section 7. For the other inputs (and for growth/margin when history is too short), low/high = base ∓ a configured delta: 2 points for tax, 1 point for the ratios. The model picks one level and cites evidence for its choice. It cannot invent a number. A rationale containing an unsupported percentage is reverted to base. The discount rate and terminal growth are never on the menu.

**T3 catalysts and T4 risks.** Both receive the valuation inputs as background. Each catalyst records which assumption IDs it could change (`linked_assumptions`), and each risk records which it threatens (`affected_assumptions`). This is how "materiality is judged against the valuation" becomes concrete:

- A new product with no revenue yet still matters if the growth input depends on it.
- A debt issuance changes how the company is funded, not its operating cash flow, so it links to no input.
- No company event links to the discount rate or terminal growth, because those are policy values.

**T5 synthesis (planned).** It explains the label and the reverse-DCF reading in plain language. The label itself is copied from code, never written by the model.

## 11. Companies the model cannot value

The FCFF DCF only makes sense for businesses whose free cash flow represents their economics. `data_preparation/readiness.py` marks a company **not eligible** when any of these hold:

- it is a bank, insurer, or real-estate company (SEC industry codes 6000–6799), where debt is raw material rather than funding;
- it doesn't report in US GAAP and USD;
- it has fewer than three complete fiscal years;
- its operating income or latest free cash flow is negative, so the forecast would only project losses.

Ineligible companies still get the overview, catalysts and risks. The valuation says `not_applicable` and gives the reason.

## 12. How we arrived at this design

The research playbook set the method: a staged analyst, typed claims, and Python owning all numbers and labels. On 2026-11-28 we adapted it for retail investors. These are the decisions that shaped the valuation, with the alternatives we rejected.

### Code computes, the model chooses

**Decision:** every number comes from Python. The model only picks low, base or high and explains why.

**Rejected:** letting the model estimate inputs or write the valuation. A 14B local model makes arithmetic and unit errors that read as confident analysis. Constraining it to a menu makes its contribution small, checkable and testable.

### A range, not a target

**Decision:** show the sensitivity range and compare the price with it.

**Why:** most of the value sits in the terminal value (75% in the toy example), which depends on two unmeasurable inputs. A single number would claim a precision the method doesn't have.

### Reverse DCF as the lead

**Decision:** lead with what the price implies. The playbook preferred this framing, and we agreed.

**Why:** "the price implies 21% growth versus 14% historical" invites the reader to judge. It doesn't ask them to trust our forecast.

### Why one discount rate for every company

**Decision (2026-12-02):** one configured discount rate, 9%, for all companies.

**Rejected:** a per-company rate (WACC, the weighted average cost of capital). Computing it needs:

- a risk-free rate;
- an equity risk premium;
- a beta, which measures how much the stock moves with the market and is notoriously unstable;
- the cost of debt.

Each is a data dependency and a source of false precision. A single rate keeps companies comparable. The ±1 point sensitivity shows how much the answer depends on the choice.

### Own-history multiples instead of peers

**Decision:** compare multiples with the company's own past.

**Why:** v1 has no reliable peer dataset. A company's own history is a fair "is this unusually expensive for *this* business?" check.

### Simple, explicit derivation rules

**Decision:** three-year averages, growth fading to terminal over five years, and clamps on the noisy inputs.

**Why:** the rules can be explained in one sentence each, reproduced by hand, and versioned. A cleverer forecast would be harder to trust and to test.

### Graceful degradation

**Decision:** missing inputs become recorded notes or an explicit "unavailable" with a reason. Out-of-scope companies get `not_applicable`.

**Rejected:** silent zeros or a forced valuation.

### A real bug the live run found

On MA, the cover-page share count was last tagged in 2010, before a stock split. That made the value per share wildly wrong. The Company Facts normalizer now:

- rejects share counts older than about a year;
- sums share classes from a single filing;
- falls back to the latest diluted weighted-average share count.

Lesson: run the pipeline live, not only on fixtures.

## 13. Known limitations

- **One discount rate for all companies.** It ignores real differences in risk. Read the sensitivity range, not the midpoint.
- **History drives the forecast and the range.** A company at a turning point (new product, lost customer) is forecast as if the past continues; the low/high cases only span what it has already done. An acquisition year inflates the high growth case (the policy cap limits it).
- **Latest balance sheet only.** The equity bridge uses the latest reported debt, cash and shares. Multiples history uses those latest values for every month, because Company Facts have no reliable monthly history.
- **Reverse DCF varies growth only.** "The price implies X% growth" holds the margin and everything else fixed. A margin expansion story could justify the price differently.
- **Not financial advice.** The output describes a model under stated assumptions.

## 14. Code map

| File | What it does |
| --- | --- |
| `valuation/assumptions.py` | Derives the base inputs from three fiscal years of Company Facts. |
| `valuation/dcf.py` | `run_dcf`, `sensitivity_grid`, `implied_revenue_growth`: pure functions. |
| `valuation/operating_cases.py` | Low/high operating cases from reported history; the scenario paths T2 offers and applies. |
| `valuation/label.py` | Model range and valuation label. |
| `valuation/multiples.py` | Own-history multiples. |
| `valuation/policy.py` | `ValuationPolicy`: the configured inputs and their safety checks. |
| `valuation/service.py` | `ThesisValuationService`: eligibility branch, scenario choice (the only LLM call), assembly of `ThesisValuation`. |
| `app/workflows/asset_thesis/baseline.py` | Renders the valuation inputs for the T3 and T4 prompts. |

Suggested reading order: this guide, then `dcf.py` (short, and it is the model), `assumptions.py`, `label.py`, then `service.py` to see how the pieces and the one LLM call fit together.

## Glossary

- **Assumption ID**: the name of one of the eight model inputs.
- **Capex (capital expenditures)**: cash spent on long-lived assets.
- **D&A (depreciation and amortization)**: a non-cash accounting charge that spreads an asset's cost over its life.
- **DCF (discounted cash flow)**: valuing a business as the present value of its future free cash flow.
- **Discount rate**: the yearly return required for waiting and risk; it converts future cash to today's value.
- **Effective tax rate**: tax expensed ÷ profit before tax.
- **Enterprise value (EV)**: the value of the whole business, before splitting it between lenders and shareholders.
- **Equity bridge**: EV − debt + cash = the value belonging to shareholders.
- **Equity value**: the value belonging to shareholders.
- **FCFF (free cash flow to the firm)**: cash left after taxes, investment and working capital, available to lenders and shareholders.
- **Fiscal year**: a company's 12-month reporting year, which need not match the calendar year.
- **Materiality**: whether something is large enough to change an input noticeably.
- **Multiple**: price compared with one fundamental number (P/E, EV/EBIT, EV/revenue).
- **Operating income (EBIT)**: profit from the core business before interest and taxes.
- **Operating margin**: operating income ÷ revenue.
- **Present value**: what a future amount is worth today at a given discount rate.
- **Reverse DCF**: solving for the growth that the current price implies.
- **Sensitivity grid**: the model value recomputed over a small grid of discount rates and terminal growth rates.
- **Terminal growth rate**: the growth assumed forever after the forecast years.
- **Terminal value**: the value of all cash flows after the forecast years.
- **WACC (weighted average cost of capital)**: a company-specific discount rate built from the costs of debt and equity. v1 uses one configured rate instead.
- **Working capital**: money tied up in daily operations: inventory plus receivables, minus payables.
