"""The model steps: build a prompt, check the draft, turn it into the contract.

Each step sees the figures it needs and the results of the steps before it, so
risks can name the plan they threaten and the conclusions can rest on everything.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field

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
from app.workflows.asset_thesis.economic.watch import NextReport, WatchCandidate
from app.workflows.asset_thesis.prompts.economic import (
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
)


@dataclass
class SectionWriter:
    llm: BaseChatModelClient
    copier: BaseChatModelClient
    book: ReferenceBook
    policy: GenerationPolicy
    notes: list[str] = field(default_factory=list)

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
        model = repaired_fact(draft.business_model, self.book)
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
        self, frame: CompanyFrame, sheet: FactSheet, changes, passages: list[str]
    ) -> list[EconomicCatalyst]:
        prompt = catalysts_prompt(
            frame,
            sheet.render(),
            _changes_text(changes),
            self.passages(passages),
        )

        def problems(draft: CatalystsDraft) -> list[str]:
            found = self._checker(prompt)(draft)
            for row in draft.catalysts:
                if not any(r.startswith("E") for r in row.fact.refs):
                    found.append(f"'{row.title}': cite the passage that announces it")
            return found

        draft = await self._write(prompt, CatalystsDraft, problems, "catalysts")
        return self._kept(
            [c for c in draft.catalysts if any(r.startswith("E") for r in c.fact.refs)],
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
            plan = repaired_fact(row.plan, self.book)
            if plan is None:
                self.notes.append(f"plans: dropped '{row.plan.text[:60]}'")
                continue
            plans.append(
                ManagementPlan(
                    id=f"M{len(plans) + 1}",
                    plan=plan,
                    target=repaired_reading(row.target, prompt) if row.target else None,
                    progress=repaired_fact(row.progress, self.book)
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

        def problems(draft: RisksDraft) -> list[str]:
            found = self._checker(prompt)(draft)
            for row in draft.risks:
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
        for row in self._kept(draft.risks, prompt):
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
        menu = listed((c.id, f"{c.measure}. {c.level}") for c in candidates)
        when = f"{report.when} {report.where}" if report else "not known"
        prompt = conclusions_prompt(frame, analysis, sheet.render(), menu, when)
        by_id = {c.id: c for c in candidates}

        def problems(draft: ConclusionsDraft) -> list[str]:
            found = self._checker(prompt)(draft)
            for text in draft.in_short:
                found += reading_problems("in_short", text, prompt)
            seen = analysis + "".join(
                f"[{', '.join(u.why_open.refs)}]" for u in draft.uncertainties
            )
            for ref, text in sheet.tensions:
                if not re.search(rf"\b{ref}\b", seen):
                    found.append(f"nobody explains {ref}: {text}")
            for row in draft.watch:
                if row.question > len(draft.uncertainties):
                    found.append(f"watch: there is no question {row.question}")
                if row.candidate is not None and row.candidate not in by_id:
                    found.append(f"watch: {row.candidate} is not in the list")
                if row.candidate is None and (row.event is None or not row.refs):
                    found.append("watch: an event needs its description and refs")
            if sum(row.candidate is None for row in draft.watch) > 1:
                found.append("watch: at most one event; choose from the list")
            return found

        draft = await self._write(prompt, ConclusionsDraft, problems, "conclusions")
        kept = self._kept(draft.uncertainties, prompt)
        short = [t for s in draft.in_short if (t := repaired_reading(s, prompt))]
        return (
            short,
            kept,
            self._watch(draft, {u.question for u in kept}, by_id, report, prompt),
        )

    def _watch(self, draft, questions, by_id, report, prompt) -> list[WatchItem]:
        items: list[WatchItem] = []
        used: set[str] = set()
        for row in draft.watch:
            better = repaired_reading(row.if_better, prompt)
            worse = repaired_reading(row.if_worse, prompt)
            refs = [r for r in row.refs if self.book.get(r)]
            candidate = by_id.get(row.candidate or "")
            asked = draft.uncertainties[: row.question]
            question = asked[-1].question if len(asked) == row.question else None
            if question not in questions:
                question = None
            if better is None or worse is None:
                self.notes.append("watch: dropped an item with unsupported meaning")
                continue
            if candidate is not None and candidate.id not in used and report:
                used.add(candidate.id)
                items.append(
                    WatchItem(
                        question=question,
                        measure=candidate.measure,
                        level=candidate.level,
                        if_better=better,
                        if_worse=worse,
                        when=report.when,
                        where=report.where,
                        refs=list(candidate.refs),
                    )
                )
            elif candidate is None and row.event and refs:
                items.append(
                    WatchItem(
                        question=question,
                        measure=clean(row.event),
                        level="An event, not a number.",
                        if_better=better,
                        if_worse=worse,
                        when="No date is known unless the filing gives one.",
                        where="An 8-K when it happens, otherwise the legal or "
                        "commitments notes of the next 10-Q or 10-K.",
                        refs=refs,
                    )
                )
        return items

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
        )
        self.notes += result.notes
        return result.draft

    def _checker(self, prompt: str) -> Callable[[BaseModel], list[str]]:
        """Walk a draft: facts against their refs, readings against the prompt."""

        def walk(value: object, name: str) -> list[str]:
            if isinstance(value, Fact):
                return fact_problems(name, value, self.book)
            found: list[str] = []
            if isinstance(value, list):
                for item in value:
                    label = getattr(item, "title", None) or name
                    found += walk(item, f"'{label}'" if label != name else name)
            elif isinstance(value, BaseModel):
                for key in type(value).model_fields:
                    child = getattr(value, key)
                    if isinstance(child, str) and key in _READINGS:
                        found += reading_problems(f"{name} {key}", child, prompt)
                    else:
                        found += walk(child, name if name else key)
            return found

        return lambda draft: walk(draft, "")

    def _facts(self, facts: list[Fact]) -> list[Fact]:
        kept = [f for fact in facts if (f := repaired_fact(fact, self.book))]
        if len(kept) < len(facts):
            self.notes.append(f"dropped {len(facts) - len(kept)} unsupported facts")
        return kept

    def _kept[T: BaseModel](self, rows: list[T], prompt: str) -> list[T]:
        """Rows whose fact and required readings survive the repair."""
        result: list[T] = []
        for row in rows:
            update: dict[str, object] = {}
            lost = None
            for key in type(row).model_fields:
                value = getattr(row, key)
                if isinstance(value, Fact):
                    fixed: object = repaired_fact(value, self.book)
                elif isinstance(value, str) and key in _READINGS:
                    fixed = repaired_reading(value, prompt)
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
