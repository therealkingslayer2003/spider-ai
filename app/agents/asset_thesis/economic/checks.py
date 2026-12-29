"""Checks on what the model wrote, and the repair when a check fails.

A fact must cite references that exist, and every percentage and dollar amount in
it must be printed there. Our own readings may use any number shown in the same
prompt. One retry lists the problems; after it, only the sentences that still fail
are removed, and a fact with nothing left is dropped.
"""

import re
from collections.abc import Iterable

from app.agents.asset_thesis.claim_text import is_speculation
from app.agents.asset_thesis.economic.references import ReferenceBook
from app.agents.asset_thesis.numeric_check import (
    allowed_percentages,
    percentages,
    unsupported_dollars,
    unsupported_percentages,
)
from app.domain.schemas.economic_thesis import Fact

_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
_REF = re.compile(r"\s*[\[(]\s*[EFMW]\d+(?:\s*[,;]\s*[EFMW]\d+)*\s*[\])]")
_BARE = re.compile(r"\b[EFW]\d{1,3}\b")
# Filing tables put the currency sign in its own cell: "$ | 5,568".
_SPLIT_DOLLAR = re.compile(r"\$\s*\|\s*(?=\d)")
# A right in a contract is a fact: "Intel may elect to pay in shares".
_OPTION = re.compile(r"\bmay (?=elect|choose|terminate|extend|be required)")
_SIGNED = re.compile(r"(?<![\w.)])([+-]\d+(?:\.\d+)?)%")
_ADVICE = re.compile(
    r"\b(?:undervalued|overvalued|fair value|buy the stock|price target|"
    r"share price (?:will|could|should))\b",
    re.IGNORECASE,
)


def clean(text: str) -> str:
    """Reference IDs belong in ``refs``, not in a sentence."""
    return re.sub(r"\s+([.,;])", r"\1", _REF.sub("", text)).strip()


def number_problems(text: str, source: str) -> list[str]:
    """Percentages and dollar amounts in ``text`` that ``source`` does not print."""
    source = _SPLIT_DOLLAR.sub("$", source)
    allowed = _printed_percentages(source)
    found = [f"{v:g}%" for v in unsupported_percentages(text, allowed)]
    return found + unsupported_dollars(text, source)


def _printed_percentages(source: str) -> set[float]:
    """Exact and rounded. A signed figure keeps its sign, so a fall is not a rise."""
    unsigned = _SIGNED.sub(" ", source)
    signed = [float(value) for value in _SIGNED.findall(source)]
    plain = percentages(unsigned)
    return allowed_percentages([*signed, *plain], [unsigned])


# Copied from a filing; "US" in capitals is the country.
_FIRST_PERSON = re.compile(r"\b(?:[Ww]e|[Oo]ur|[Oo]urs|us)\b")


def fact_problems(name: str, fact: Fact, book: ReferenceBook) -> list[str]:
    unknown = [r for r in fact.refs if book.get(r) is None]
    problems = [f"{name}: {r} does not exist" for r in unknown]
    if not fact.refs:
        problems.append(f"{name}: no refs")
    missing = number_problems(fact.text, book.text(fact.refs))
    if missing:
        problems.append(
            f"{name}: {', '.join(missing)} is not stated in {', '.join(fact.refs)}"
        )
    if is_speculation(_OPTION.sub("can ", fact.text)):
        problems.append(f"{name}: a fact cannot say what could or may happen")
    if _FIRST_PERSON.search(fact.text):
        problems.append(f'{name}: write about the company, not as "we" or "our"')
    return problems + _wording(name, fact.text)


def reading_problems(name: str, text: str, shown: str) -> list[str]:
    missing = number_problems(text, shown)
    problems = (
        [f"{name}: {', '.join(missing)} appears nowhere in the material"]
        if missing
        else []
    )
    return problems + _wording(name, text)


def _wording(name: str, text: str) -> list[str]:
    problems = []
    if _BARE.search(clean(text)):
        problems.append(f"{name}: write what it is, not its ID")
    if _ADVICE.search(text):
        problems.append(f"{name}: no share price or valuation")
    return problems


def repaired_fact(fact: Fact, book: ReferenceBook) -> Fact | None:
    """Keep the sentences whose numbers the cited references state."""
    refs = list(dict.fromkeys(r for r in fact.refs if book.get(r) is not None))
    text = repaired_reading(fact.text, book.text(refs))
    return Fact(text=text, refs=refs) if refs and text else None


def repaired_reading(text: str, source: str) -> str | None:
    kept = [
        sentence
        for sentence in _SENTENCE.split(clean(text))
        if not number_problems(sentence, source)
        and not _BARE.search(sentence)
        and not _ADVICE.search(sentence)
    ]
    return " ".join(kept) or None


def listed(rows: Iterable[tuple[str, str]]) -> str:
    return "\n".join(f"- {key}: {text}" for key, text in rows)
