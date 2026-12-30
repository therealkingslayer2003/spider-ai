"""Whether a passage prints a number a model copied from it."""

import re
from typing import Literal

from app.workflows.asset_thesis.economic.references import ReferenceBook

Scale = Literal["none", "thousand", "million", "billion", "trillion"]
SCALE = {
    "none": 1.0,
    "thousand": 1e3,
    "million": 1e6,
    "billion": 1e9,
    "trillion": 1e12,
}
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_SCALED = re.compile(
    r"(\d[\d,]*(?:\.\d+)?)\s*(thousand|million|billion|trillion)", re.IGNORECASE
)


def printed_amount(
    value: float | None, scale: Scale, ref: str, book: ReferenceBook
) -> bool:
    """Whether the passage prints the amount, in words or in a table."""
    reference = book.get(ref)
    if reference is None:
        return False
    if value is None or in_text(value, scale, reference.text):
        return True
    # A table in thousands prints 2,646,893 for what is $2.647 billion.
    size = abs(value) * SCALE[scale]
    return any(
        abs(size - number * unit) <= 0.001 * size
        for number in _numbers(reference.text)
        if number >= 1000
        for unit in (1e3, 1e6)
    )


def in_text(number: float, scale: Scale, text: str) -> bool:
    size = abs(number) * SCALE[scale]
    if abs(number) in _numbers(text) or size in _in_words(text):
        return True
    # "$61-64 billion" copied as 61000 million: only the 64 stands by its word.
    if scale == "none" or abs(number) < 1000:
        return False
    words = {w for w in SCALE if w != "none" and re.search(rf"\b{w}\b", text, re.I)}
    return any(size == n * SCALE[w] for n in _numbers(text) for w in words)


def _numbers(text: str) -> set[float]:
    return {float(n.replace(",", "")) for n in _NUMBER.findall(text)}


def _in_words(text: str) -> set[float]:
    """ "350 thousand" is 350,000, however the model split it into value and scale."""
    return {
        float(number.replace(",", "")) * SCALE[word.lower()]
        for number, word in _SCALED.findall(text)
    }
