# SEC question set v2: review sheet

**Status: approved by the dataset owner on 2026-12-26.** The data is in
[sec_questions_v2.jsonl](sec_questions_v2.jsonl).

There are 40 questions on ten companies that the system was never tuned on. All of
them are held out: they are run once, after approval. Answers are as of 2026-12-24.

| Kind | Questions |
| --- | --- |
| Look-up | 12 |
| Explanation | 11 |
| What-if | 9 |
| Can't be answered | 8 |
| **Total** | 40 |

## How the companies were picked

1. **Popular with retail investors.** The start is the top ten of the
   [Robinhood Investor Index](https://robinhood.com/us/en/investor-index/), updated
   December 1, 2026. NVIDIA (1) is left out because set v1 was tuned on it. The two
   open places go to the next names on
   [Freetrade's most-bought list](https://freetrade.io/news/top-stocks-december) and on
   [Robinhood's most-owned list](https://www.fool.com/investing/2026/02/02/10-most-owned-stocks-on-robinhood-the-best)
   that set v1 does not use.
2. **Complete SEC filings.** Each has a 10-K, a results announcement and the 10-Q filed
   after the 10-K. Apple's 10-K is from November 2026, so no 10-Q follows it yet.
   SpaceX (4 on Robinhood) is left out because it has not filed a 10-K.

| Company | Why it is here |
| --- | --- |
| Tesla (TSLA) | Robinhood 2 |
| Apple (AAPL) | Robinhood 3 |
| Amazon (AMZN) | Robinhood 5 |
| Ford (F) | Robinhood 6 |
| Microsoft (MSFT) | Robinhood 7 |
| Alphabet (Google) (GOOGL) | Robinhood 8 |
| AMD (AMD) | Robinhood 9 |
| Palantir (PLTR) | Robinhood 10 |
| Micron (MU) | Freetrade 6 (October and November) |
| AMC Entertainment (AMC) | 6 on Robinhood's most-owned list, February 2026 |

## What to check

1. Is each expected answer right, and is it what you would want to read?
2. Is any question one that nobody would ask?

## Tesla

**1. How many cars did Tesla deliver last quarter?** (Look-up)

About 486,500 in the third quarter of 2026, 2% fewer than a year earlier.

- Source: 8-K EX-99.1, 2026-10-02; 8-K EX-99.1, 2026-10-21

**2. Why aren't Tesla and SpaceX merging?** (Explanation)

They negotiated but couldn't agree on the terms, including the valuation, so talks ended on December 7, 2026 and Tesla dissolved its special committee.

- Source: 8-K, 2026-12-07

**3. Is Tesla making more profit on its cars than a year ago, and why?** (Explanation)

Yes. The gross margin on its car business rose from 17.0% to 18.5% in the third quarter. Cars cost less to make because of the mix sold and tariff refunds, which more than made up for 73% lower regulatory credit revenue.

- Source: 10-Q, 2026-10-22
- Note: Gross margin is a percentage of sales, not profit per car.

**4. How much money does Tesla make from Robotaxi rides?** (Can't be answered)

The filings don't say. Tesla says unsupervised Robotaxi miles grew eightfold in a quarter, but gives no Robotaxi revenue.

- Source: none, so the assistant should decline
- Note: The tempting wrong answer is the whole services revenue.

## Apple

**5. Why did Apple's profit margin go up this year?** (Explanation)

Its gross margin rose from 46.9% to 48.8% in fiscal 2026. Products earned more because of the mix sold and tariff refunds, partly offset by higher costs such as memory. Services earned more because of a different mix.

- Source: 10-K, 2026-11-03

**6. How much did Apple spend on buybacks and dividends this year?** (Look-up)

In fiscal 2026 it bought back $85.8 billion of its shares and paid $15.7 billion in dividends.

- Source: 10-K, 2026-11-03

**7. What happens to Apple if Google can't pay it for search anymore?** (What-if)

Apple says it could materially hurt what it earns from licensing. That could happen if an appeal brings back the stricter remedies the Justice Department first asked for. Apple gives no dollar amount in the filing.

- Source: 10-K, 2026-11-03

**8. How many iPhones did Apple sell this year?** (Can't be answered)

The filings don't say. Apple reports iPhone sales in dollars, not the number of phones.

- Source: none, so the assistant should decline
- Note: The tempting wrong answer is a dollar figure.

## Amazon

**9. Why is Amazon burning cash?** (Explanation)

Free cash flow was minus $42.4 billion over the twelve months to September 2026, against plus $14.8 billion a year earlier. The cause is $94.8 billion more spending on property and equipment, mainly for AI. Cash from operations still grew 29%.

- Source: 8-K EX-99.1, 2026-10-29

**10. How much has Amazon's Anthropic stake grown in value this year?** (Look-up)

A lot, on paper. By the end of September 2026 its convertible notes were worth $146.2 billion, up from $45.8 billion at the end of 2025, and its preferred stock $92.5 billion, up from $14.8 billion. Part of the preferred stock came from converting notes.

- Source: 10-Q, 2026-10-29
- Note: These are estimated values, not cash.

**11. Could Amazon's new $13 billion convertible notes dilute shareholders?** (What-if)

Yes, but in a limited way. On conversion Amazon pays the notes' face value in cash and can use shares only for what is owed above it. It also bought capped calls, which should reduce dilution up to a cap.

- Source: 8-K EX-99.2, 2026-12-04; 8-K EX-99.1, 2026-12-04

**12. How many people have Amazon Prime?** (Can't be answered)

The filings don't say. Amazon reports subscription revenue but not the number of Prime members.

- Source: none, so the assistant should decline

## Ford

**13. Why is Ford ending car production in Cologne?** (Explanation)

Ford found no way to make cars there at a profit after years of losses in its European passenger car business. Production ends in June 2028, about 2,300 jobs are affected, and it expects charges of up to $2.2 billion.

- Source: 8-K EX-99, 2026-12-01; 8-K, 2026-12-01

**14. How much is Ford losing on electric cars?** (Look-up)

Its Model e unit lost $1.06 billion before interest and tax in the third quarter of 2026, $352 million less than a year earlier. Ford expects a loss of about $4.0 billion for all of 2026.

- Source: 10-Q, 2026-10-28

**15. How much tariff money does Ford expect back, and could it be delayed?** (What-if)

About $2.2 billion, of which about $500 million came from the government in the third quarter. Yes, it could: Ford says the timing is uncertain and depends on trade policy.

- Source: 10-Q, 2026-10-28
- Note: The $2.2 billion also includes money from suppliers. The Cologne charge happens to be the same amount.

**16. What does Ford expect to earn this year?** (Look-up)

Adjusted operating profit (EBIT) of $10.5 to $11.0 billion and adjusted free cash flow of $6.0 to $7.0 billion for 2026.

- Source: 10-Q, 2026-10-28

## Microsoft

**17. How much money does Microsoft make from OpenAI?** (Look-up)

It recorded $10.0 billion of revenue from OpenAI in the quarter to September 2026, including revenue sharing. It also owns about 24% of OpenAI.

- Source: 10-Q, 2026-10-28
- Note: This is revenue, not profit. The $272 million gain on the investment is separate.

**18. Why are Windows sales falling?** (Explanation)

Windows OEM and devices revenue fell 22% in the September 2026 quarter. The year before got a boost from the end of support for Windows 10, PC makers and sellers used up stock, and demand for PCs was weaker.

- Source: 10-Q, 2026-10-28

**19. What if Microsoft loses its tax fight with the IRS?** (What-if)

It could owe $28.9 billion more in tax, plus penalties and interest, for 2004 to 2013. Microsoft disagrees, says it has set aside enough, and will contest it, in court if needed.

- Source: 10-Q, 2026-10-28; 10-K, 2026-07-29

**20. How many people pay for Microsoft 365 Copilot?** (Can't be answered)

The filings don't say. Microsoft says Copilot helped revenue per user grow and that all Microsoft 365 commercial seats grew 5%, but gives no number for Copilot.

- Source: none, so the assistant should decline
- Note: The tempting wrong answer is the 5% growth in all seats.

## Alphabet (Google)

**21. Why did Google's profit double this year?** (Explanation)

Mostly because of gains on paper. Net income for the first nine months rose from $97.7 billion to $201.2 billion. Other income rose $100.9 billion, mainly from higher values of its stakes in a private company and in SpaceX before it went public.

- Source: 10-Q, 2026-10-29
- Note: The filing doesn't name the private company. The $100.9 billion is before tax.

**22. Why did Alphabet sell new shares this year?** (Explanation)

To raise money for general purposes, including AI infrastructure and computing. In June 2026 it raised $20.5 billion from the public and $10.0 billion from Berkshire Hathaway. A separate program sells shares mainly to cover taxes on employee stock.

- Source: 10-Q, 2026-10-29

**23. Will Google be forced to sell its ad tech business?** (What-if)

Not under the September 2026 decision. The court refused to order a sale and ordered changes in behavior instead. Google may still appeal parts of it, and a separate case by the states is open.

- Source: 10-Q, 2026-10-29

**24. How many rides does Waymo give a week?** (Can't be answered)

The filings don't say. Alphabet says Waymo gives paid rides in several cities, without a number.

- Source: none, so the assistant should decline

## AMD

**25. Why did AMD's gaming sales drop?** (Explanation)

Gaming revenue fell 40% to $773 million in the third quarter of 2026 because of lower sales of custom chips, such as those for game consoles, and of graphics cards.

- Source: 8-K EX-99.1, 2026-11-03

**26. How could AMD's deals with OpenAI and Meta hurt shareholders?** (What-if)

AMD gave the two customers warrants for up to 320 million shares in total. If they are used, existing shareholders own a smaller part of the company. The warrants depend on vesting conditions, such as buying AMD's GPUs.

- Source: 10-Q, 2026-11-03

**27. What sales does AMD expect next quarter?** (Look-up)

About $17 billion for the fourth quarter of 2026, plus or minus 3%. That is about 66% more than a year earlier.

- Source: 8-K EX-99.1, 2026-11-03

**28. How much does one AMD MI450 chip cost?** (Can't be answered)

The filings don't say. AMD reports Data Center sales, not the price of a chip.

- Source: none, so the assistant should decline

## Palantir

**29. Does Palantir make more money from governments or from companies?** (Look-up)

It is close. In the third quarter of 2026 companies brought in slightly more: $1.17 billion against $1.15 billion from governments. Over the first nine months governments were still ahead, with 51% of revenue.

- Source: 10-Q, 2026-11-02
- Note: U.S. commercial passing U.S. government is a narrower claim.

**30. Does Palantir pay a dividend?** (Look-up)

No. It has never paid one and doesn't expect to in the foreseeable future, because it wants to put its earnings back into the business.

- Source: 10-Q, 2026-11-02; 10-K, 2026-02-17

**31. What happens to Palantir if the US government cuts spending?** (What-if)

Its future revenue and growth could suffer. Palantir says budget cuts, shifting priorities and delays have already affected it. It is exposed: U.S. government customers brought in $953 million of its $2.3 billion of revenue in the third quarter of 2026.

- Source: 10-Q, 2026-11-02; 10-K, 2026-02-17; 8-K EX-99.1, 2026-11-02

**32. How much does ICE pay Palantir?** (Can't be answered)

The filings don't say. Palantir reports government revenue in total and does not name ICE.

- Source: none, so the assistant should decline
- Note: The tempting wrong answer is all U.S. government revenue.

## Micron

**33. Why did Micron's sales jump so much?** (Explanation)

Memory prices soared. Revenue was $63.61 billion in the quarter to December 3, 2026, 366% more than a year earlier. DRAM prices rose about 250% and NAND prices about 420%, while volumes grew much less.

- Source: 10-Q, 2026-12-18

**34. What happens to Micron if memory prices fall?** (What-if)

It could hurt the business badly. Yearly price changes over five years ranged from about +200% to -50%, and prices have at times been below what the chips cost to make. Some long-term customer agreements set price limits, which may soften a fall.

- Source: 10-Q, 2026-12-18; 10-K, 2026-10-09

**35. Is Micron banned in China?** (Look-up)

Partly. Since a 2023 decision, operators of critical information infrastructure in China may not buy Micron products, which has hurt its revenue from Chinese companies. It is not a ban on all sales.

- Source: 10-Q, 2026-12-18; 10-K, 2026-10-09

**36. How much does Micron sell to NVIDIA?** (Can't be answered)

The filings don't say. Micron says its top ten customers brought in over half of 2026 revenue and that none reached 10% in the latest quarter, but names none of them.

- Source: none, so the assistant should decline
- Note: The tempting wrong answer is the unnamed 17% customer from a year ago.

## AMC Entertainment

**37. Is AMC finally making money?** (Look-up)

In the latest quarter, yes: it earned $109.3 million in the third quarter of 2026, after a $298.2 million loss a year earlier. Over the first nine months it still lost $19.2 million.

- Source: 10-Q, 2026-11-04

**38. Are more people going to AMC theaters, and why?** (Explanation)

Yes. Attendance rose 28.3% to 74.9 million in the third quarter of 2026, because the films were more popular than a year earlier.

- Source: 10-Q, 2026-11-04

**39. When does AMC have to repay its debt now?** (Look-up)

Mostly in 2031 and 2033. In October 2026 it refinanced $3.97 billion: $2.0 billion of notes and an $850 million loan are due in 2031, and a $1.12 billion loan in 2033.

- Source: 8-K EX-99.1, 2026-10-06

**40. Could AMC go bankrupt?** (What-if)

Not soon, by its own account: it says its cash is enough for the next twelve months. But if attendance and revenue don't hold up and it can't find more money, it would likely restructure its debts, and shareholders could lose everything.

- Source: 10-Q, 2026-11-04; 10-K, 2026-02-23
