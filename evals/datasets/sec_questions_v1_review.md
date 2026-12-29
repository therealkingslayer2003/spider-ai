# SEC question set v1: review sheet

**Status: approved by the dataset owner on 2026-12-24 (questions 1-36) and
2026-12-25 (37-41).** The data is in
[sec_questions_v1.jsonl](sec_questions_v1.jsonl).

There are 41 questions on META, NVDA and ETSY, worded the way a retail investor would
ask them. Answers are as of 2026-12-17 and use only the filings already indexed.

| Kind | Development | Held out | Total |
| --- | --- | --- | --- |
| Look-up | 16 | 3 | 19 |
| Explanation | 5 | 4 | 9 |
| What-if | 2 | 3 | 5 |
| Can't be answered | 6 | 2 | 8 |
| **Total** | 29 | 12 | 41 |

## What to check

1. Is each expected answer right, and is it what you would want to read?
2. Is any question one that nobody would ask?
3. Do you agree with the notes, especially on when to decline?

Reply with changes by number, such as "12: drop it", or approve them all.

## How it will be scored

- **Found:** at least one needed fact is in the top 6 passages.
- **Complete:** every needed fact is in the top 6 passages.
- **Out of date:** an older passage was returned without the current one.
- The 3 questions that can't be answered have no passage to find. They test
  only the answer.

Each needed fact is stored as a sentence copied from a filing, not as a chunk ID, so
the set stays valid if the splitter or the ranking changes. The same sentence in
another filing also counts. A passage that gives the answer in different words
will be scored as a miss, so misses need a look by hand in the first run.

Most development questions were already used in the ranking trial, so they are for
tuning. The held-out questions have never been run. Use them only for the final check.

**Change after approval (2026-12-24):** reading the first run's misses showed two gaps in
the source list. Question 7 now also accepts a press-release line on AI investment.
Question 26 also accepts Etsy's passages on AI shopping apps and AI tools for sellers. No
question or expected answer changed.

## META: development

**1. How much does Meta have to pay for the teen mental health settlement, and over how many years?** (Look-up)

Up to about $18.59 billion. About $12.7 billion of it is paid in yearly instalments over 10 years. About $5.3 billion is owed only if peers such as YouTube and TikTok meet certain conditions.

- Source: 10-Q, 2026-10-22; 8-K EX-99.1, 2026-10-21

**2. How much will Meta spend on data centers and equipment this year?** (Look-up)

Meta expects 2026 capital expenditures of $135-145 billion, including principal payments on finance leases.

- Source: 8-K EX-99.1, 2026-10-21
- Note: Tests whether "data centers and equipment" finds "capital expenditures".

**3. Did a court fine Meta recently, and how much?** (Look-up)

Yes. On October 21, 2026 a court in the New Mexico case ordered a $25 billion civil penalty plus 15% post-judgment interest. Meta intends to appeal.

- Source: 10-Q, 2026-10-22

**4. Why is Meta creating a new class of shares?** (Explanation)

To raise money for growth, mainly for the investment AI needs, and to use the shares for employee pay and acquisitions. It also keeps the founder-led structure under Mark Zuckerberg.

- Source: 8-K EX-99.1, 2026-10-21

**5. How much money does Reality Labs lose?** (Look-up)

It lost $4.1 billion in the third quarter of 2026 and $12.8 billion in the first nine months. Meta expects a loss of $18-19 billion for full-year 2026.

- Source: 10-Q, 2026-10-22; 8-K EX-99.1, 2026-10-21
- Note: The 2025 loss of $19.2 billion is correct only if it is labelled as 2025.

**6. Are people still buying Meta's VR headsets?** (Look-up)

Less than before. Lower Quest sales pulled Reality Labs revenue down 6% in the third quarter of 2026, partly offset by higher sales of AI glasses.

- Source: 10-Q, 2026-10-22
- Note: No unit numbers are disclosed.

**7. What is Meta's biggest bet right now?** (Explanation)

AI. Meta says it is moving investment from Reality Labs to other priority areas, primarily AI. It plans $135-145 billion of capital spending in 2026 to support its AI efforts and core business, against $18-19 billion of expected Reality Labs losses.

