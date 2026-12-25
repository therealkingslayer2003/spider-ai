"""Write a cited answer from the passages search found, and check it in code.

One model call, one retry that lists the problems, then code removes what still fails.
A fact survives only if it cites supplied passages that print its figures, so a bad
draft becomes a shorter answer or "the filings do not say". Code cannot check meaning: a
fact may still describe a printed figure wrongly.
"""

import logging

from app.agents.asset_thesis.generation import GenerationPolicy, generate_checked
from app.agents.asset_thesis.rag.context_builder import SecFilingContextBuilder
from app.agents.sec_analyst.checks import (
    clean,
    readable_amounts,
    says_nothing_is_stated,
    share_price_claimed,
    unsupported_figures,
    wording_problems,
)
from app.domain.schemas.sec_analyst import (
    AnswerFact,
    AnswerSource,
    DraftAnswer,
    DraftFact,
    SecAnswer,
)
from app.domain.schemas.thesis_rag import FilingEvidenceBundle, FilingEvidenceExcerpt
from app.llm.base import BaseChatModelClient
from app.llm.prompts.sec_answer_prompt import (
    SecAnswerPrompt,
    build_answer_retry,
)

logger = logging.getLogger(__name__)
_MAX_SOURCES = 3
_MAX_FACTS = 5
NOT_FOUND = "The filings searched do not state this."
_STATUS = {
    "stated": "answered",
    "partly_stated": "partial_evidence",
    "not_stated": "insufficient_evidence",
}


type Passages = dict[str, FilingEvidenceExcerpt]


class SecAnswerWriter:
    def __init__(
        self,
        llm: BaseChatModelClient,
        packer: SecFilingContextBuilder,
        *,
        policy: GenerationPolicy,
    ) -> None:
        self._llm = llm
        self._packer = packer
        self._policy = policy

    async def write(self, bundle: FilingEvidenceBundle) -> SecAnswer:
        request = bundle.request
        prompt = SecAnswerPrompt(
            question=request.question,
            asset=request.asset,
            today=request.as_of.date(),
        )
        packed = self._packer.pack(bundle, prompt=prompt)
        passages = packed.citations
        if not passages:
            return SecAnswer(
                status="insufficient_evidence",
                facts=[],
                reading=None,
                missing=NOT_FOUND,
                sources=[],
            )
        result = await generate_checked(
            self._llm,
            prompt.render(packed.formatted_context),
            DraftAnswer,
            lambda draft: draft_problems(tidied(draft), passages),
            build_answer_retry,
            stage="sec_answer",
            policy=self._policy,
        )
        return checked_answer(tidied(result.draft), passages, result.notes)


def tidied(draft: DraftAnswer) -> DraftAnswer:
    """What code can settle without asking the model again."""
    return DraftAnswer(
        facts=[
            DraftFact(
                text=clean(fact.text),
                refs=list(dict.fromkeys(fact.refs))[:_MAX_SOURCES],
            )
            for fact in draft.facts
            if fact.text.strip() and not says_nothing_is_stated(fact.text)
        ][:_MAX_FACTS],
        reading=clean(draft.reading),
        coverage=draft.coverage,
        missing=clean(draft.missing),
    )


def _source_texts(refs: list[str], passages: Passages) -> list[str]:
    """The cited passages with their dates, which an answer may quote too."""
    parts = []
    for ref in refs:
        if (item := passages.get(ref)) is not None:
            source = item.source
            unit = f"(in {item.table_unit})" if item.table_unit else ""
            parts.append(
                f"{source.published_at:%B %d, %Y} "
                f"{source.report_period_end or ''} {unit}\n{item.text}"
            )
    return parts


def _fact_problems(fact: DraftFact, passages: Passages) -> list[str]:
    unknown = [ref for ref in fact.refs if ref not in passages]
    problems = [f"{ref} is not a supplied passage" for ref in unknown]
    if not fact.refs:
        problems.append("it cites no passage")
    source = _source_texts(fact.refs, passages)
    missing = unsupported_figures(fact.text, source)
    if missing:
        problems.append(f"{', '.join(missing)} is not printed in the cited passages")
    if share_price_claimed(fact.text, " ".join(source)):
        problems.append("the cited passages do not mention the share price")
    return problems + wording_problems(fact.text)


def draft_problems(draft: DraftAnswer, passages: Passages) -> list[str]:
    problems = [
        f"Fact {number}: {problem}"
        for number, fact in enumerate(draft.facts, 1)
        for problem in _fact_problems(fact, passages)
    ]
    problems += [
        f"reading: {problem}" for problem in _reading_problems(draft, passages)
    ]
    if draft.coverage != "not_stated" and not draft.facts:
        problems.append("facts is empty although coverage is not not_stated")
    return problems


def _reading_problems(draft: DraftAnswer, passages: Passages) -> list[str]:
    cited = [ref for fact in draft.facts for ref in fact.refs]
    missing = unsupported_figures(draft.reading, _source_texts(cited, passages))
    problems = [f"{', '.join(missing)} is not in the facts"] if missing else []
    return problems + wording_problems(draft.reading)


def checked_answer(
    draft: DraftAnswer, passages: Passages, notes: list[str]
) -> SecAnswer:
    """Keep what passes; an answer that lost its first fact is no longer complete."""
    notes = list(notes)
    numbers: dict[str, int] = {}
    facts: list[AnswerFact] = []
    lost_first = False
    for index, fact in enumerate(draft.facts):
        refs = [ref for ref in fact.refs if ref in passages]
        problems = _fact_problems(fact.model_copy(update={"refs": refs}), passages)
        if problems:
            notes.append(f"removed fact {index + 1}: {'; '.join(problems)}")
            lost_first = lost_first or index == 0
            continue
        for ref in refs:
            numbers.setdefault(ref, len(numbers) + 1)
        facts.append(
            AnswerFact(
                text=readable_amounts(fact.text), sources=[numbers[r] for r in refs]
            )
        )

    status = _STATUS[draft.coverage]
    missing = draft.missing or None
    if missing and unsupported_figures(
        missing, _source_texts(list(passages), passages)
    ):
        notes.append("replaced the description of what is missing")
        missing = None
    if status == "answered":
        missing = None
        if lost_first:
            status = "partial_evidence"
            missing = "Part of the answer could not be confirmed in the filings."
    if not facts:
        status = "insufficient_evidence"
    if status != "answered":
        missing = missing or NOT_FOUND
    reading = draft.reading or None
    if reading and (not facts or _reading_problems(draft, passages)):
        notes.append("removed the reading")
        reading = None
    if notes:
        logger.info("sec_analyst.answer.notes %s", " | ".join(notes))
    return SecAnswer(
        status=status,
        facts=facts,
        reading=readable_amounts(reading) if reading else None,
        missing=missing,
        sources=[_source(number, passages[ref]) for ref, number in numbers.items()],
        notes=notes,
    )


def _source(number: int, item: FilingEvidenceExcerpt) -> AnswerSource:
    source = item.source
    return AnswerSource(
        number=number,
        form=source.form,
        exhibit=source.exhibit_type,
        filed=source.published_at.date(),
        section=" > ".join(source.section_path) or None,
        url=str(source.source_url),
        excerpt=item.text,
    )
