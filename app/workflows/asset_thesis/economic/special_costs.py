"""Special costs the results letter names but the SEC's data does not tag.

A company may book a settlement inside its running costs, where no tag shows it;
the letter then says what profit would have been without it. Read as a trend, such
a quarter looks like a business getting worse. A model copies the amount, code
checks that the letter prints it and does the arithmetic.
"""

import re
from dataclasses import dataclass
from datetime import date

from pydantic import BaseModel, Field

from app.domain.schemas.asset_thesis import ThesisEvidence
from app.domain.schemas.economic_thesis import Text
from app.workflows.asset_thesis.economic.printed import SCALE, Scale, printed_amount
from app.workflows.asset_thesis.economic.references import ReferenceBook

# Every year has these, so a profit without them is not the ongoing profit.
_RECURRING = re.compile(
    r"\b(?:stock|share)[- ]based\b|\bstock compensation\b|\bamorti[sz]ation\b|"
    r"\bdepreciation\b|\btax(?:es)?\b|\binterest\b",
    re.IGNORECASE,
)


class SpecialCostDraft(BaseModel):
    name: Text
    value: float
    scale: Scale
    ref: Text


class SpecialCostsDraft(BaseModel):
    costs: list[SpecialCostDraft] = Field(max_length=5)


@dataclass(frozen=True)
class SpecialCost:
    """One cost inside the operating profit of the quarter ending on ``end``."""

    name: str
    amount: float
    end: date
    evidence: ThesisEvidence


def special_cost_problems(draft: SpecialCostsDraft, book: ReferenceBook) -> list[str]:
    return [p for row in draft.costs if (p := _problem(row, book))]


def special_costs(
    draft: SpecialCostsDraft, end: date, book: ReferenceBook
) -> list[SpecialCost]:
    """The printed ones, each amount once: a letter repeats it in its tables."""
    found: dict[float, SpecialCost] = {}
    for row in draft.costs:
        if _problem(row, book):
            continue
        amount = row.value * SCALE[row.scale]
        found.setdefault(
            amount, SpecialCost(row.name, amount, end, book.sources([row.ref])[0])
        )
    return list(found.values())


def _problem(row: SpecialCostDraft, book: ReferenceBook) -> str | None:
    if _RECURRING.search(row.name):
        return f"'{row.name}' comes back every year; it is not a special cost"
    if row.value <= 0:
        return f"'{row.name}': give the cost as a positive number"
    if not printed_amount(row.value, row.scale, row.ref, book):
        return f"'{row.name}': {row.value:g} is not printed in {row.ref}"
    return None
