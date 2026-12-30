"""T3 Current Catalysts: retrieve_catalysts → generate_catalysts → finalize."""

import logging
import re
from datetime import date, datetime, timedelta
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import ValidationError

from app.domain.schemas.asset_thesis import (
    ConsensusFigure,
    GuidanceItem,
    MarketCalendarEvidence,
    ThesisAssetOverview,
    ThesisCatalyst,
    ThesisEvidence,
    ThesisExposure,
    referenced_evidence_ids,
)
from app.filings.context_builder import SecFilingContextBuilder
from app.grounding.generation import GenerationPolicy
from app.llm.base import BaseChatModelClient
from app.workflows.asset_thesis.analysis import (
    SectionContext,
    build_registry,
    build_section_context,
    finalize_exposure,
    unsupported_in,
)
from app.workflows.asset_thesis.catalysts.draft import CatalystDraft, CatalystsDraft
from app.workflows.asset_thesis.consensus.comparison import is_one_off
from app.workflows.asset_thesis.consensus.freshness import SCHEDULED_EARNINGS_TITLE
from app.workflows.asset_thesis.data_preparation.freshness import EASTERN
from app.workflows.asset_thesis.evidence import PromptEvidence
from app.workflows.asset_thesis.generation import generate_section
from app.workflows.asset_thesis.prompts.catalysts import (
    ThesisCatalystsPromptBuilder,
)
from app.workflows.asset_thesis.section_retrieval import SectionRetriever
from app.workflows.asset_thesis.state import PreparedThesisData, ThesisCatalystsState

logger = logging.getLogger(__name__)
_STAGE = "catalysts"
_CURRENT = timedelta(days=366)
_FUTURE_ON = re.compile(
    r"\bwill\b(?:(?!\bannounced\b)[^.;])*?(?P<phrase>,? (?:on|effective) "
    r"(?P<day>[A-Z][a-z]+ \d{1,2}, \d{4}))"
)


class _CatalystsState(TypedDict, total=False):
    asset: str
    research_id: str
    as_of: datetime
    prepared_data: PreparedThesisData
    asset_overview: ThesisAssetOverview
    consensus: list[ConsensusFigure]
    guidance: list[GuidanceItem]
    context: SectionContext
    draft: CatalystsDraft
    result: list[ThesisCatalyst]
    evidence: list[ThesisEvidence]
    dropped_claims: list[str]


class ThesisCatalystsGraph:
    def __init__(
        self,
        retriever: SectionRetriever,
        packer: SecFilingContextBuilder,
        prompts: ThesisCatalystsPromptBuilder,
        llm: BaseChatModelClient,
        *,
        policy: GenerationPolicy,
    ) -> None:
        self._retriever = retriever
        self._packer = packer
        self._prompts = prompts
        self._llm = llm
        self._policy = policy
        graph = StateGraph(_CatalystsState)
        graph.add_node("retrieve_catalysts", self.retrieve_catalysts)
        graph.add_node("generate_catalysts", self.generate_catalysts)
        graph.add_node("finalize_catalysts", self.finalize_catalysts)
        graph.add_edge(START, "retrieve_catalysts")
        graph.add_edge("retrieve_catalysts", "generate_catalysts")
        graph.add_edge("generate_catalysts", "finalize_catalysts")
        graph.add_edge("finalize_catalysts", END)
        self.graph = graph.compile()

    async def ainvoke(self, state: ThesisCatalystsState) -> ThesisCatalystsState:
        output = await self.graph.ainvoke(state)
        return {
            "result": output["result"],
            "evidence": output.get("evidence", []),
            "dropped_claims": output.get("dropped_claims", []),
        }

    async def retrieve_catalysts(self, state: _CatalystsState) -> _CatalystsState:
        context = await build_section_context(
            retriever=self._retriever,
            packer=self._packer,
            prompts=self._prompts,
            asset=state["asset"],
            research_id=state["research_id"],
            as_of=state["as_of"],
            prepared=state["prepared_data"],
            overview=state["asset_overview"],
            consensus=state.get("consensus", []),
            guidance=state.get("guidance", []),
        )
        logger.info(
            "thesis.catalysts.retrieved asset=%s excerpts=%d",
            state["asset"],
            len(context.packed.citations) if context.packed else 0,
        )
        return {"context": context}

    async def generate_catalysts(self, state: _CatalystsState) -> _CatalystsState:
        context = state["context"]
        generation = await generate_section(
            self._llm,
            context.prompt.render(
                context.packed.formatted_context if context.packed else ""
            ),
            CatalystsDraft,
            self._registry(state),
            stage=_STAGE,
            policy=self._policy,
        )
        return {"draft": generation.draft, "dropped_claims": generation.notes}

    async def finalize_catalysts(self, state: _CatalystsState) -> _CatalystsState:
        allowed = set(state["context"].allowed_percentages)
        notes: list[str] = []
        kept: list[CatalystDraft] = []
        for item in state["draft"].catalysts:
            bad = unsupported_in(
                [
                    item.title,
                    item.disclosed_event,
                    item.potential_business_impact,
                    item.horizon,
                    item.exposure.basis,
                    *item.exposure.undisclosed,
                ],
                allowed,
            )
            if bad:
                notes.append(
                    f"dropped catalyst '{item.title}' with unsupported percentage "
                    + ", ".join(f"{value:g}%" for value in bad)
                )
                continue
            kept.append(item)

        draft, cited, resolve_notes = self._registry(state).resolve(
            CatalystsDraft(catalysts=kept)
        )
        notes.extend(resolve_notes)
        records = {record.evidence_id: record for record in cited}
        exposure_map = state["asset_overview"].exposure_map
        catalysts: list[ThesisCatalyst] = []
        adjusted = {
            figure.item
            for figure in state.get("consensus", [])
            if figure.eps_basis == "adjusted"
        }
        for item in draft.catalysts:
            links = list(dict.fromkeys(item.linked_items))
            if item.status == "realized" and is_one_off(item.disclosed_event):
                kept_links = [link for link in links if link not in adjusted]
                if len(kept_links) < len(links):
                    notes.append(
                        f"catalyst '{item.title}': unlinked from adjusted EPS, "
                        "which leaves out one-off items"
                    )
                links = kept_links
            if not item.evidence_ids:
                notes.append(f"dropped catalyst '{item.title}': no supplied evidence")
                continue
            if _is_history(item, state["as_of"].date()):
                notes.append(
                    f"dropped catalyst '{item.title}': it happened on "
                    f"{item.event_date}, over a year before the research date"
                )
                continue
            exposure, exposure_notes = finalize_exposure(item.exposure, exposure_map)
            notes.extend(f"catalyst '{item.title}': {n}" for n in exposure_notes)
            first_filed = min(records[e].filed_on for e in item.evidence_ids)
            event, announced = _without_announcement_date(
                item.disclosed_event, first_filed
            )
            event_date = None if item.event_date in announced else item.event_date
            if announced:
                notes.append(
                    f"catalyst '{item.title}': removed the announcement date given "
                    "as the date of a future event"
                )
            try:
                catalysts.append(
                    ThesisCatalyst(
                        title=item.title,
                        disclosed_event=event,
                        disclosed_on=_disclosed_on(item.evidence_ids, records),
                        event_date=event_date,
                        status=item.status,
                        direction=item.direction,
                        potential_business_impact=item.potential_business_impact,
                        exposure=exposure,
                        linked_items=links,
                        horizon=item.horizon,
                        evidence_ids=item.evidence_ids,
                    )
                )
            except ValidationError as exc:
                notes.append(f"dropped catalyst '{item.title}': {exc.errors()[0]}")

        cited_ids = referenced_evidence_ids(catalysts)
        evidence: list[ThesisEvidence] = [
            record for record in cited if record.evidence_id in cited_ids
        ]
        market = state["prepared_data"].market_data
        if market is not None and market.next_earnings is not None:
            catalysts.append(
                _earnings_catalyst(market.next_earnings, state.get("consensus", []))
            )
            evidence.append(market.next_earnings)
        logger.info(
            "thesis.catalysts.done asset=%s catalysts=%d dropped=%d",
            state["asset"],
            len(catalysts),
            len(notes),
        )
        return {
            "result": catalysts,
            "evidence": evidence,
            "dropped_claims": [
                *state.get("dropped_claims", []),
                *(f"{_STAGE}: {note}" for note in notes),
            ],
        }

    def _registry(self, state: _CatalystsState) -> PromptEvidence:
        context = state["context"]
        return build_registry(
            context.packed, context.facts, retrieved_at=state["as_of"], stage=_STAGE
        )


