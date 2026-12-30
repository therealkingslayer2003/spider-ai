"""What the latest report says that the previous one did not.

Companies repeat most of a report word for word. Sentences that are new carry
the news: a court ruling, a closed deal, a changed plan. Updated figures alone do
not count, because numbers and dates are masked before comparing.
"""

import re
from collections import Counter, defaultdict
from dataclasses import replace

from app.workflows.asset_thesis.economic.filings import Passage, ReadFiling

_SENTENCE = re.compile(r"(?<=[.;!?])\s+(?=[A-Z“\"])")
_MASK = re.compile(
    r"\$?\d[\d,.]*%?|\b(?:january|february|march|april|may|june|july|august|"
    r"september|october|november|december|first|second|third|fourth|three|six|"
    r"nine|twelve)\b"
)
_WORD = re.compile(r"[a-z][a-z'-]+")
_MIN_WORDS = 10
_SIMILAR = 0.6
# Accounting-policy notes and signatures change wording without changing business.
_SKIP = re.compile(
    r"exhibit|signature|certif|recently (?:issued|adopted)|accounting (?:policies|"
    r"pronouncements|standards)|controls and procedures|basis of presentation",
    re.IGNORECASE,
)
_WEIGHTS = (
    (re.compile(r"legal|contingenc|litigation", re.IGNORECASE), 3),
    (re.compile(r"risk factors", re.IGNORECASE), 3),
    (re.compile(r"management.s discussion|results of operations", re.IGNORECASE), 3),
    (re.compile(r"subsequent|acquisition|divest|restructur", re.IGNORECASE), 3),
    (re.compile(r"business|segment|commitment", re.IGNORECASE), 2),
)


def new_passages(
    current: ReadFiling, previous: ReadFiling, *, max_chars: int
) -> list[Passage]:
    """Passages reduced to their new sentences, most relevant sections first."""
    known = [
        words
        for passage in previous.passages
        for sentence in _sentences(passage.text)
        if (words := _words(sentence))
    ]
    index: dict[str, list[int]] = defaultdict(list)
    for number, words in enumerate(known):
        for word in set(words):
            index[word].append(number)
    rarity = Counter({word: len(numbers) for word, numbers in index.items()})

    found: list[tuple[int, int, Passage]] = []
    shown: set[str] = set()
    for position, passage in enumerate(current.passages):
        if "|" in passage.text or _SKIP.search(passage.section):
            continue
        fresh = [
            sentence
            for sentence in _sentences(passage.text)
            if len(words := _words(sentence)) >= _MIN_WORDS
            and not _is_known(words, known, index, rarity)
            and not (sentence in shown or shown.add(sentence))
        ]
        if fresh:
            weight = max(
                (w for pattern, w in _WEIGHTS if pattern.search(passage.section)),
                default=1,
            )
            found.append((-weight, position, replace(passage, text=" ".join(fresh))))
    found.sort(key=lambda item: item[:2])
    kept: list[tuple[int, Passage]] = []
    used = 0
    for _, position, passage in found:
        if used + len(passage.text) <= max_chars:
            used += len(passage.text)
            kept.append((position, passage))
    return [passage for _, passage in sorted(kept, key=lambda item: item[0])]


def _sentences(text: str) -> list[str]:
    joined = (s for block in text.split("\n") for s in _SENTENCE.split(block))
    return [s.strip() for s in joined if s.strip()]


def _words(sentence: str) -> list[str]:
    return _WORD.findall(_MASK.sub(" ", sentence.lower()))


def _is_known(words, known, index, rarity) -> bool:
    """A previous sentence shares most words; candidates share the rarest ones."""
    wanted = set(words)
    rarest = sorted(wanted, key=lambda w: rarity[w])[:6]
    candidates = {n for word in rarest for n in index.get(word, ())[:200]}
    return any(
        len(wanted & (other := set(known[n]))) / len(wanted | other) >= _SIMILAR
        for n in candidates
    )
