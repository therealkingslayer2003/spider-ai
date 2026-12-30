"""Name the passage that prints a figure when the model cited another one.

A model often writes a right figure and cites the passage beside it. Deleting the fact
loses a right answer, and asking again costs a call and often repeats the slip. So code
adds the passage itself, under two conditions, because "5%" stands in many passages:

- a line of the added passage prints the figure and speaks of the same thing;
- no cited passage gives a figure of that kind for it. Where one does, the model more
  likely copied it wrongly, and the figure elsewhere is another year's or segment's.
"""

import re
from collections.abc import Iterable, Mapping, Sequence

from app.workflows.sec_analyst.checks import amounts, unsupported_figures

_WORD = re.compile(r"[a-z]{3,}")
# Words that say when or how far, not what.
_NOT_A_SUBJECT = frozenset(
    "and the for from with per net total other was were are its this that which than "
    "compared versus year years quarter month months ended ending fiscal period "
    "increase increased decrease decreased rose fell grew grow growth higher lower "
    "down change changed million billion thousand percent approximately about january "
    "february march april may june july august september october november december "
    "three six nine twelve company".split()
)
_ENOUGH_WORDS = 3
_SENTENCE = re.compile(r"\n|(?<=[a-z)%][.;])\s+")
_PERCENT = re.compile(r"\d\s?\)?\s?(?:%|percent\b)")
_YEAR = re.compile(r"(?:19|20)\d{2}")


def with_right_sources(
    text: str, refs: Sequence[str], passages: Mapping[str, str], limit: int
) -> list[str]:
    """``refs`` with the passages that print the missing figures, or as they were."""
    found = [ref for ref in refs if ref in passages]
    # Without one right passage the model may have made the fact up.
    while found and (
        missing := unsupported_figures(text, [passages[ref] for ref in found])
    ):
        if len(found) == limit:
            return list(refs)
        cited = [line for ref in found for line in _lines(passages[ref])]
        fits = {
            ref: _fit(text, missing, source, cited)
            for ref, source in passages.items()
            if ref not in found
        }
        best = max(fits, key=lambda ref: fits[ref], default=None)
        if best is None or not fits[best][0]:
            return list(refs)
        found.append(best)
    return found or list(refs)


def _fit(
    text: str, missing: Sequence[str], source: str, cited: Sequence[str]
) -> tuple[int, int]:
    """How many missing figures the passage proves, and in how fitting words."""
    absent = set(unsupported_figures(text, [source]))
    proven = words = 0
    for figure in missing:
        if figure in absent:
            continue
        fit = _closest(text, (x for x in _lines(source) if _prints(x, figure)))
        if fit > _closest(text, (x for x in cited if _gives_another(x, figure))):
            proven += 1
            words += fit
    return proven, words


def _lines(source: str) -> list[str]:
    return _SENTENCE.split(source)


def _prints(line: str, figure: str) -> bool:
    return not unsupported_figures(figure, [line])


def _gives_another(line: str, figure: str) -> bool:
    """A figure of the same kind; a year is only when, so it stands against nothing."""
    if _YEAR.fullmatch(figure):
        return False
    if figure.endswith("%"):
        return _PERCENT.search(line) is not None
    return any(not item.year for item in amounts(line))


def _closest(text: str, lines: Iterable[str]) -> int:
    """Words shared with the best line that is about the same thing: three, or half."""
    said = _subject(text)
    best = 0
    for line in lines:
        row = _subject(line)
        shared = len(row & said)
        if shared >= _ENOUGH_WORDS or 2 * shared >= len(row):
            best = max(best, shared)
    return best


def _subject(text: str) -> set[str]:
    return set(_WORD.findall(text.lower())) - _NOT_A_SUBJECT
