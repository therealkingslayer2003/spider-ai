"""What an analyst looks up at any company before giving an opinion on it.

"What is its biggest danger?" shares no words with "three customers were 36% of
revenue", and a small model that does not know the company can only guess at phrases.
So an opinion question also searches this fixed list. It names no company, industry or
product: which of the things found matter is for the answer model to weigh.
"""

from collections.abc import Sequence

from app.agents.sec_analyst.passage_filter import without_copies
from app.domain.schemas.thesis_rag import FilingEvidenceExcerpt

TOPICS_VERSION = "topics-v1"
# Worded as filings print them, because search compares words and meaning.
FIGURE_TOPICS = (
    "operating income of each segment compared to the prior year",
    "net sales by product and service category",
    "revenue grew or fell year over year, driven by",
    "highlights of the quarter compared to a year ago",
    "customers that represented 10% or more of total revenue",
    "we expect capital expenditures for the full year",
    "we are investing significantly in new products and technologies",
    "purchase commitments and supply obligations",
    "total debt, cash and stockholders' equity",
)
RISK_TOPICS = (
    "we generate a substantial portion of our revenue from",
    "we rely on a limited number of suppliers, manufacturers or partners",
    "the court ordered the company to pay damages or a civil penalty",
    "export controls, tariffs and regulation have harmed our business",
    "competitors could take our customers",
)
OPINION_TOPICS = (*FIGURE_TOPICS, *RISK_TOPICS)


def best_per_topic(
    figures: Sequence[Sequence[FilingEvidenceExcerpt]],
    risks: Sequence[Sequence[FilingEvidenceExcerpt]],
) -> list[FilingEvidenceExcerpt]:
    """Each topic's best passage of the newest report, then its best of the others.

    An older report often words a topic best, but its figures are out of date, so only
    press releases may join the newest report there. For risks older reports count:
    a quarterly report often leaves them to the annual one.
    """
    reports = [
        (item.source.published_at, item.source.accession_number)
        for result in (*figures, *risks)
        for item in result
        if _is_report(item)
    ]
    newest = max(reports)[1] if reports else None
    first, second = [], []
    for result, any_age in (
        *((result, False) for result in figures),
        *((result, True) for result in risks),
    ):
        recent = [x for x in result if x.source.accession_number == newest]
        others = [
            x
            for x in result
            if x.source.accession_number != newest and (any_age or not _is_report(x))
        ]
        first += recent[:1]
        second += others[:1]
    unique = {item.chunk_id: item for item in (*first, *second)}
    return without_copies(list(unique.values()))


def _is_report(item: FilingEvidenceExcerpt) -> bool:
    return item.source.form.startswith(("10-K", "10-Q"))
