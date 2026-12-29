from unittest.mock import AsyncMock
from urllib.parse import unquote

import pytest

from app.agents.asset_thesis.rag.html_parser import SecHtmlFilingParser
from app.agents.sec_analyst.links import PassageLinker, page_pieces, passage_target
from app.domain.schemas.sec_analyst import AnswerFact, SecAnswer
from tests.sec_analyst.test_answer import _bundle
from tests.sec_analyst.test_search import _excerpt

PAGE = b"""<html><body>
<p>The Company sells phones. Risks are described below.</p>
<p>Gross margin rose on product mix and tariff refunds during 2026. It may fall.</p>
<table>
 <tr><td>Total net sales</td><td>$</td><td>416,161</td><td>391,035</td></tr>
 <tr><td>Services</td><td></td><td>109,158</td><td>96,169</td></tr>
</table>
<p>Services</p>
<p>&#8226; Sales of memory products grew by 252% in the year.</p>
<p>The dispute could cost the company about $16 billion in tax and interest if the
IRS wins all of its claims in court.</p>
<p>The dispute could cost the company about $16 billion in tax and interest if the
IRS wins all of its claims in court.</p>
</body></html>"""


async def _parsed():
    excerpt = _excerpt(1, "c1")
    return await SecHtmlFilingParser().parse(excerpt.source.document, PAGE)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("excerpt", "fact", "target"),
    [
        # The sentence that says it, not the first one of the passage.
        (
            "Risks are described below.\nGross margin rose on product mix and tariff "
            "refunds during 2026. It may fall.",
            "Product mix and tariff refunds raised gross margin.",
            "Gross margin rose on product",
        ),
        # A row by its name, or by a number when the name stands elsewhere too.
        (
            "Total net sales | $ | 416,161 | 391,035",
            "Net sales were $416,161 million.",
            "Total net sales",
        ),
        ("Services | 109,158 | 96,169", "Services made $109,158 million.", "109,158"),
        # The mark of a list is not part of its text.
        (
            "\u2022 Sales of memory products grew by 252% in the year.",
            "Memory sales grew 252%.",
            "Sales of memory products grew",
        ),
        # A repeated sentence opens at its first copy.
        (
            "The dispute could cost the company about $16 billion in tax and interest "
            "if the IRS wins all of its claims in court.",
            "It could cost $16 billion.",
            "The dispute could cost the company about $16 billion in tax and interest "
            "if the IRS",
        ),
        # Nothing of the passage can be named.
        ("Services", "Services grew.", None),
        ("Not in this filing at all, says the passage.", "It is not.", None),
    ],
)
async def test_the_link_names_the_place_that_says_the_fact(
    excerpt: str, fact: str, target: str | None
) -> None:
    found = passage_target(excerpt, [fact], page_pieces(await _parsed()))
    assert (unquote(found) if found else None) == target


def test_signs_with_a_meaning_in_links_are_written_out() -> None:
    line = "Long-lived assets, net, were impaired."
    assert passage_target(line, [line], [line.lower()]) == (
        "Long%2Dlived%20assets%2C%20net%2C%20were%20impaired."
    )


def _answer(url: str, excerpt: str) -> SecAnswer:
    return SecAnswer.model_validate(
        {
            "status": "answered",
            "facts": [AnswerFact(text="Memory sales grew 252%.", sources=[1])],
            "reading": None,
            "missing": None,
            "sources": [
                {
                    "number": 1,
                    "form": "10-K",
                    "exhibit": None,
                    "filed": "2026-01-01",
                    "section": None,
                    "url": url,
                    "excerpt": excerpt,
                }
            ],
        }
    )


@pytest.mark.asyncio
async def test_a_source_opens_at_its_passage_or_as_a_whole() -> None:
    excerpt = _excerpt(1, "c1").model_copy(
        update={"text": "Sales of memory products grew by 252% in the year."}
    )
    url = str(excerpt.source.source_url)
    store, metadata = AsyncMock(), AsyncMock()
    metadata.get_document.return_value = excerpt.source.document
    store.read.return_value = PAGE
    linker = PassageLinker(store, metadata, SecHtmlFilingParser())
    answer, bundle = _answer(url, excerpt.text), _bundle(excerpt)

    linked = await linker.link(answer, bundle)
    assert linked.sources[0].url == (
        f"{url}#:~:text=Sales%20of%20memory%20products%20grew"
    )

    metadata.get_document.return_value = None
    assert await linker.link(answer, bundle) == answer
