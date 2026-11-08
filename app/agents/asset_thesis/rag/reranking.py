"""BM25 ranking and hybrid candidate fusion for SEC filing chunks."""

import math
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.domain.schemas.thesis_rag import FilingChunk, FilingVectorMatch


@dataclass(frozen=True)
class FilingCandidateMatch:
    chunk_id: str
    distance: float | None


_WORDS = re.compile(r"[^\W_]+", re.UNICODE)
_FISCAL_QUARTER = re.compile(
    r"\b(?:Q([1-4])\s*FY(20\d{2})|FY(20\d{2})\s*Q([1-4]))\b", re.I
)
_TABLE_DATE = re.compile(
    r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* "
    r"\d{1,2},\s*(?:19|20)\d{2}\b",
    re.I,
)
_QUARTER_NAMES = ("first", "second", "third", "fourth")
_QUESTION_FILLER = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "by",
        "company",
        "compared",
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
        "versus",
        "vs",
        "was",
        "were",
        "what",
        "with",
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


def _query_terms(question: str) -> list[str]:
    terms = _terms(question)
    if any(re.fullmatch(r"q[1-4]", term) for term in terms):
        terms.extend(("three", "month", "ended"))
    return terms


class LexicalFilingReranker:
    """Favor rare metric/period terms while retaining a small dense prior."""

    def __init__(self, *, dense_weight: float, numeric_table_bonus: float) -> None:
        if not math.isfinite(dense_weight) or not 0 <= dense_weight <= 1:
            raise ValueError("Dense ranking weight must be between zero and one")
        if not math.isfinite(numeric_table_bonus) or not 0 <= numeric_table_bonus <= 1:
            raise ValueError("Numeric table bonus must be between zero and one")
        self._dense_weight = dense_weight
        self._numeric_table_bonus = numeric_table_bonus
        self.version = (
            f"dense-lexical-v6-d{dense_weight!r}-table{numeric_table_bonus!r}"
            if numeric_table_bonus
            else f"dense-lexical-v5-d{dense_weight!r}"
        )

    def rerank(
        self,
        question: str,
        dense_matches: Sequence[FilingVectorMatch | FilingCandidateMatch],
        chunks: Mapping[str, FilingChunk],
    ) -> list[FilingVectorMatch | FilingCandidateMatch]:
        query = _query_terms(question)
        if not query or len(dense_matches) < 2:
            return list(dense_matches)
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
                * (0.25 if re.fullmatch(r"q[1-4]", term) else 1)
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
        numeric_question = bool(
            re.match(
                r"^(?:what (?:was|were)|how (?:much|fast|did))\b",
                question.casefold(),
            )
        )
        scored.sort(
            key=lambda item: (
                -(
                    (1 - self._dense_weight) * item[0] / maximum
                    + self._dense_weight * (1 - (item[1] - 1) / count)
                    + (
                        self._numeric_table_bonus
                        if numeric_question
                        and chunks[item[2].chunk_id].text.count("|") >= 4
                        else 0
                    )
                ),
                item[1],
            )
        )
        return [item[2] for item in scored]


