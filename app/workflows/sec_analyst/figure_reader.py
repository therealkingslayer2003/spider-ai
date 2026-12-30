"""Read each cited passage once more: is the figure what the sentence says it is?

``checks.py`` and ``table_check.py`` compare digits, row names and dates. They cannot
see that "$1.9 billion were owed by one customer" gives the total of all customers to
one of them: every digit is printed in the cited passage. Meaning takes a model.

The writer sees twenty passages and has a whole answer to compose. This reader gets one
sentence and only the passages it cites, and has to say what the figure is before it
compares. It writes nothing the reader of the answer sees.
"""

import logging
import re
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, Field

from app.grounding.numeric_check import percentages
from app.llm.base import BaseChatModelClient
from app.llm.tracing import llm_stage
from app.workflows.sec_analyst.checks import amounts
from app.workflows.sec_analyst.prompts.figures import build_figure_prompt

logger = logging.getLogger(__name__)
# Filings also write sizes in words: "low single digits", "mid-teens".
_SIZE_IN_WORDS = re.compile(
    r"\b(?:single|double|triple)[- ]digits?\b|\b(?:low|mid|high)[- ]teens?\b",
    re.IGNORECASE,
)


class FigureReading(BaseModel):
    # The order matters: what the passage says is settled before the comparison.
    quote: str = Field(description="The words or table row that print the figures")
    figure_is: str = Field(description="Whose figures, what they measure, which period")
    difference: Literal["none", "other_subject", "other_measure", "other_period"]


def has_figures(text: str) -> bool:
    """An amount or a percentage; a date alone can be checked by code."""
    return (
        bool(percentages(text))
        or bool(_SIZE_IN_WORDS.search(text))
        or any(not item.year for item in amounts(text))
    )


class FigureReader:
    def __init__(self, llm: BaseChatModelClient) -> None:
        self._llm = llm

    async def problem(self, sentence: str, passages: Sequence[str]) -> str | None:
        """What the figures really are, or None when the sentence has them right."""
        if not has_figures(sentence):
            return None
        prompt = build_figure_prompt(sentence, "\n\n".join(passages))
        try:
            with llm_stage("sec_figures"):
                reading = await self._llm.generate(
                    prompt, response_schema=FigureReading
                )
        except Exception:
            # An extra check: without it the answer is as good as it was before.
            logger.warning("sec_analyst.figures.failed", exc_info=True)
            return None
        if reading.difference == "none":
            return None
        kind = reading.difference.removeprefix("other_")
        return (
            f"its figures are given to another {kind}. "
            f"In the passage they are: {reading.figure_is.strip()}"
        )