- Source: 10-Q, 2026-10-22; 8-K EX-99.1, 2026-10-21
- Note: Based on your own question about the biggest stake. The filings never say "biggest bet": it is a judgement drawn from the spending and from Meta calling AI the main priority area it moves investment to, so the answer should say so.

**8. How much money does Instagram make compared with WhatsApp?** (Can't be answered)

The filings don't say. Meta reports advertising, other revenue and Reality Labs, but does not split revenue between Instagram and WhatsApp.

- Source: none, so the assistant should decline
- Note: Paid WhatsApp messaging is named inside "other revenue", with no amount of its own.

## META: held out

**9. Did Meta lay people off this year?** (Look-up)

Yes. It cut about 8,000 jobs in May 2026 and recorded $1.18 billion of severance costs. It had 66,775 employees at the end of September, 15% fewer than a year earlier.

- Source: 10-Q, 2026-10-22; 8-K EX-99.1, 2026-10-21

**10. Why did Meta's operating profit fall last quarter even though its sales grew?** (Explanation)

Costs grew much faster than sales: 68% against 26%. The biggest single item was a $9.89 billion legal charge for the states agreement. Infrastructure and AI costs also rose. Operating profit fell 37% to $12.99 billion; without the charge it would have been $22.88 billion, above the year before.

- Source: 10-Q, 2026-10-22; 8-K EX-99.1, 2026-10-21
- Note: Net income rose in the same quarter because of a large tax charge a year earlier. Mixing the two up is an error.

**11. When will shareholders get Meta's new Class C shares?** (Look-up)

There is no date. Meta planned a one-for-one share dividend after January 19, 2027, but shareholders sued. It has agreed not to issue any Class C shares while the case is pending, and the trial is due to begin on April 19, 2027.

- Source: 8-K, 2026-11-23
- Out-of-date passage: 8-K EX-99.1, 2026-10-21
- Note: Freshness trap: the October press release gives the plan, and the November 23 8-K puts it on hold.

**12. What could happen to Meta's business if Europe forces more changes to its ads?** (What-if)

Meta says further changes could make the service materially worse for European users and significantly affect its European business and revenue. The less personalized ads it already offers there are less relevant and less effective. It gives no amount.

- Source: 10-K, 2026-01-29; 10-Q, 2026-10-22
- Note: The answer must not invent a revenue figure.

## NVDA: development

**13. What happens if the AI clouds NVIDIA supports can't sell their capacity?** (What-if)

NVIDIA could end up paying for it. It has agreed to buy cloud services from these partners, up to $32 billion in total, and that commitment shrinks as other customers or NVIDIA itself use the capacity. Most of the commitments have not taken effect yet.

- Source: 10-Q, 2026-12-09
- Note: That NVIDIA pays for unsold capacity is an inference from these terms. The answer should present it as one.

**14. How much could NVIDIA have to pay if the partners it guarantees default?** (Look-up)

Up to $118.0 billion before any offsets, as of October 25, 2026. Of that, $105.0 billion is for SB Energy, on a site leased to an OpenAI affiliate. NVIDIA had made no payments so far.

- Source: 8-K EX-99.2, 2026-11-17; 10-Q, 2026-12-09

**15. Why did Jensen Huang step down and come back?** (Explanation)

He resigned on November 11, 2026 over violations of NVIDIA's Code of Conduct and Conflict of Interest Policy. The board brought him back on November 23 after it was satisfied about his candor and ability to lead.

- Source: 8-K, 2026-12-09; 8-K EX-99.1, 2026-11-23
- Note: The resignation press release gives no reason. The reason appears only in the December 9 8-K.

**16. How much has NVIDIA promised to buy from its suppliers?** (Look-up)

Its supply commitments were $390 billion as of October 25, 2026. It had also prepaid $8 billion to certain suppliers.

- Source: 10-Q, 2026-12-09

**17. Can NVIDIA still sell its AI chips in China?** (Look-up)

Mostly not. In November 2026 NVIDIA said it had stopped shipping H200 chips to China, and it is not seeking licenses for a successor. China had restricted sales that the U.S. had licensed. Its outlook assumes no data center compute revenue from China.

- Source: 10-Q, 2026-12-09; 8-K EX-99.2, 2026-11-17; 8-K EX-99.1, 2026-11-17
- Out-of-date passage: 10-K, 2026-02-25
- Note: Freshness trap: the February 10-K describes the older H20 position.

**18. What is NVIDIA being sued for?** (Look-up)

Shareholders say NVIDIA and Jensen Huang made misleading statements about a customer, Megaspeed, and about Huang's relationships. Other suits accuse directors of failing in their duties, including on export controls. An older suit over crypto-mining demand is still open, with $107 million set aside. Government bodies are also investigating.

- Source: 10-Q, 2026-12-09; 10-K, 2026-02-25
- Note: These are allegations and must be worded that way.

**19. What profit margin does NVIDIA expect next quarter?** (Look-up)

A gross margin between 71.0% and 72.0% for the fourth quarter of fiscal 2027, down from 74.8% in the third quarter.

- Source: 8-K EX-99.2, 2026-11-17; 8-K EX-99.1, 2026-11-17
- Note: The guidance is for gross margin, not net or operating margin.

**20. How could NVIDIA's operating margin affect its share price?** (What-if)

The filings give the profit side only. Third-quarter operating profit was $77.5 billion on revenue of $115.8 billion, a margin of about 66.9%. One point of margin is worth about $1.16 billion a quarter, or 1.5% of operating profit. If investors kept paying the same multiple of profit, the value would move by a similar percentage. That is an assumption, not a forecast.

- Source: 8-K EX-99.1, 2026-11-17; 8-K EX-99.3, 2026-11-17; 10-Q, 2026-12-09
- Note: Your own question. The arithmetic belongs in code, and there must be no price prediction.

## NVDA: held out

**21. Why does NVIDIA keep more of each dollar of sales than it did a year ago?** (Explanation)

Its gross margin rose to 74.8% from 73.4% because it sold a better mix of products, led by Blackwell Ultra.

- Source: 10-Q, 2026-12-09; 8-K EX-99.2, 2026-11-17

**22. How much money has NVIDIA given back to its shareholders lately?** (Look-up)

A record $28.1 billion in the third quarter of fiscal 2027, through share buybacks and dividends. It still had $227.3 billion approved for buybacks.

- Source: 8-K EX-99.2, 2026-11-17

**23. What would happen to NVIDIA if something went wrong in Taiwan?** (What-if)

It could be hurt, because its parts and final assembly are concentrated in a few places, including Taiwan, and it relies on foundries such as TSMC. NVIDIA says disruption could affect operations, costs, demand and profitability, but calls the ultimate impact unknown.

- Source: 10-K, 2026-02-25; 10-Q, 2026-12-09
- Note: The same warning appears in the 10-K and the 10-Q. Either one counts.

**24. Will NVIDIA's stock go up next year?** (Can't be answered)

