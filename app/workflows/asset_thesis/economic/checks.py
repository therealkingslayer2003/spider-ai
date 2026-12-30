"""Checks on what the model wrote, and the repair when a check fails.

A fact must cite references that exist, and every percentage and dollar amount in
it must be printed there. A reading may use the numbers of the facts its own item
cites, so a true number cannot be pinned on the wrong thing; its direction words
must agree with those facts, and it may not size an amount the filing says cannot
be estimated. A number keeps the period of the sentence it comes from, a date must
be one the sources give, and a quarter already reported is not told as a forecast.
One retry lists the problems; after it, only the sentences that still fail are
removed, and a fact with nothing left is dropped.
"""

import re
from collections.abc import Iterable

from app.domain.schemas.economic_thesis import Fact
from app.grounding.numeric_check import (
    allowed_percentages,
    percentages,
    unsupported_dollars,
    unsupported_percentages,
)
from app.workflows.asset_thesis.claim_text import is_speculation
from app.workflows.asset_thesis.economic.references import ReferenceBook

_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
_REF = re.compile(r"\s*[\[(]\s*[EFMW]\d+(?:\s*[,;]\s*[EFMW]\d+)*\s*[\])]")
_BARE = re.compile(r"\b[EFW]\d{1,3}\b")
_LEAD_IN = re.compile(
    r"(^|[.;!?]\s+|,\s*(?:while|and|but)\s+)(?:as\s+)?[EFW]\d{1,3}"
    r"(?:\s*(?:,|and)\s*[EFW]\d{1,3})*\s+(?:shows|records|reports|highlights|"
    r"notes|says|states|gives|lists)\s+(?:that\s+)?",
    re.IGNORECASE,
)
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


# A model fills an empty field with the word.
_EMPTY = {"null", "none", "n/a", "na", "not stated", "not given", "-"}
_SLOWER = re.compile(r"\b(?:slow(?:s|ed|ing|er|down)?|decelerat\w*)\b", re.I)
_FASTER = re.compile(r"\b(?:faster|speed(?:s|ing)? up|sped up|accelerat\w*)\b", re.I)
_UNESTIMATED = re.compile(
    r"\b(?:cannot|can ?not|unable to|not able to)\s+(?:\w+\s+){0,2}"
    r"(?:estimate|predict|determine)\w*",
    re.I,
)
_SIZED = re.compile(
    r"\b(?:small|minor|modest|immaterial|negligible|large|huge|big|significant)\b",
    re.I,
)


_MONTH_NAMES = "jan feb mar apr may jun jul aug sep oct nov dec".split()
_MONTH = (
    r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
    r"(?:uary|ruary|ch|il|e|y|ust|t|tember|ober|ember)?\.?(?![a-z])"
)
_DAY = re.compile(
    rf"\b{_MONTH}\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?!,?\s*\d{{3}}\b)"
    rf"|\b(\d{{1,2}})\s+{_MONTH}\b|\b20\d\d-(\d\d)-(\d\d)\b",
    re.IGNORECASE,
)
_SPELLED = {"three": 3, "six": 6, "nine": 9, "twelve": 12}
_PERIOD = re.compile(
    r"\bQ([1-4]) FY(\d{4})\b"
    r"|\b(\d{1,2}|three|six|nine|twelve)[- ]months?\b(?: (?:of|in) (?:the )?FY(\d{4}))?"
    r"|\bFY(\d{4})\b",
    re.IGNORECASE,
)
_AMOUNT = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)|(\d[\d,]*(?:\.\d+)?)\s?%")
_FUTURE = re.compile(
    r"\b(?:will|expects|is expected|are expected|projects|projected|targets?|"
    r"aims? to|forecasts)\b",
    re.IGNORECASE,
)
_QUARTER = re.compile(r"\bQ([1-4]) FY(\d{4})\b")

type Quarter = tuple[int, int]


def quarter_of(name: str | None) -> Quarter | None:
    """``(2027, 3)`` for "Q3 FY2027"."""
    found = _QUARTER.search(name or "")
    return (int(found[2]), int(found[1])) if found else None


def clean(text: str) -> str:
    """Reference IDs belong in ``refs``, not in a sentence.

    "F20 shows that revenue rose" keeps "Revenue rose"; an ID left inside a
    sentence after that fails the check.
    """
    text = _LEAD_IN.sub(lambda m: m[1] or "", _REF.sub("", text))
    text = re.sub(r"(^|[.!?]\s+)([a-z])", lambda m: m[1] + m[2].upper(), text)
    text = re.sub(r"\s+([.,;])", r"\1", text).strip()
    return "" if text.lower().strip(" .") in _EMPTY else text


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


def fact_problems(
    name: str, fact: Fact, book: ReferenceBook, latest: Quarter | None = None
) -> list[str]:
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
    source = book.text(fact.refs)
    problems += [f"{name}: {p}" for p in _when(fact.text, source, latest)]
    return problems + _wording(name, fact.text)


def reading_problems(
    name: str,
    text: str,
    source: str,
    latest: Quarter | None = None,
    *,
    dates: bool = True,
) -> list[str]:
    """``source`` is what the reading rests on: the facts its item cites.

    ``dates=False`` leaves dates alone, for a timing that names the results date.
    """
    missing = number_problems(text, source)
    problems = (
        [
            f"{name}: {', '.join(missing)} is not in the facts this item cites; cite "
            "the reference that gives it, or leave the number out"
        ]
        if missing
        else []
    )
    problems += [f"{name}: {p}" for p in _sense(text, source)]
    problems += [f"{name}: {p}" for p in _when(text, source, latest, dates=dates)]
    return problems + _wording(name, text)


