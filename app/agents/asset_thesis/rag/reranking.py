"""BM25 complement to dense filing search over a bounded candidate set."""

import math
import re
from collections import Counter
from collections.abc import Mapping, Sequence

from app.domain.schemas.thesis_rag import FilingChunk, FilingVectorMatch

_WORDS = re.compile(r"[^\W_]+", re.UNICODE)
_QUESTION_FILLER = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "by",
        "company",
        "describe",
        "did",
        "during",
        "for",
        "from",
        "how",
        "in",
        "is",
        "its",
        "much",
        "of",
        "reported",
        "s",
        "the",
        "their",
        "to",
        "two",
        "was",
        "were",
        "what",
    }
)


def _normalize_term(word: str) -> str:
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("s") and len(word) > 4:
        return word[:-1]
    return word


def _terms(text: str) -> list[str]:
    return [
        _normalize_term(word)
        for word in _WORDS.findall(text.casefold())
        if word not in _QUESTION_FILLER
    ]


class LexicalFilingReranker:
    """Favor rare metric/period terms while retaining a small dense prior."""

    def __init__(self, *, dense_weight: float) -> None:
        if not math.isfinite(dense_weight) or not 0 <= dense_weight <= 1:
            raise ValueError("Dense ranking weight must be between zero and one")
        self._dense_weight = dense_weight
        self.version = f"dense-lexical-v2-d{dense_weight!r}"

    def rerank(
        self,
        question: str,
        dense_matches: Sequence[FilingVectorMatch],
        chunks: Mapping[str, FilingChunk],
    ) -> list[FilingVectorMatch]:
        query = _terms(question)
        if not query or len(dense_matches) < 2:
            return list(dense_matches)
        if any(re.fullmatch(r"q[1-4]", term) for term in query):
            query.extend(("three", "month", "ended"))
        counts = [
            Counter(
                _terms(
                    chunks[item.chunk_id].text
                    + " "
                    + " ".join(chunks[item.chunk_id].section_path)
                )
            )
            for item in dense_matches
        ]
        count = len(dense_matches)
        lengths = [sum(terms.values()) for terms in counts]
        average_length = sum(lengths) / count
        if average_length == 0:
            return list(dense_matches)
        document_frequency = Counter(term for terms in counts for term in terms)
        scored = []
        for dense_rank, (match, terms, length) in enumerate(
            zip(dense_matches, counts, lengths, strict=True), start=1
        ):
            length_factor = 1.2 * (0.25 + 0.75 * length / average_length)
            lexical_score = sum(
                math.log1p(
                    (count - document_frequency[term] + 0.5)
                    / (document_frequency[term] + 0.5)
                )
                * terms[term]
                * 2.2
                / (terms[term] + length_factor)
                for term in set(query)
                if terms[term]
            )
            scored.append((lexical_score, dense_rank, match))
        maximum = max(item[0] for item in scored)
        if maximum == 0:
            return list(dense_matches)
        scored.sort(
            key=lambda item: (
                -(
                    (1 - self._dense_weight) * item[0] / maximum
                    + self._dense_weight * (1 - (item[1] - 1) / count)
                ),
                item[1],
            )
        )
        return [item[2] for item in scored]
