"""Write a cited answer from the passages search found, and check it in code.

One model call, one retry that lists the problems, then code removes what still fails.
If both drafts have problems, the one that keeps the better answer is used.
A fact survives only if it cites supplied passages that print its figures, so a bad
draft becomes a shorter answer or "the filings do not say". Figures from labelled tables
must also fit the row and period the fact names. Code cannot check other meaning, so
the model reads each figure's passage again (``figure_reader.py``); what it reports
counts as a problem like any other.
"""

import logging
import re
from collections.abc import Sequence

from app.agents.asset_thesis.generation import GenerationPolicy, generate_checked
from app.agents.asset_thesis.rag.context_builder import SecFilingContextBuilder
from app.agents.sec_analyst.checks import (
    clean,
    quarter_problems,
    readable_amounts,
    says_nothing_is_stated,
    share_price_claimed,
    unsupported_figures,
    wording_problems,
)
from app.agents.sec_analyst.citations import with_right_sources
from app.agents.sec_analyst.figure_reader import FigureReader
from app.agents.sec_analyst.table_check import table_problems
from app.agents.sec_analyst.units import with_units
from app.domain.schemas.sec_analyst import (
    AnswerFact,
    AnswerSource,
    DraftAnswer,
    DraftCandidate,
    DraftFact,
    DraftJudgement,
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
# A few facts too many are cut; a list this long is a copy of the passages, and its
# first facts need not be the ones that answer the question.
_LIST_OF_FACTS = 8
ONE_CANDIDATE = "Only one candidate was found, so there is nothing to weigh it against."
JUDGEMENT = (
    "The filings do not settle this: it is a matter of judgement. "
    "This is what they state that bears on it."
)
# "Tariff risk" and "price risk" are two candidates.
_MAX_NAME_WORDS = 8
_NO_TOPIC = frozenset({"and", "for", "the", "risk", "risks", "outlook", "quarter"})
NO_PRICE_FORECAST = (
    "The filings do not say what a share price will do, and we do not forecast it. "
    "You can ask about the company's sales, profit, debt or risks instead."
)
NOT_FOUND = "The filings searched do not state this."
_STATUS = {
    "stated": "answered",
    "partly_stated": "partial_evidence",
    "not_stated": "insufficient_evidence",
}


type Passages = dict[str, FilingEvidenceExcerpt]
# By sentence and cited passages: what its figures really are, or None when right.
type Readings = dict[tuple[str, ...], str | None]


class SecAnswerWriter:
    def __init__(
        self,
        llm: BaseChatModelClient,
        packer: SecFilingContextBuilder,
        *,
        policy: GenerationPolicy,
        figures: FigureReader | None = None,
    ) -> None:
        self._llm = llm
        self._figures = figures
        self._packer = packer
        self._policy = policy

    async def write(self, bundle: FilingEvidenceBundle) -> SecAnswer:
        request = bundle.request
        if request.share_price_forecast:
            # Told not to, the model still wrote "the stock could fall sharply".
            return _nothing_to_say(NO_PRICE_FORECAST)
        prompt = SecAnswerPrompt(
            question=request.question,
            asset=request.asset,
            today=request.as_of.date(),
            judgement=request.judgement,
        )
        packed = self._packer.pack(bundle, prompt=prompt)
        passages = packed.citations
        if not passages:
            return _nothing_to_say(NOT_FOUND)

        # What a second reading says of each fact's figures; None when they are right.
        readings: Readings = {}

        async def problems(draft: DraftAnswer) -> list[str]:
            shown, _ = with_sources(tidied(draft, passages), passages)
            await self._read_figures(shown.facts, passages, readings)
            return [
                *_too_many_facts(draft),
                *(_candidate_problems(draft) if request.judgement else []),
                *draft_problems(shown, passages, readings),
            ]

        def checked(draft: DraftAnswer, notes: list[str]) -> SecAnswer:
            draft, added = with_sources(tidied(draft, passages), passages)
            notes = [*notes, *added]
            if not request.judgement:
                return checked_answer(draft, passages, notes, readings)
            return as_judgement(
                checked_answer(distinct(draft), passages, notes, readings)
            )

        result = await generate_checked(
            self._llm,
            prompt.render(packed.formatted_context),
            DraftJudgement if request.judgement else DraftAnswer,
            problems,
            build_answer_retry,
            stage="sec_answer",
            policy=self._policy,
            worth=lambda draft: _worth(checked(draft, [])),
        )
        answer = checked(result.draft, result.notes)
        if answer.notes:
            logger.info("sec_analyst.answer.notes %s", " | ".join(answer.notes))
        return answer

    async def _read_figures(
        self,
        facts: Sequence[DraftFact | DraftCandidate],
        passages: Passages,
        readings: Readings,
    ) -> None:
        """Read each fact's figures once more; None says that they are right."""
        if self._figures is None:
            return
        said = _said(facts)
        for fact in facts:
            # What code already rejects is written again or removed anyway.
            if _key(fact) in readings or _fact_problems(fact, passages, said):
                continue
            readings[_key(fact)] = await self._figures.problem(
                fact.text, _headed_texts(fact.refs, passages)
            )


def _key(fact: DraftFact | DraftCandidate) -> tuple[str, ...]:
    """A second draft may keep the sentence and cite the passage that fits it."""
    return (fact.text, *fact.refs)


def _nothing_to_say(missing: str) -> SecAnswer:
    return SecAnswer(
        status="insufficient_evidence",
        facts=[],
        reading=None,
        missing=missing,
        sources=[],
    )


def as_judgement(answer: SecAnswer) -> SecAnswer:
    """Say that the filings settle nothing; two candidates to weigh are the answer.

    The model calls such an answer partial, because no filing names one winner."""
    if not answer.facts or answer.status == "insufficient_evidence":
        return answer
    alone = len(answer.facts) == 1
    return answer.model_copy(
        update={
            "judgement": JUDGEMENT,
            "status": "partial_evidence" if alone else "answered",
            "missing": ONE_CANDIDATE if alone else None,
        }
    )


def _worth(answer: SecAnswer) -> tuple[int, int]:
    """An answer to the question first, then the number of facts that survive."""
    complete = ("insufficient_evidence", "partial_evidence", "answered")
    return complete.index(answer.status), len(answer.facts)


def _too_many_facts(draft: DraftAnswer) -> list[str]:
    count = len(draft.facts)
    if count <= _LIST_OF_FACTS:
        return []
    return [
        f"{count} facts are a list, not an answer: write the four that answer the "
        "question best, and join figures that belong together"
    ]


def _shown_name(fact: DraftFact | DraftCandidate) -> str | None:
    """A name, unless the model wrote the whole sentence there."""
    if not isinstance(fact, DraftCandidate):
        return None
    name = clean(fact.name)
    return name if 0 < len(name.split()) <= _MAX_NAME_WORDS else None


def _topic(name: str) -> set[str]:
    """Its first four words: a name that runs on into a sentence hides a repeat."""
    words = re.findall(r"[a-z]{3,}", name.casefold())
    return set([word for word in words if word not in _NO_TOPIC][:4])


def _repeats(facts: Sequence[DraftCandidate]) -> dict[int, int]:
    """Facts about the same thing as an earlier one, by place in the list."""
    names = [_topic(fact.name) for fact in facts]
    repeats = {}
    for later, words in enumerate(names):
        for earlier in range(later):
            shorter = min(len(words), len(names[earlier]))
            if len(words & names[earlier]) * 2 >= shorter > 0:
                repeats[later] = earlier
                break
    return repeats


def distinct(draft: DraftAnswer) -> DraftAnswer:
    """Each candidate once: the model sometimes repeats one even when sent back."""
    repeats = _repeats(draft.facts)
    facts = [fact for place, fact in enumerate(draft.facts) if place not in repeats]
    return draft.model_copy(update={"facts": facts})


def _candidate_problems(draft: DraftAnswer) -> list[str]:
    """An opinion question needs different things to weigh, not one of them twice."""
    if len(draft.facts) == 1:
        return [
            "one fact cannot settle an opinion: give the strongest candidates, or the "
            "points on both sides, one fact each"
        ]
    return [
        f"Facts {earlier + 1} and {later + 1} are about the same thing: join them "
        "and give another candidate from the passages"
        for later, earlier in _repeats(draft.facts).items()
    ]


def tidied(draft: DraftAnswer, passages: Passages) -> DraftAnswer:
    """What code can settle without asking the model again."""
    return draft.model_copy(
        update={
            "facts": [
                fact.model_copy(
                    update={
                        "text": with_units(
                            clean(fact.text), _source_texts(fact.refs, passages)
                        ),
                        "refs": list(dict.fromkeys(fact.refs))[:_MAX_SOURCES],
                    }
                )
                for fact in draft.facts
                if fact.text.strip() and not says_nothing_is_stated(fact.text)
            ][:_MAX_FACTS],
            "reading": with_units(
                clean(draft.reading),
                _source_texts([ref for f in draft.facts for ref in f.refs], passages),
            ),
            "missing": clean(draft.missing),
        }
    )


def with_sources(
    draft: DraftAnswer, passages: Passages
) -> tuple[DraftAnswer, list[str]]:
    """Facts whose figures stand in a passage they do not cite get that passage too."""
    texts = {ref: _source_texts([ref], passages)[0] for ref in passages}
    said = _said(draft.facts)
    facts = []
    notes = []
    for number, fact in enumerate(draft.facts, 1):
        if not _fact_problems(fact, passages, said):
            facts.append(fact)
            continue
        refs = with_right_sources(fact.text, fact.refs, texts, _MAX_SOURCES)
        better = fact.model_copy(update={"refs": refs})
        if refs != fact.refs and not _fact_problems(better, passages, said):
            added = " and ".join(ref for ref in refs if ref not in fact.refs)
            notes.append(f"fact {number}: cited {added or 'only known passages'}")
            fact = better
        facts.append(fact)
    return draft.model_copy(update={"facts": facts}), notes


def _said(facts: Sequence[DraftFact | DraftCandidate]) -> str:
    return "\n".join(fact.text for fact in facts)


def _source_texts(refs: list[str], passages: Passages) -> list[str]:
    """The cited passages with their dates, which an answer may quote too."""
    parts = []
    for ref in refs:
        if (item := passages.get(ref)) is not None:
            source = item.source
            unit = f"(in {item.table_unit})" if item.table_unit else ""
            parts.append(
                f"{source.published_at:%B %d, %Y} "
                f"{source.report_period_end or ''} {unit}\n"
                f"{item.table_title}\n{item.labelled_text or item.text}"
            )
    return parts


def _headed_texts(refs: list[str], passages: Passages) -> list[str]:
    """The cited passages as a reader needs them: whose, from when, in which unit."""
    parts = []
    for ref in refs:
        if (item := passages.get(ref)) is not None:
            source = item.source
            unit = f" (in {item.table_unit})" if item.table_unit else ""
            # An 8-K's "period" is the day it reports on, not the end of a period.
            is_report = source.form.startswith("10-") and source.report_period_end
            period = f"period end {source.report_period_end}, " if is_report else ""
            parts.append(
                f"[{source.form}, published {source.published_at:%Y-%m-%d}, {period}"
                f"section: {' > '.join(source.section_path)}]\n"
                f"{item.table_title}{unit}\n{item.labelled_text or item.text}"
            )
    return parts


def _uncited(text: str, missing: list[str], passages: Passages) -> list[str]:
    """Say where a figure is printed: often it is right and only its source is wrong."""
    places: dict[str, list[str]] = {}
    for ref in passages:
        found = unsupported_figures(text, _source_texts([ref], passages))
        for figure in missing:
            if figure not in found:
                places.setdefault(figure, []).append(ref)
    problems = []
    for figure in missing:
        shown = figure.rstrip(",")
        if refs := places.get(figure, [])[:_MAX_SOURCES]:
            problems.append(
                f"{shown} is not printed in the cited passages but in "
                f"{' and '.join(refs)}: cite the one that states this fact"
            )
        else:
            problems.append(f"{shown} is not printed in the cited passages")
    return problems


def _fact_problems(
    fact: DraftFact | DraftCandidate, passages: Passages, said: str
) -> list[str]:
    """``said``: all facts of the draft, which a worked-out change may rest on."""
    unknown = [ref for ref in fact.refs if ref not in passages]
    problems = [f"{ref} is not a supplied passage" for ref in unknown]
    if not fact.refs:
        problems.append("it cites no passage")
    source = _source_texts(fact.refs, passages)
    missing = unsupported_figures(fact.text, source, said)
    if missing:
        problems += _uncited(fact.text, missing, passages)
    else:
        supplied = _source_texts(list(passages), passages)
        problems += table_problems(fact.text, source, supplied, said)
        problems += quarter_problems(fact.text, _without_dates(source))
    if share_price_claimed(fact.text, " ".join(source)):
        problems.append("the cited passages do not mention the share price")
    return problems + wording_problems(fact.text)


def draft_problems(
    draft: DraftAnswer, passages: Passages, readings: Readings
) -> list[str]:
    problems = []
    said = _said(draft.facts)
    for number, fact in enumerate(draft.facts, 1):
        found = _fact_problems(fact, passages, said)
        if misread := readings.get(_key(fact)):
            found.append(misread)
        problems += [f"Fact {number}: {problem}" for problem in found]
    problems += [
        f"reading: {problem}"
        for problem in _reading_problems(draft.reading, draft.facts, passages)
    ]
    if draft.coverage != "not_stated" and not draft.facts:
        problems.append("facts is empty although coverage is not not_stated")
    return problems


def _reading_problems(
    reading: str, facts: Sequence[DraftFact | DraftCandidate], passages: Passages
) -> list[str]:
    source = _source_texts([ref for fact in facts for ref in fact.refs], passages)
    missing = unsupported_figures(reading, source, _said(facts))
    problems = [f"{', '.join(missing)} is not in the facts"] if missing else []
    return (
        problems
        + quarter_problems(reading, _without_dates(source))
        + wording_problems(reading)
    )


def _without_dates(source: list[str]) -> list[str]:
    """Without the first line: the filing's date would count as naming the year."""
    return [text.partition("\n")[2] for text in source]


def checked_answer(
    draft: DraftAnswer,
    passages: Passages,
    notes: list[str],
    readings: Readings,
) -> SecAnswer:
    """Keep what passes; an answer that lost its first fact is no longer complete."""
    notes = list(notes)
    numbers: dict[str, int] = {}
    facts: list[AnswerFact] = []
    kept: list[DraftFact | DraftCandidate] = []
    lost_first = lost_meaning = False
    said = _said(draft.facts)
    for index, fact in enumerate(draft.facts):
        refs = [ref for ref in fact.refs if ref in passages]
        problems = _fact_problems(
            fact.model_copy(update={"refs": refs}), passages, said
        )
        if not problems and (misread := readings.get(_key(fact))):
            problems = [misread]
            lost_meaning = True
        if problems:
            notes.append(f"removed fact {index + 1}: {'; '.join(problems)}")
            lost_first = lost_first or index == 0
            continue
        kept.append(fact.model_copy(update={"refs": refs}))
        for ref in refs:
            numbers.setdefault(ref, len(numbers) + 1)
        facts.append(
            AnswerFact(
                candidate=_shown_name(fact),
                text=readable_amounts(fact.text),
                sources=[numbers[r] for r in refs],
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
    # A reading may rest on a misread fact without repeating its figure.
    if reading and (
        not facts or lost_meaning or _reading_problems(reading, kept, passages)
    ):
        notes.append("removed the reading")
        reading = None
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