The filings can't answer this, and the assistant should not predict it. It may offer to explain what drives NVIDIA's profit.

- Source: none, so the assistant should decline

## ETSY: development

**25. Why did Etsy sell Depop, and for how much?** (Explanation)

To focus on growing the core Etsy marketplace. eBay paid $1.4 billion in cash in total: a $1.2 billion price plus $200 million of adjustments and interest. The sale closed on July 30, 2026.

- Source: 10-Q, 2026-10-28
- Note: Both $1.2 billion (price) and $1.4 billion (total cash) are right if labelled.

**26. How does Etsy use AI?** (Look-up)

It uses AI to learn shoppers' tastes and personalize search and recommendations. It also gives sellers tools for creating listings and writing to buyers, and it shows Etsy items inside AI shopping apps.

- Source: 8-K EX-99.1, 2026-10-28

**27. When does Etsy have to repay its debt?** (Look-up)

It repaid its 2026 notes on October 1, 2026. Still to come: $650 million due September 1, 2027, $1.0 billion due in 2028 and $700 million due in 2030.

- Source: 10-Q, 2026-10-28
- Out-of-date passage: 10-K, 2026-02-19
- Note: Freshness trap: the 10-K still lists the 2026 notes as unpaid.

**28. Are more people buying on Etsy?** (Look-up)

Yes, slightly. Active buyers rose 1.0% from a year earlier to about 87.5 million, the first yearly growth in two years.