class HybridFilingCandidateRanker:
    """Fuse independent dense and corpus-wide BM25 candidate lists."""

    def __init__(
        self,
        *,
        lexical_k: int,
        dense_weight: float,
        rrf_k: int,
        facet_diversity: bool,
    ) -> None:
        if lexical_k <= 0 or rrf_k <= 0:
            raise ValueError("Hybrid candidate limits must be positive")
        if not math.isfinite(dense_weight) or not 0 <= dense_weight <= 1:
            raise ValueError("Hybrid dense weight must be between zero and one")
        self._lexical_k = lexical_k
        self._dense_weight = dense_weight
        self._rrf_k = rrf_k
        self._facet_diversity = facet_diversity
        self._lexical = LexicalFilingReranker(dense_weight=0, numeric_table_bonus=0)
        self.version = (
            f"hybrid-rrf-v10-lex{lexical_k}-d{dense_weight!r}"
            f"-k{rrf_k}-facet{int(facet_diversity)}"
        )

    def rank(
        self,
        question: str,
        dense_matches: Sequence[FilingVectorMatch],
        corpus_chunks: Mapping[str, FilingChunk],
        limit: int,
    ) -> list[FilingCandidateMatch]:
        if limit <= 0:
            raise ValueError("Hybrid candidate limit must be positive")
        query_terms = set(_query_terms(question))
        lexical_matches = [
            item
            for item in self._lexical.rerank(
                question,
                [
                    FilingCandidateMatch(chunk_id=chunk_id, distance=None)
                    for chunk_id in sorted(corpus_chunks)
                ],
                corpus_chunks,
            )
            if query_terms.intersection(
                _terms(
                    corpus_chunks[item.chunk_id].text
                    + " "
                    + " ".join(corpus_chunks[item.chunk_id].section_path)
                )
            )
        ][: self._lexical_k]
        scores: dict[str, float] = {}
        dense_ranks = {
            item.chunk_id: rank for rank, item in enumerate(dense_matches, 1)
        }
        lexical_ranks = {
            item.chunk_id: rank for rank, item in enumerate(lexical_matches, 1)
        }
        for item in dense_matches:
            scores[item.chunk_id] = self._dense_weight / (
                self._rrf_k + dense_ranks[item.chunk_id]
            )
        for lexical_item in lexical_matches:
            scores[lexical_item.chunk_id] = scores.get(lexical_item.chunk_id, 0) + (
                1 - self._dense_weight
            ) / (self._rrf_k + lexical_ranks[lexical_item.chunk_id])
        distances = {item.chunk_id: item.distance for item in dense_matches}
        ordered = sorted(
            scores,
            key=lambda chunk_id: (
                -scores[chunk_id],
                dense_ranks.get(chunk_id, len(dense_matches) + 1),
                lexical_ranks.get(chunk_id, len(lexical_matches) + 1),
                chunk_id,
            ),
        )[:limit]
        return [
            FilingCandidateMatch(chunk_id=chunk_id, distance=distances.get(chunk_id))
            for chunk_id in ordered
        ]

    def diversify_final(
        self,
        question: str,
        ranked: Sequence[FilingCandidateMatch],
        candidates: Sequence[FilingCandidateMatch],
        chunks: Mapping[str, FilingChunk],
    ) -> list[FilingCandidateMatch]:
        """Keep complementary data and period evidence beside the lead result."""
        if not self._facet_diversity or len(ranked) < 2:
            return list(ranked)
        amount_ordered = self._promote_named_amount_tables(
            question, ranked, candidates, chunks
        )
        category_ordered = self._promote_category_table(
            question, amount_ordered, candidates, chunks
        )
        ordered = self._promote_fiscal_period_bridge(
            question, category_ordered, candidates, chunks
        )
        second_priority_selected = ordered[1].chunk_id != ranked[1].chunk_id
        clause = re.search(
            r"\band\s+(?=(?:what|how|which|why|when|where)\b)",
            question,
            flags=re.I,
        ) or re.search(r"\band\b", question, flags=re.I)
        if clause is None:
            return ordered
        terms = _terms(question[clause.end() :])
        if len(terms) < 2:
            return ordered
        facet = " ".join(terms)
        facet_candidates = list(candidates)
        if "risk" in terms:
            risk_section = [
                item
                for item in candidates
                if any(
                    "risk" in section.casefold()
                    for section in chunks[item.chunk_id].section_path
                )
            ]
            if risk_section:
                facet_candidates = risk_section
        winner_id = self._lexical.rerank(facet, facet_candidates, chunks)[0].chunk_id
        if winner_id in (ordered[0].chunk_id, ordered[1].chunk_id):
            return ordered
        winner = next(item for item in facet_candidates if item.chunk_id == winner_id)
        if second_priority_selected:
            return [
                ordered[0],
                ordered[1],
                winner,
                *(item for item in ordered[2:] if item.chunk_id != winner_id),
            ]
        return [
            ordered[0],
            winner,
            *(item for item in ordered[1:] if item.chunk_id != winner_id),
        ]

    @staticmethod
    def _promote_named_amount_tables(
        question: str,
        ranked: Sequence[FilingCandidateMatch],
        candidates: Sequence[FilingCandidateMatch],
        chunks: Mapping[str, FilingChunk],
    ) -> list[FilingCandidateMatch]:
        """Put amount tables for both requested components before growth tables."""
        match = re.search(
            r"^how much\b.*?\bfrom\b\s+(.+?)\s+and\s+(.+?)\??$",
            question,
            re.I,
        )
        if match is None:
            return list(ranked)
        facets = [set(_terms(part)) for part in match.groups()]
        if not all(facets):
            return list(ranked)
        eligible: list[tuple[int, int, FilingCandidateMatch]] = []
        for rank, candidate in enumerate(candidates):
            text = chunks[candidate.chunk_id].text
            if text.count("|") < 4 or "$" not in text:
                continue
            terms = set(_terms(text))
            coverage = [len(facet & terms) for facet in facets]
            if not all(coverage) or sum(coverage) < 3:
                continue
            eligible.append((-sum(coverage), rank, candidate))
        if not eligible:
            return list(ranked)
        selected = [item[2] for item in sorted(eligible)[:2]]
        selected_ids = {item.chunk_id for item in selected}
        return [
            *selected,
            *(item for item in ranked if item.chunk_id not in selected_ids),
        ]

    def _promote_category_table(
        self,
        question: str,
        ranked: Sequence[FilingCandidateMatch],
        candidates: Sequence[FilingCandidateMatch],
        chunks: Mapping[str, FilingChunk],
    ) -> list[FilingCandidateMatch]:
        clause = re.search(r"\band\s+(?:their|its)\b", question, re.I)
        if clause is None or not re.search(
            r"\b(?:categories|components|segments)\b.*\b"
            r"(?:contribution|amounts?|values?)\b",
            question,
            re.I,
        ):
            return list(ranked)
        first_facet = question[: clause.start()]
        candidate_by_id = {item.chunk_id: item for item in candidates}
        for match in self._lexical.rerank(first_facet, candidates, chunks)[:5]:
            text = chunks[match.chunk_id].text
            if text.count("|") >= 4 and any(char.isdigit() for char in text):
                if match.chunk_id in (ranked[0].chunk_id, ranked[1].chunk_id):
                    return list(ranked)
                return [
                    ranked[0],
                    candidate_by_id[match.chunk_id],
                    *(item for item in ranked[1:] if item.chunk_id != match.chunk_id),
                ]
        return list(ranked)

    @staticmethod
    def _promote_fiscal_period_bridge(
        question: str,
        ranked: Sequence[FilingCandidateMatch],
        candidates: Sequence[FilingCandidateMatch],
        chunks: Mapping[str, FilingChunk],
    ) -> list[FilingCandidateMatch]:
        match = _FISCAL_QUARTER.search(question)
        if match is None:
            return list(ranked)
        quarter = int(match.group(1) or match.group(4))
        year = match.group(2) or match.group(3)
        phrase = f"{_QUARTER_NAMES[quarter - 1]} quarter of fiscal year {year}"
        lead = chunks[ranked[0].chunk_id]
        lead_text = lead.text.casefold()
        if lead_text.count("|") < 4 or "three months ended" not in lead_text:
            return list(ranked)
        dates = {
            " ".join(date.casefold().split()) for date in _TABLE_DATE.findall(lead.text)
        }
        if not dates:
            return list(ranked)
        for candidate in candidates:
            chunk = chunks[candidate.chunk_id]
            text = chunk.text.casefold()
            if (
                chunk.document != lead.document
                or phrase not in text
                or "three months ended" not in text
                or not dates.intersection(
                    " ".join(date.casefold().split())
                    for date in _TABLE_DATE.findall(chunk.text)
                )
            ):
                continue
            if candidate.chunk_id in (ranked[0].chunk_id, ranked[1].chunk_id):
                return list(ranked)
            return [
                ranked[0],
                candidate,
                *(item for item in ranked[1:] if item.chunk_id != candidate.chunk_id),
            ]
        return list(ranked)
