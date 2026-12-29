"""Leave out passages that cannot answer anything, and copies of the same passage.

Splitting a filing also yields page headers, statement titles, table introductions and
lists of attached exhibits. They repeat the company's name and the usual headings, so
search ranks them high, and each one takes the place of a passage with content.
Press releases also repeat the same legal paragraphs word for word.
"""

import re
from collections.abc import Sequence

from app.domain.schemas.thesis_rag import FilingEvidenceExcerpt

PASSAGE_FILTER_VERSION = "content-v1"
_BOILERPLATE = re.compile(
    r"^\W*Field:.*$"
    r"|\bTable of Contents\b"
    r"|\b\d{4} Form (?:10-[KQ]|8-K)(?:/A)? \| \d+"
    r"|(?:See |The )?(?:accompanying )?notes (?:to (?:the )?|are )[^.|]{0,60}"
    r"financial statements\b\.?"
    r"|\(Exact name of registrant[^)]*\)"
    r"|^.*/s/.*$",
    re.IGNORECASE | re.MULTILINE,
)
_FIGURE = re.compile(r"\|\s*[$€£(+-]*\s*\(?\d|[$€£]\s?\d|\d\s?%|\d,\d{3}\b")
_INTRODUCTION = re.compile(
    r"\b(?:following|follows|below|sets? forth|presents?|shows?|summarizes?)\b.*:$",
    re.IGNORECASE,
)
_LOWER_WORD = re.compile(r"(?<![\w'’-])[a-z]{2,}")
_SENTENCE = re.compile(r"(?<![\w'’-])[a-z]{2,}[^.|]*[\w%)”\"]\.(?:\s|$)")
_EXHIBIT_ROW = re.compile(r"\W*\(?\d{1,3}(?:\.\d+|\([a-z0-9]+\))+[*+†#^\s]*\|")
_PAGE_NUMBER = re.compile(r"(?:^|\n)\s*\d{1,3}\s*(?=\n|$)")
_NUMBER = re.compile(r"\d[\d,.]*")
_MIN_WORDS = 7
_MAX_INTRODUCTION_WORDS = 40
_SAME_SHARE = 0.8
_RUN = 5


def title_text(text: str) -> str:
    """What a header says beyond page numbers and running titles, or nothing."""
    body = " ".join(_BOILERPLATE.sub(" ", text).split())
    return body if re.search(r"[A-Za-z]{3}", body) else ""


def says_nothing(text: str) -> bool:
    """A header, a title or "the following table shows:": no statement, no figure."""
    body = " ".join(_BOILERPLATE.sub(" ", text).split())
    if _FIGURE.search(body):
        return False
    if _SENTENCE.search(body):
        return False
    if _INTRODUCTION.search(body) and len(body.split()) <= _MAX_INTRODUCTION_WORDS:
        return True
    return len(_LOWER_WORD.findall(body)) < _MIN_WORDS


def lists_exhibits(text: str) -> bool:
    """Mostly rows such as "10.6 | Supply Agreement, dated ...": names of documents."""
    lines = [line for line in text.splitlines() if line.strip()]
    rows = sum(bool(_EXHIBIT_ROW.match(line)) for line in lines)
    return rows >= 2 and rows * 2 >= len(lines)


def _runs(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", text.lower())
    return {tuple(words[i : i + _RUN]) for i in range(max(1, len(words) - _RUN + 1))}


def with_content(
    excerpts: Sequence[FilingEvidenceExcerpt],
) -> list[FilingEvidenceExcerpt]:
    return [
        item
        for item in excerpts
        if not says_nothing(item.text) and not lists_exhibits(item.text)
    ]


def without_copies(
    excerpts: Sequence[FilingEvidenceExcerpt],
) -> list[FilingEvidenceExcerpt]:
    """Keep the first of passages that are nearly word for word the same.

    Their figures must be the same too: next quarter's report repeats a paragraph with
    new amounts, and that is another statement.
    """
    kept: list[FilingEvidenceExcerpt] = []
    seen: list[tuple[set[str], set[tuple[str, ...]]]] = []
    for item in excerpts:
        text = _PAGE_NUMBER.sub("", _BOILERPLATE.sub(" ", item.text))
        figures, runs = set(_NUMBER.findall(text)), _runs(text)
        if any(
            figures == other_figures
            and len(runs & other) >= _SAME_SHARE * len(runs | other)
            for other_figures, other in seen
        ):
            continue
        kept.append(item)
        seen.append((figures, runs))
    return kept
