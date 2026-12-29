"""Prompt that rewords an investor's question in the language of SEC filings."""

from collections.abc import Sequence
from datetime import date

from app.domain.schemas.thesis_rag import FilingDocument

REWORD_PROMPT_VERSION = "sec-reword-v2"

# Examples come from other industries, several of them, so a small model learns the
# pattern and has no single example to copy.
_REWORD = """\
You help search a company's SEC filings. An investor asks a question in everyday
words; the filings use accounting, legal and business terms. Write {count} short search
phrases that would match the passage holding the answer.

Rules:
- Write statements or terms as the company prints them in its filing, never questions.
- Do not answer the question, and do not guess any figure, name or event.
- Use the formal term for the thing asked. Each phrase uses a different term for it.
- The company is the seller: what its customers pay is its price or revenue, not its
  own expense.
- Name a period only if the question does, using the dates below.
- At most 12 words each. Leave out the company name.

Examples from other industries:
Airline, "Are the planes getting fuller?"
- passenger load factor increased compared to the prior year
- revenue passenger miles and available seat miles
- demand and capacity outlook
Hotel chain, "Are rooms getting pricier for guests?"
- average daily rate increased
- revenue per available room growth
- room pricing and occupancy trends
Bank, "Are people failing to pay back their loans?"
- net charge-offs and delinquency rates
- provision for credit losses increased
- nonperforming loans and allowance for credit losses

Now the real question.
Company: {asset}
Today: {today}
Filings searched:
{filings}

Question: {question}"""


_REWORD_JUDGEMENT = """\
You help search a company's SEC filings. An investor asks for an opinion, such as what
is best, worst or most important. No passage holds the answer, so find the candidates:
write {count} short search phrases, each for a different part of the business that a
careful analyst of this company would weigh.

Rules:
- Name the thing itself, as this company's filings would: a product, a plan, a group of
  customers, a cost, a debt, a law. Never general words such as "risks", "performance"
  or "growth" alone.
- Do not guess any figure or event.
- For a danger or weakness look for what could hurt it, for a plan or strength what it
  invests in or earns most from, for "is it ..." look for both sides.
- At most 12 words each. Leave out the company name.

Company: {asset}
Today: {today}
Filings searched:
{filings}

Question: {question}"""

QUESTION_KIND_VERSION = "sec-question-kind-v2"

# Eight kinds rather than yes or no: asked only "is this an opinion?", small models see
# opinions everywhere. A forecast is its own kind, so that no question about the share
# price is weighed like an opinion. The examples are about a hotel chain, not a listed
# company.
_KIND = """\
What kind of answer does an investor's question about a company need?
amount: a number, or a ranking by a number
date: when something happens
reason: why something happened
consequence: what happens if something else happens
event: whether or how the company does or did something
change: whether something went up or down
forecast: whether something will or could happen later
opinion: two people reading the same filings could answer it differently, because it \
asks what is best, worst, most important or good

"How many hotels did it open?" -> amount
"What is the best thing about this chain?" -> opinion
"Why did costs rise?" -> reason
"Is it well run?" -> opinion
"What happens if fuel prices rise?" -> consequence
"What is its largest region?" -> amount
"Will room prices rise next year?" -> forecast
"What is its boldest plan?" -> opinion
"Are more guests coming?" -> change
"When does its loan end?" -> date
"Should owners be nervous?" -> opinion
"Did it close any hotels?" -> event
"Is it making a profit?" -> amount
"What is its best-selling room type?" -> amount
"Could it be sold to a rival?" -> forecast
"What is it most exposed to?" -> opinion
"How does it use robots?" -> event
"Which hotels earn the most?" -> amount
"Is it a solid business?" -> opinion

"{question}" ->"""


# Asked only about a forecast. The product does not predict share prices, but "will it
# buy back shares?" or "could it be fined?" may be answered from what the filings say.
# Again kinds to choose from: asked "is it about the share price?", the model said yes
# to nearly everything or missed plain cases.
_FORECAST_SUBJECT = """\
What is an investor's question about the future of a company about?
sales: sales, prices or customers
money: profit, cash or debt
deal: buying, selling or merging a business
law: courts and rules
product: a product or a plan
payout: dividends, buybacks or new shares
stock_price: what the stock will be worth, or what someone gains or loses by owning it

"Will room prices rise next year?" -> sales
"Will the shares recover?" -> stock_price
"Will it split its shares?" -> payout
"Will I make money with this hotel chain?" -> stock_price
"Could it be sold to a rival?" -> deal
"Is the stock about to fall?" -> stock_price
"Will it buy back shares?" -> payout
"Can it repay its loans?" -> money
"How high can it go?" -> stock_price
"Will it open hotels in Asia?" -> product
"Could it be fined?" -> law

"{question}" ->"""


def build_forecast_subject_prompt(question: str) -> str:
    return _FORECAST_SUBJECT.format(question=question)


def build_kind_prompt(question: str) -> str:
    return _KIND.format(question=question)


def build_reword_prompt(
    *,
    question: str,
    asset: str,
    today: date,
    documents: Sequence[FilingDocument],
    count: int,
    judgement: bool = False,
) -> str:
    filings = {
        (
            document.published_at.date(),
            document.form,
            # An 8-K's "period" is the day of the event, not a reporting period.
            None if document.form.startswith("8-K") else document.report_period_end,
        )
        for document in documents
        if document.exhibit_type is None
    }
    lines = [
        f"- {form} filed {published}" + (f", period ended {period}" if period else "")
        for published, form, period in sorted(filings, key=str, reverse=True)
    ]
    return (_REWORD_JUDGEMENT if judgement else _REWORD).format(
        count=count,
        asset=asset,
        today=today,
        filings="\n".join(lines),
        question=question,
    )
