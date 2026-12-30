"""The model steps: build a prompt, check the draft, turn it into the contract.

Each step sees the figures it needs and the results of the steps before it, so
risks can name the plan they threaten and the conclusions can rest on everything.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date

from pydantic import BaseModel

from app.core.exceptions import ServiceError
from app.domain.schemas.economic_thesis import (
    BusinessChange,
    BusinessOverview,
    EconomicCatalyst,
    EconomicRisk,
    Fact,
    ManagementPlan,
    Uncertainty,
    WatchItem,
)
from app.grounding.generation import GenerationPolicy, generate_checked
from app.llm.base import BaseChatModelClient
from app.workflows.asset_thesis.economic.checks import (
    Quarter,
    clean,
    fact_problems,
    listed,
    reading_problems,
    repaired_fact,
    repaired_reading,
)
from app.workflows.asset_thesis.economic.drafts import (
    CatalystsDraft,
    ChangesDraft,
    ConclusionsDraft,
    OverviewDraft,
    PlansDraft,
    RisksDraft,
    UncertaintyDraft,
)
from app.workflows.asset_thesis.economic.filings import ReadFiling
from app.workflows.asset_thesis.economic.letter import (
    LetterDraft,
    LetterFigures,
    MeasuresDraft,
    OutlooksDraft,
    amount_range,
    anchored,
    letter_problems,
    merged,
)
from app.workflows.asset_thesis.economic.references import ReferenceBook
from app.workflows.asset_thesis.economic.sheet import FactSheet
from app.workflows.asset_thesis.economic.watch import Bar, NextReport, WatchCandidate
from app.workflows.asset_thesis.prompts.economic import (
    SYSTEM,
    CompanyFrame,
    catalysts_prompt,
    changes_prompt,
    conclusions_prompt,
    measures_prompt,
    outlook_prompt,
    overview_prompt,
    plans_prompt,
    retry_prompt,
    risks_prompt,
)

# A named field whose sentence is the model's own reading, not a fact.
_READINGS = (
    "meaning",
    "lasting_reason",
    "effect",
    "timing",
    "target",
    "reading",
    "holds_if",
    "breaks_if",
    "if_better",
    "if_worse",
    "question",
    "event",
    "if_holds",
    "if_breaks",
)
# Words that carry no topic; two items sharing the rest say the same thing.
_COMMON = set(
    "the a an and or of to in on for with by from at as is was were be been its it "
    "this that than more less after before which while into over under about".split()
)
_REPEAT = 0.5
_MONTHS = (
    "january february march april may june july august september october november "
    "december"
).split()
_DATE = re.compile(
    r"\b(20\d\d)-(\d\d)(?:-(\d\d))?\b|\b(" + "|".join(_MONTHS) + r")\s+"
    r"(?:(\d{1,2}),?\s+)?(20\d\d)\b",
    re.IGNORECASE,
)
_AHEAD = re.compile(
    r"\b(?:coming|next|ahead|will|from|through|until|expected|starting|over the)\b",
    re.IGNORECASE,
)


@dataclass
class SectionWriter:
    llm: BaseChatModelClient
    copier: BaseChatModelClient
    book: ReferenceBook
    policy: GenerationPolicy
    notes: list[str] = field(default_factory=list)
    # The last reported quarter: a sentence about it is not a forecast.
    latest: Quarter | None = None
    # The fact a reading on a topic must cite, such as where cash came from.
    anchors: dict[str, str] = field(default_factory=dict)

    async def letter(
        self, company: str, letter: ReadFiling, wanted: list[str] | None
    ) -> LetterDraft:
        refs = [self.book.passage(p) for p in letter.passages]
        text = listed(zip(refs, (p.text for p in letter.passages), strict=True))
        name = "previous letter" if wanted is not None else "results letter"

        answers: list[MeasuresDraft] = []

        def problems(draft: MeasuresDraft | OutlooksDraft) -> list[str]:
            fixed = anchored(draft, refs, self.book)
            if isinstance(fixed, MeasuresDraft):
                answers.append(fixed)
            return letter_problems(fixed, self.book)

        if wanted != []:
            await self._write(
                measures_prompt(
                    company=company,
                    letter=text,
                    filed_on=letter.filed_on,
                    wanted=wanted,
                ),
                MeasuresDraft,
                problems,
                f"{name}: measures",
                llm=self.copier,
            )
        outlook = await self._write(
            outlook_prompt(company=company, letter=text, filed_on=letter.filed_on),
            OutlooksDraft,
            problems,
            f"{name}: outlook",
            llm=self.copier,
        )
        return LetterDraft(
            measures=merged(answers, self.book),
            outlook=anchored(outlook, refs, self.book).outlook,
        )

    async def overview(
        self, frame: CompanyFrame, sheet: FactSheet, passages: list[str]
    ) -> BusinessOverview:
        prompt = overview_prompt(frame, sheet.render(), self.passages(passages))
        draft = await self._write(
            prompt, OverviewDraft, self._checker(prompt), "overview"
        )
        model = repaired_fact(draft.business_model, self.book, self.latest)
        if model is None:
            raise ServiceError("Thesis overview could not be supported by its sources.")
        return BusinessOverview(
            business_model=model,
            how_it_makes_money=self._facts(draft.how_it_makes_money),
            strength=draft.strength,
            strength_reasons=self._facts(draft.strength_reasons),
        )

    async def changes(
        self, frame: CompanyFrame, sheet: FactSheet, new: list[str], letter: list[str]
    ) -> list[BusinessChange]:
        prompt = changes_prompt(
            frame, sheet.render(), self.passages(new), self.passages(letter)
        )
        draft = await self._write(
            prompt, ChangesDraft, self._checker(prompt), "changes"
        )
        return self._kept(draft.changes, prompt)

    async def catalysts(
        self,
        frame: CompanyFrame,
        sheet: FactSheet,
        changes: list[BusinessChange],
        passages: list[str],
        next_results: str,
    ) -> list[EconomicCatalyst]:
        prompt = catalysts_prompt(
            frame,
            sheet.render(),
            _changes_text(changes),
            self.passages(passages),
            next_results,
        )
        earlier = [(c.title, c.fact) for c in changes]

        def problems(draft: CatalystsDraft) -> list[str]:
            found = self._checker(prompt)(draft)
            for row in draft.catalysts:
                if not any(r.startswith("E") for r in row.fact.refs):
                    found.append(f"'{row.title}': cite the passage that announces it")
                if (same := repeated(row.fact, earlier)) is not None:
                    found.append(
                        f"'{row.title}' repeats the change '{same}'; a catalyst is a "
                        "coming event, so name what is still ahead or leave it out"
                    )
                if passed(row.timing, frame.as_of):
                    found.append(
                        f"'{row.title}': its timing lies in the past; say what is "
                        "still to come, or leave it out"
                    )
            return found

        draft = await self._write(prompt, CatalystsDraft, problems, "catalysts")
        return self._kept(
            [
                c
                for c in draft.catalysts
                if any(r.startswith("E") for r in c.fact.refs)
                and repeated(c.fact, earlier) is None
            ],
            prompt,
        )

    async def plans(
        self,
        frame: CompanyFrame,
        sheet: FactSheet,
        letter: LetterFigures,
        passages: list[str],
    ) -> list[ManagementPlan]:
        prompt = plans_prompt(
            frame,
            sheet.render("results", "lines", "cash", "measures"),
            outlook_text(letter),
            self.passages(passages),
        )
        draft = await self._write(prompt, PlansDraft, self._checker(prompt), "plans")
        plans = []
        for row in draft.plans:
            plan = repaired_fact(row.plan, self.book, self.latest)
            if plan is None:
                self.notes.append(f"plans: dropped '{row.plan.text[:60]}'")
                continue
            plans.append(
                ManagementPlan(
                    id=f"M{len(plans) + 1}",
                    plan=plan,
                    target=repaired_reading(
                        row.target, self._source(row) or prompt, self.latest
                    )
                    if row.target
                    else None,
                    progress=repaired_fact(row.progress, self.book, self.latest)
                    if row.progress
                    else None,
                )
            )
        return plans

    async def risks(
        self,
        frame: CompanyFrame,
        sheet: FactSheet,
        changes: list[BusinessChange],
        catalysts: list[EconomicCatalyst],
        plans: list[ManagementPlan],
        passages: list[str],
    ) -> list[EconomicRisk]:
        prompt = risks_prompt(
            frame,
            sheet.render(),
            _changes_text(changes),
            _plans_text(plans),
            self.passages(passages),
        )
        ids = {p.id for p in plans}
        earlier = [(c.title, c.fact) for c in [*changes, *catalysts]]

        def problems(draft: RisksDraft) -> list[str]:
            found = self._checker(prompt)(draft)
            for row in draft.risks:
                if (same := repeated(row.fact, earlier)) is not None:
                    found.append(
                        f"'{row.title}' repeats '{same}' from above; give the "
                        "evidence of the danger itself, or leave it out"
                    )
                if row.threatens_plan is not None and row.threatens_plan not in ids:
                    found.append(f"'{row.title}': {row.threatens_plan} is not a plan")
                if row.source == "management" and not any(
                    r.startswith("E") for r in row.fact.refs
                ):
                    found.append(
                        f"'{row.title}': cite the passage where management names "
                        "it, or use our_analysis"
                    )
            return found

        draft = await self._write(prompt, RisksDraft, problems, "risks")
        risks = []
        fresh = [r for r in draft.risks if repeated(r.fact, earlier) is None]
        for row in self._kept(fresh, prompt):
            cites_passage = any(r.startswith("E") for r in row.fact.refs)
            risks.append(
                row.model_copy(
                    update={
                        "threatens_plan": row.threatens_plan
                        if row.threatens_plan in ids
                        else None,
                        "source": row.source if cites_passage else "our_analysis",
                    }
                )
            )
        return risks

    async def conclusions(
        self,
        frame: CompanyFrame,
        sheet: FactSheet,
        analysis: str,
        candidates: list[WatchCandidate],
        report: NextReport | None,
    ) -> tuple[list[str], list[Uncertainty], list[WatchItem]]:
        menu = "\n\n".join(_menu(c) for c in candidates)
        when = f"{report.when} {report.where}" if report else "not known"
        prompt = conclusions_prompt(frame, analysis, sheet.render(), menu, when)
        bars = {b.id: (c, b) for c in candidates for b in c.bars}

        def problems(draft: ConclusionsDraft) -> list[str]:
            found: list[str] = []
            for text in draft.in_short:
                found += reading_problems("in_short", text, prompt, self.latest)
            seen = analysis + "".join(
                f"[{', '.join(u.why_open.refs)}]" for u in draft.uncertainties
            )
            for ref, text in sheet.tensions:
                if not re.search(rf"\b{ref}\b", seen):
                    found.append(f"nobody explains {ref}: {text}")
            used: set[str] = set()
            for number, row in enumerate(draft.uncertainties, 1):
                name = f"question {number}"
                found += fact_problems(
                    f"{name} why_open", row.why_open, self.book, self.latest
                )
                found += self._anchor_problems(name, row)
                source = self._test_source(row, bars, report)
                for key in ("question", "reading", "if_holds", "if_breaks"):
                    found += reading_problems(
                        f"{name} {key}", getattr(row, key), source, self.latest
                    )
                found += _test_problems(name, row, bars, used, self.book)
            if sum(row.bar is None for row in draft.uncertainties) > 1:
                found.append("at most one question may be tested by an event")
            return found

        draft = await self._write(prompt, ConclusionsDraft, problems, "conclusions")
        short = [
            t for s in draft.in_short if (t := repaired_reading(s, prompt, self.latest))
        ]
        uncertainties, watch = [], []
        used: set[str] = set()
        for number, row in enumerate(draft.uncertainties, 1):
            if _test_problems(f"question {number}", row, bars, used, self.book):
                self.notes.append(f"dropped question {number}: no valid test")
                continue
            made = self._test(row, bars, report)
            if made is None:
                self.notes.append(f"dropped question {number}: unsupported text")
                continue
            uncertainties.append(made[0])
            watch.append(made[1])
        return short, uncertainties, watch

    def _test_source(
        self, row: UncertaintyDraft, bars, report: NextReport | None
    ) -> str:
        """What a question's own words may rest on: its facts, its threshold, and
        the date of the report that answers it."""
        parts = [self.book.text([*row.why_open.refs, *row.event_refs])]
        parts.append(row.why_open.text)
        if report is not None:
            parts.append(report.when)
        if row.bar in bars:
            candidate, bar = bars[row.bar]
            parts += [candidate.level, bar.text, self.book.text(candidate.refs)]
        return "\n".join(parts)

    def _test(
        self, row: UncertaintyDraft, bars, report: NextReport | None
    ) -> tuple[Uncertainty, WatchItem] | None:
        source = self._test_source(row, bars, report)
        why = repaired_fact(row.why_open, self.book, self.latest)
        texts = {
            key: repaired_reading(getattr(row, key), source, self.latest)
            for key in ("question", "reading", "if_holds", "if_breaks")
        }
        if why is None or any(t is None for t in texts.values()):
            return None
        question = texts["question"] or ""
        if row.bar is not None:
            candidate, bar = bars[row.bar]
            holds, breaks = _sides(candidate, bar, row.holds_when)
            threshold = f"{holds}: the reading holds. {breaks}: it breaks."
            item = WatchItem(
                question=question,
                measure=candidate.measure,
                level=candidate.level,
                threshold=threshold,
                if_holds=texts["if_holds"] or "",
                if_breaks=texts["if_breaks"] or "",
                when=report.when if report else "With the next results.",
                where=report.where if report else "The next results letter.",
                refs=list(candidate.refs),
            )
        else:
            event = clean(row.event or "")
            period = report.period if report else "next"
            happens = f"It happens: {event}"
            not_yet = f"It has not happened by the {period} results: {event}"
            holds, breaks = (
                (happens, not_yet)
                if row.holds_when == "happens"
                else (not_yet, happens)
            )
            item = WatchItem(
                question=question,
                measure=event,
                level="An event, not a number.",
                threshold=f"{holds}: the reading holds. Otherwise it breaks.",
                if_holds=texts["if_holds"] or "",
                if_breaks=texts["if_breaks"] or "",
                when="No date is known unless the filing gives one.",
                where="An 8-K when it happens, otherwise the legal or "
                "commitments notes of the next 10-Q or 10-K.",
                refs=[r for r in row.event_refs if self.book.get(r)],
            )
        uncertainty = Uncertainty(
            question=question,
            why_open=why,
            reading=texts["reading"] or "",
            holds_if=f"{holds}.",
            breaks_if=f"{breaks}.",
        )
        return uncertainty, item

    def passages(self, refs: Iterable[str]) -> str:
        rows = []
        for ref in refs:
            item = self.book.get(ref)
            if item is not None:
                rows.append(f"[{ref}] ({item.where}) {item.text}")
        return "\n\n".join(rows)

    async def _write[T: BaseModel](
        self,
        prompt: str,
        schema: type[T],
        problems: Callable[[T], list[str]],
        stage: str,
        *,
        llm: BaseChatModelClient | None = None,
    ) -> T:
        result = await generate_checked(
            llm or self.llm,
            prompt,
            schema,
            problems,
            retry_prompt,
            stage=stage,
            policy=self.policy,
            # The copier's prompts carry their own short instructions.
            system=None if llm is not None else SYSTEM,
        )
        self.notes += result.notes
        return result.draft

    def _checker(self, prompt: str) -> Callable[[BaseModel], list[str]]:
        """Walk a draft: facts against their refs, readings against their facts.

        A reading may use the numbers of the facts its own item cites; an item
        without facts falls back to the whole prompt.
        """

        def walk(value: object, name: str, source: str) -> list[str]:
            if isinstance(value, Fact):
                return fact_problems(name, value, self.book, self.latest)
            found: list[str] = []
            if isinstance(value, list):
                for item in value:
                    label = getattr(item, "title", None) or name
                    found += walk(item, f"'{label}'" if label != name else name, source)
            elif isinstance(value, BaseModel):
                local = self._source(value) or source
                found += self._anchor_problems(name or "item", value)
                for key in type(value).model_fields:
                    child = getattr(value, key)
                    if isinstance(child, str) and key in _READINGS:
                        found += reading_problems(
                            f"{name} {key}",
                            child,
                            local,
                            self.latest,
                            dates=key != "timing",
                        )
                    else:
                        found += walk(child, name if name else key, local)
            return found

        return lambda draft: walk(draft, "", prompt)

    def _anchor_problems(self, name: str, row: BaseModel) -> list[str]:
        """A reading on cash or leadership must cite the fact that sums it up.

        Read from one line, buybacks above free cash flow look like a cash
        squeeze, and an interim chief executive looks like the current one.
        """
        facts = _facts_of(row)
        if not facts:
            return []
        cited = {r for f in facts for r in f.refs}
        words = " ".join(
            [f.text for f in facts]
            + [
                getattr(row, k)
                for k in type(row).model_fields
                if k in _READINGS and isinstance(getattr(row, k), str)
            ]
        )
        problems = []
        for topic, pattern in _ANCHORED.items():
            ref = self.anchors.get(topic)
            if ref and ref not in cited and pattern.search(words):
                problems.append(f"{name}: {_ANCHOR_WHY[topic]}; cite {ref} as well")
        return problems

    def _source(self, row: BaseModel) -> str | None:
        """The references and sentences of the facts an item cites."""
        facts = _facts_of(row)
        if not facts:
            return None
        refs = dict.fromkeys(r for f in facts for r in f.refs)
        return "\n".join([self.book.text(refs), *(f.text for f in facts)])

    def _facts(self, facts: list[Fact]) -> list[Fact]:
        kept = [
            f for fact in facts if (f := repaired_fact(fact, self.book, self.latest))
        ]
        if len(kept) < len(facts):
            self.notes.append(f"dropped {len(facts) - len(kept)} unsupported facts")
        return kept

    def _kept[T: BaseModel](self, rows: list[T], prompt: str) -> list[T]:
        """Rows whose fact and required readings survive the repair."""
        result: list[T] = []
        for row in rows:
            source = self._source(row) or prompt
            update: dict[str, object] = {}
            lost = None
            for key in type(row).model_fields:
                value = getattr(row, key)
                if isinstance(value, Fact):
                    fixed: object = repaired_fact(value, self.book, self.latest)
                elif isinstance(value, str) and key in _READINGS:
                    fixed = repaired_reading(
                        value, source, self.latest, dates=key != "timing"
                    )
                else:
                    continue
                if fixed is None:
                    lost = key
                    break
                update[key] = fixed
            if lost is None:
                result.append(row.model_copy(update=update))
            else:
                name = getattr(row, "title", None) or getattr(row, "question", "item")
                self.notes.append(f"dropped '{name}': unsupported {lost}")
        return result


_ANCHORED = {
    "cash": re.compile(
        r"\b(?:liquidity|cash (?:reserves?|position|pile|balance|cushion)|"
        r"shrinking cash|cash (?:is )?shrink\w*|raise (?:more )?(?:debt|capital|"
        r"funds|money)|funding (?:need|gap|pressure|strain)|cash[- ]flow strain|"
        r"(?:borrow|debt) to fund)\b",
        re.IGNORECASE,
    ),
    "leadership": re.compile(
        r"\b(?:CEO|chief executive|interim|resign\w*|reinstat\w*|leadership)\b",
        re.IGNORECASE,
    ),
}
_ANCHOR_WHY = {
    "cash": "a reading on cash or funding needs every source and use of cash",
    "leadership": "a reading on leadership needs the changes in order and why",
}


def _facts_of(row: BaseModel) -> list[Fact]:
    facts: list[Fact] = []
    for key in type(row).model_fields:
        value = getattr(row, key)
        if isinstance(value, Fact):
            facts.append(value)
        elif isinstance(value, list):
            facts += [v for v in value if isinstance(v, Fact)]
    return facts


def _menu(candidate: WatchCandidate) -> str:
    bars = "\n".join(
        f"  - {b.id}: {b.text}"
        + (f" (outside: {b.outside} management's forecast)" if b.outside else "")
        for b in candidate.bars
    )
    return f"- {candidate.id}: {candidate.measure}. {candidate.level}\n{bars}"


def _sides(candidate: WatchCandidate, bar: Bar, holds_when: str) -> tuple[str, str]:
    above = f"{candidate.measure} at or above {bar.text}"
    below = f"{candidate.measure} below {bar.text}"
    return (above, below) if holds_when == "at_or_above" else (below, above)


def _test_problems(
    name: str, row: UncertaintyDraft, bars, used: set[str], book: ReferenceBook
) -> list[str]:
    """A question needs exactly one test: a threshold and a side, or an event.

    The reading must point the way its test says it holds, and a reading that
    beats management's own forecast needs a passage that says why.
    """
    if row.bar is not None:
        if row.bar not in bars:
            return [f"{name}: {row.bar} is not a threshold in the list"]
        if row.holds_when not in ("at_or_above", "below"):
            return [f"{name}: with a threshold, holds_when is at_or_above or below"]
        candidate, bar = bars[row.bar]
        if candidate.id in used:
            return [f"{name}: {candidate.id} already tests another question"]
        used.add(candidate.id)
        found = _direction_problems(name, row, candidate, bar)
        against = {"at_or_above": "above", "below": "below"}[row.holds_when]
        if bar.outside == against and not any(
            r.startswith("E") and book.get(r) for r in row.why_open.refs
        ):
            found.append(
                f"{name}: holding {against} {bar.text} means beating management's "
                "own forecast; cite in why_open the passage that gives a reason, or "
                "test against the forecast"
            )
        return found
    if row.holds_when not in ("happens", "does_not_happen"):
        return [f"{name}: with an event, holds_when is happens or does_not_happen"]
    if not row.event or not [r for r in row.event_refs if book.get(r)]:
        return [f"{name}: an event needs its description and refs"]
    return []


def _direction_problems(
    name: str, row: UncertaintyDraft, candidate: WatchCandidate, bar: Bar
) -> list[str]:
    """Each sentence about the measure must point the way its side of the test does.

    The reading and ``if_holds`` describe the side where it holds, ``if_breaks``
    the other one. A sentence with words both ways, or none, is left alone.
    """
    up = row.holds_when == "at_or_above"
    sides = (("reading", up), ("if_holds", up), ("if_breaks", not up))
    topic = _topic(candidate.measure)
    problems = []
    for key, rises in sides:
        for sentence in re.split(r"(?<=[.!?;])\s+", getattr(row, key)):
            if topic and not topic & _content(sentence):
                continue
            way = _way(sentence)
            if way is not None and way != rises:
                wanted = "at or above" if rises else "below"
                said = "a rise" if way else "a fall"
                problems.append(
                    f"{name} {key}: it describes {said} in {candidate.measure}, but "
                    f"this side of the test is {wanted} {bar.text}; swap holds_when "
                    "or rewrite it"
                )
                break
    words = set(re.findall(r"\b(?:zero|negative|positive|break-even)\b", row.question))
    if words and not re.search(r"(?:\+0\.0%|\$0\b|break-even)", bar.text):
        problems.append(
            f"{name}: the question asks about {', '.join(sorted(words))}, but the "
            f"threshold is {bar.text}; ask what the threshold can answer"
        )
    return problems


_UP = re.compile(
    r"\b(?:above|higher|rises?|rising|rose|grows?|grew|exceeds?|exceeding|"
    r"accelerat\w*|faster|increases?|increasing|improv\w*|beats?|expands?|widens?)\b",
    re.IGNORECASE,
)
_DOWN = re.compile(
    r"\b(?:below|lower|declines?|declining|falls?|falling|fell|drops?|dropping|"
    r"slow\w*|decelerat\w*|shrinks?|decreas\w*|weaken\w*|contracts?|narrows?|"
    r"misses)\b",
    re.IGNORECASE,
)


def _way(sentence: str) -> bool | None:
    """True for a rise, False for a fall, None when it says both or neither."""
    rises, falls = bool(_UP.search(sentence)), bool(_DOWN.search(sentence))
    return rises if rises != falls else None


def _topic(measure: str) -> set[str]:
    """The words that name a measure: "take", "rate" in "Take rate in Q4 FY2026"."""
    head = re.split(r"\b(?:in|growth|profit)\b", measure.lower())[0]
    return _content(head) - {"revenue"} or _content(head)


def repeated(fact: Fact, earlier: list[tuple[str, Fact]]) -> str | None:
    """The title of an earlier item that states the same thing."""
    words = _content(fact.text)
    for title, other in earlier:
        theirs = _content(other.text)
        if words and theirs and len(words & theirs) / len(words | theirs) >= _REPEAT:
            return title
    return None


def _content(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9.$%]+", text.lower()) if w not in _COMMON}


def passed(timing: str, today: date) -> bool:
    """Every date in it is before today, and nothing says what is still ahead."""
    dates = []
    for match in _DATE.finditer(timing):
        iso_year, iso_month, iso_day, month, day, year = match.groups()
        if iso_year:
            dates.append(date(int(iso_year), int(iso_month), int(iso_day or 28)))
        else:
            number = _MONTHS.index(month.lower()) + 1
            dates.append(date(int(year), number, int(day or 28)))
    return bool(dates) and max(dates) < today and not _AHEAD.search(timing)


def outlook_text(letter: LetterFigures) -> str:
    rows = [
        f"- {o.item.measure}, {o.item.period}: {amount_range(o.item)}"
        for o in letter.outlook
    ]
    rows += [f"- Last time: {check.text}" for check in letter.checks]
    return "\n".join(rows) or "(the letter gives no numeric forecast)"


def _sourced(fact: Fact) -> str:
    return f"{fact.text} [{', '.join(fact.refs)}]"


def _changes_text(changes: list[BusinessChange]) -> str:
    return "\n".join(
        f"- {c.title}: {_sourced(c.fact)} Our reading: {c.meaning}" for c in changes
    )


def _plans_text(plans: list[ManagementPlan]) -> str:
    rows = []
    for plan in plans:
        progress = f" So far: {_sourced(plan.progress)}" if plan.progress else ""
        rows.append(f"- {plan.id}: {_sourced(plan.plan)}{progress}")
    return "\n".join(rows) or "(no concrete plan was found)"


def analysis_text(
    overview: BusinessOverview,
    changes: list[BusinessChange],
    catalysts: list[EconomicCatalyst],
    plans: list[ManagementPlan],
    risks: list[EconomicRisk],
) -> str:
    """Everything found so far, for the last step."""
    reasons = " ".join(_sourced(f) for f in overview.strength_reasons)
    moves = "\n".join(
        f"- {c.title} ({c.direction.replace('_', ' ')}): {_sourced(c.fact)} {c.effect}"
        for c in catalysts
    )
    dangers = "\n".join(
        f"- {r.title}"
        + (f" (threatens {r.threatens_plan})" if r.threatens_plan else "")
        + f": {_sourced(r.fact)} {r.effect}"
        for r in risks
    )
    return (
        f"Business: {overview.business_model.text} Strength: {overview.strength}. "
        f"{reasons}\n\nChanges\n{_changes_text(changes)}\n\nCatalysts\n{moves}\n\n"
        f"Plans\n{_plans_text(plans)}\n\nRisks\n{dangers}"
    )
