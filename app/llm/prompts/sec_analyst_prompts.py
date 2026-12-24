"""Prompt that rewords an investor's question in the language of SEC filings."""

from collections.abc import Sequence
from datetime import date

from app.domain.schemas.thesis_rag import FilingDocument

REWORD_PROMPT_VERSION = "sec-reword-v1"

_REWORD = """\
You help search a company's SEC filings. An investor asks a question in everyday
words; the filings use accounting, legal and business terms. Write {count} short search
phrases that would match the passage holding the answer.

Rules:
- Do not answer the question, and do not guess any figure, name or event.
- Word each phrase as the filing itself would, using the formal term for the
  thing asked.
- Make the phrases differ: another formal term, or another part of the filing (results
  discussion, outlook, notes, risk factors, legal proceedings).
- Replace "now", "this year" or "next quarter" with the period it means, using the dates
  below.
- At most 15 words each. Leave out the company name.

Example, for an airline: "Are the planes getting fuller?"
- passenger load factor increased compared to the prior year
- revenue passenger miles and available seat miles
- demand outlook for capacity and load factor

Company: {asset}
Today: {today}
Filings searched:
{filings}

Question: {question}"""


def build_reword_prompt(
    *,
    question: str,
    asset: str,
    today: date,
    documents: Sequence[FilingDocument],
    count: int,
) -> str:
    filings = {
        (document.published_at.date(), document.form, document.report_period_end)
        for document in documents
        if document.exhibit_type is None
    }
    lines = [
        f"- {form} filed {published}" + (f", period ended {period}" if period else "")
        for published, form, period in sorted(filings, key=str, reverse=True)
    ]
    return _REWORD.format(
        count=count,
        asset=asset,
        today=today,
        filings="\n".join(lines),
        question=question,
    )