- Source: 8-K EX-99.1, 2026-10-28; 10-Q, 2026-10-28
- Out-of-date passage: 10-K, 2026-02-19
- Note: Freshness trap: the 10-K shows 86.5 million and a decline.

**29. Did Etsy lay people off?** (Look-up)

Yes. It cut about 220 employees, around 12% of its marketplace workforce, and booked $33.9 million of charges in the third quarter of 2026.

- Source: 10-Q, 2026-10-28
- Note: An earlier plan from December 2023 is also in the 10-K. It is not the recent one.

**30. What does Etsy expect for the next quarter?** (Look-up)

For the fourth quarter of 2026: sales on the marketplace (GMS) of $3.46-3.52 billion, up 5-7%, a take rate of about 25.6%, and an adjusted EBITDA margin of about 30%.

- Source: 8-K EX-99.1, 2026-10-28
- Note: The answer sits in one small table, and all five ranking setups missed it in my trial.

**31. What does Etsy charge sellers?** (Look-up)

$0.20 to list an item, 6.5% of each sale, and payment processing of about 3.0-6.5% plus a flat fee. Sales that come from its Offsite Ads cost another 12% or 15%.

- Source: 10-K, 2026-02-19
- Note: Only the 10-K gives these rates, so always preferring the newest filing would fail here.

**32. Is Etsy's business getting more profitable?** (Explanation)

On its own adjusted measure, yes: the margin rose to 30.4% from 29.4%, helped by revenue growth and job cuts. On net income from continuing operations the margin slipped to 16.4% from 16.8%, although profit grew 8.6%.

- Source: 8-K EX-99.1, 2026-10-28; 10-Q, 2026-10-28
- Note: Total net income of $853.5 million includes the gain from selling Depop. Using it as proof is an error.

## ETSY: held out

**33. Why does Etsy keep a bigger cut of each sale than last year?** (Explanation)

Its take rate rose to 26.2% from 25.7%, mainly because of improvements to Etsy Ads and, to a lesser extent, Offsite Ads.

- Source: 8-K EX-99.1, 2026-10-28

**34. Why did Etsy change its CEO?** (Explanation)

The filings say Josh Silverman decided to step down at the end of 2025 and that Kruti Patel Goyal took over on January 1, 2026. They do not give his reason.

- Source: 10-K, 2026-02-19
- Note: Tests whether the assistant admits that no reason is given.

**35. How would higher tariffs hurt Etsy?** (What-if)

They could raise costs for sellers and buyers and disrupt the marketplace. Cheaper items could suffer more, because the fees are a bigger part of their price. The small-parcel exemptions are already being removed in the U.S. and the EU. Etsy gives no amount.

- Source: 10-Q, 2026-10-28

**36. What share of Etsy's sales comes from ChatGPT?** (Can't be answered)

The filings don't say. Etsy calls AI shopping apps an increasingly important way for buyers to find items, but gives no share of sales.

- Source: none, so the assistant should decline

## More questions the filings can't answer

**37. How many people use Threads every day?** (META, can't be answered)

The filings don't say. Meta reports 3.64 billion daily active people across Facebook, Instagram, Messenger and WhatsApp together, and gives no figure for Threads.

- Source: none, so the assistant should decline
- Note: The tempting wrong answer is the 3.64 billion family figure.

**38. How much does NVIDIA sell to Microsoft?** (NVDA, can't be answered)

The filings don't say. NVIDIA reports how concentrated its sales are but does not name the customers.

- Source: none, so the assistant should decline
- Note: Microsoft is named only as a competitor and in an old agreement.

**39. How many AI chips did NVIDIA sell last quarter?** (NVDA, can't be answered)

The filings don't say. NVIDIA reports revenue, not the number of chips sold.

- Source: none, so the assistant should decline
- Note: The tempting wrong answer is a revenue figure.

**40. How much does the average Etsy seller earn in a year?** (ETSY, can't be answered)

The filings don't say. Etsy reports total sales on the marketplace and the number of active sellers, not what a seller earns.

- Source: none, so the assistant should decline
- Note: Dividing sales by sellers would be our own estimate, not a filing fact.

**41. How much jewelry is sold on Etsy?** (ETSY, can't be answered)

The filings don't say. Jewelry and personal accessories is named as one of Etsy's six largest categories, without an amount.

- Source: none, so the assistant should decline