def _is_history(item: CatalystDraft, as_of: date) -> bool:
    """A realized event is current for a year; later filings keep repeating it."""
    return (
        item.status == "realized"
        and item.event_date is not None
        and as_of - item.event_date > _CURRENT
    )


def _without_announcement_date(text: str, first_filed: date) -> tuple[str, list[date]]:
    """Cut a date of something that "will" happen when the filing is not older.

    "On October 28 the company announced its CFO will depart" was read as "will
    depart on October 28". The cut dates are returned.
    """
    cut: list[date] = []

    def check(match: re.Match[str]) -> str:
        try:
            day = datetime.strptime(match["day"], "%B %d, %Y").date()
        except ValueError:
            return match[0]
        if day > first_filed:
            return match[0]
        cut.append(day)
        return match[0].removesuffix(match["phrase"])

    return _FUTURE_ON.sub(check, text), cut


def _disclosed_on(evidence_ids: list[str], records: dict[str, ThesisEvidence]) -> date:
    """The latest filing date among the cited sources: the current disclosure."""
    return max(records[evidence_id].filed_on for evidence_id in evidence_ids)


def _earnings_catalyst(
    calendar: MarketCalendarEvidence, consensus: list[ConsensusFigure]
) -> ThesisCatalyst:
    """Built in code: the date is scheduled, its results are unknown.

    A report updates the current year's figures and usually the outlook, so it
    links every consensus item that exists.
    """
    linked = [figure.item for figure in consensus]
    return ThesisCatalyst(
        title=SCHEDULED_EARNINGS_TITLE,
        disclosed_event=(
            f"The {calendar.provider} market calendar lists the next earnings "
            f"report for {calendar.event_date}; companies confirm dates closer "
            "to the report."
        ),
        disclosed_on=calendar.observed_at.astimezone(EASTERN).date(),
        event_date=calendar.event_date,
        status="guided",
        direction="unclear",
        potential_business_impact=(
            "Reported results and any guidance will show whether results are "
            "tracking above, in line with, or below the analyst consensus."
        ),
        exposure=ThesisExposure(
            affected_business_line=None,
            materiality="undetermined",
            basis="The results are not known before the report.",
            undisclosed=["Results and guidance for the reported quarter."],
            evidence_ids=[calendar.evidence_id],
        ),
        linked_items=linked,
        horizon=f"Scheduled for {calendar.event_date}",
        evidence_ids=[calendar.evidence_id],
    )