def _when(
    text: str, source: str, latest: Quarter | None, *, dates: bool = True
) -> list[str]:
    """Periods, dates, and tense the sources do not bear out, one sentence at a time."""
    problems = []
    known = _days(source) if dates else set()
    for sentence in _SENTENCE.split(clean(text)):
        problems += _period_problems(sentence, source, latest)
        if dates:
            problems += [
                f"{day} is not a date the facts it cites give"
                for day, key in _dated(sentence)
                if key not in known
            ]
        problems += _tense_problems(sentence, latest)
    return problems


def _period_problems(
    sentence: str, source: str, latest: Quarter | None = None
) -> list[str]:
    """A number told for another period than the source sentence that prints it.

    A sentence about a quarter still ahead may hold a past figure up as a bar:
    "will Q4 FY2027 reach the 66.9% of Q3 FY2027?".
    """
    said = _periods(sentence)
    if not said or _ahead(said, latest):
        return []
    lines = [s for block in source.splitlines() for s in _SENTENCE.split(block)]
    problems = []
    for match in _AMOUNT.finditer(sentence):
        core = (match[1] or match[2]).replace(",", "")
        if len(core.replace(".", "")) < 2:
            continue
        pattern = re.compile(rf"(?<![\d.]){re.escape(core)}(?![\d]|\.\d)")
        printed = set()
        for line in lines:
            if pattern.search(line.replace(",", "")):
                printed |= _periods(line)
        if printed and not any(_same_period(a, b) for a in said for b in printed):
            problems.append(
                f"{match[0].strip()} is for {', '.join(sorted(printed))}, not "
                f"{', '.join(sorted(said))}; keep the period of the fact it comes from"
            )
    return problems


def _ahead(periods: set[str], latest: Quarter | None) -> bool:
    quarters = [quarter_of(p) for p in periods]
    return latest is not None and all(q is not None and q > latest for q in quarters)


def _periods(text: str) -> set[str]:
    found = set()
    for m in _PERIOD.finditer(text):
        if m[1]:
            found.add(f"Q{m[1]} FY{m[2]}")
        elif m[3]:
            months = _SPELLED.get(m[3].lower()) or int(m[3])
            found.add(f"{months} months of FY{m[4]}" if m[4] else f"{months} months")
        else:
            found.add(f"FY{m[5]}")
    return found


def _same_period(a: str, b: str) -> bool:
    """ "9 months" fits "9 months of FY2026"; "FY2026" does not fit "Q3 FY2026"."""
    if a == b:
        return True
    return "months" in a and "months" in b and (a.startswith(b) or b.startswith(a))


def _dated(text: str) -> list[tuple[str, tuple[int, int]]]:
    found = []
    for m in _DAY.finditer(text):
        if m[1]:
            month, day = m[1], m[2]
        elif m[3]:
            day, month = m[3], m[4]
        else:
            found.append((m[0], (int(m[5]), int(m[6]))))
            continue
        number = _MONTH_NAMES.index(month[:3].lower()) + 1
        if 1 <= int(day) <= 31:
            found.append((m[0], (number, int(day))))
    return found


def _days(source: str) -> set[tuple[int, int]]:
    return {key for _, key in _dated(source)}


def _tense_problems(sentence: str, latest: Quarter | None) -> list[str]:
    """A reported quarter told as a forecast: "Q3 FY2027 is projected at ..."."""
    if latest is None or not _FUTURE.search(sentence):
        return []
    quarters = {(int(y), int(q)) for q, y in _QUARTER.findall(sentence)}
    if not quarters or max(quarters) > latest:
        return []
    names = ", ".join(f"Q{q} FY{y}" for y, q in sorted(quarters))
    return [
        f"{names} is already reported; give its result in the past tense, or name "
        "the period still ahead"
    ]


def _sense(text: str, source: str) -> list[str]:
    """Direction and size words the cited facts contradict."""
    problems = []
    if _SLOWER.search(text) and _FASTER.search(source) and not _SLOWER.search(source):
        problems.append("the facts it cites say faster, not slower")
    if _FASTER.search(text) and _SLOWER.search(source) and not _FASTER.search(source):
        problems.append("the facts it cites say slower, not faster")
    if _UNESTIMATED.search(source) and _SIZED.search(text):
        problems.append(
            "the filing says the amount cannot be estimated, so do not call it "
            "small or large"
        )
    return problems


def _wording(name: str, text: str) -> list[str]:
    problems = []
    if _BARE.search(clean(text)):
        problems.append(f"{name}: write what it is, not its ID")
    if _ADVICE.search(text):
        problems.append(f"{name}: no share price or valuation")
    return problems


def repaired_fact(
    fact: Fact, book: ReferenceBook, latest: Quarter | None = None
) -> Fact | None:
    """Keep the sentences whose numbers the cited references state."""
    refs = list(dict.fromkeys(r for r in fact.refs if book.get(r) is not None))
    text = repaired_reading(fact.text, book.text(refs), latest)
    return Fact(text=text, refs=refs) if refs and text else None


def repaired_reading(
    text: str, source: str, latest: Quarter | None = None, *, dates: bool = True
) -> str | None:
    kept = [
        sentence
        for sentence in _SENTENCE.split(clean(text))
        if sentence
        and not number_problems(sentence, source)
        and not _sense(sentence, source)
        and not _when(sentence, source, latest, dates=dates)
        and not _BARE.search(sentence)
        and not _ADVICE.search(sentence)
    ]
    return " ".join(kept) or None


def listed(rows: Iterable[tuple[str, str]]) -> str:
    return "\n".join(f"- {key}: {text}" for key, text in rows)
