"""Clean generated prose: evidence labels and internal names never reach readers.

A model often writes "revenue fell (F3, E2)" and names consensus items by ID.
Labels move from the text into the claim's citations; IDs become plain words.
"""

import re

_LABEL = r"[EFPX]\d{1,3}"
_LABEL_GROUP = re.compile(
    rf"\s*[\[(]\s*(?:see\s+)?{_LABEL}(?:\s*(?:,|;|-|–|and|&)\s*{_LABEL})*\s*[\])]"
)
_LABELS = re.compile(rf"\b{_LABEL}\b")
_ITEM_ID = re.compile(r"\b(revenue|eps)_(current|next)_year\b", re.IGNORECASE)
_INTERNAL = (
    (re.compile(r"\bexposure map\b", re.IGNORECASE), "revenue breakdown"),
    (re.compile(r"\b(?:working )?hypothesis\b", re.IGNORECASE), "main idea"),
)
_NAMES = {"revenue": "revenue", "eps": "EPS"}
_YEARS = {"current": "this year's", "next": "next year's"}


def clean_text(text: str) -> tuple[str, list[str]]:
    """The reader-facing text, and the labels that were written inside it."""
    labels: list[str] = []

    def collect(match: re.Match[str]) -> str:
        labels.extend(_LABELS.findall(match[0]))
        return ""

    cleaned = _LABEL_GROUP.sub(collect, text)
    cleaned = _ITEM_ID.sub(
        lambda m: f"{_YEARS[m[2].lower()]} {_NAMES[m[1].lower()]}", cleaned
    )
    for pattern, plain in _INTERNAL:
        cleaned = pattern.sub(plain, cleaned)
    cleaned = re.sub(r"\s+([.,;:])", r"\1", cleaned)
    cleaned = re.sub(r" {2,}", " ", cleaned).strip()
    cleaned = re.sub(
        r"(^|[.!?]\s+)(this|next)(?= year's)",
        lambda m: m[1] + m[2].capitalize(),
        cleaned,
    )
    return cleaned or text, list(dict.fromkeys(labels))
