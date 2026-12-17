"""T4 Thesis Risks & Invalidation.

retrieve_risks → generate_risks → [retrieve_requested → regenerate_risks] →
finalize_risks. The bracketed round runs at most once, only when the first
answer asks for evidence and the search adds excerpts to the prompt: it is the
only analytical loop in Thesis v1.
"""

import logging
from datetime import datetime
from typing import Literal, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.asset_thesis.analysis import (
    SectionContext,
    build_registry,
    build_section_context,
    finalize_exposure,
    pack_section,
    unsupported_in,
)
from app.agents.asset_thesis.evidence import PromptEvidence
from app.agents.asset_thesis.generation import GenerationPolicy, generate_section
from app.agents.asset_thesis.rag.context_builder import SecFilingContextBuilder
from app.agents.asset_thesis.risks.draft import (
    RiskDraft,
    RisksDraft,
    RisksWithRequestDraft,
)
from app.agents.asset_thesis.section_retrieval import SectionRetriever, merge_bundles
from app.agents.asset_thesis.state import PreparedThesisData, ThesisRisksState
from app.domain.schemas.asset_thesis import (
    ConsensusFigure,
    GuidanceItem,
    ThesisAssetOverview,
    ThesisClaim,
    ThesisEvidence,
    ThesisRisk,
    ThesisRisksAndInvalidation,
    referenced_evidence_ids,
)
from app.llm.base import BaseChatModelClient
from app.llm.prompts.thesis_risks_prompt_builder import ThesisRisksPromptBuilder

logger = logging.getLogger(__name__)
_STAGE = "risks"


class _RisksState(TypedDict, total=False):
    asset: str
    research_id: str
    as_of: datetime
    prepared_data: PreparedThesisData
    asset_overview: ThesisAssetOverview
    consensus: list[ConsensusFigure]
    guidance: list[GuidanceItem]
    context: SectionContext
    requested_context: SectionContext | None
    draft: RisksDraft
    result: ThesisRisksAndInvalidation
    evidence: list[ThesisEvidence]
    dropped_claims: list[str]


class ThesisRisksGraph:
    def __init__(
        self,
        retriever: SectionRetriever,
        packer: SecFilingContextBuilder,
        prompts: ThesisRisksPromptBuilder,
        llm: BaseChatModelClient,
        *,
        policy: GenerationPolicy,
    ) -> None:
        self._retriever = retriever
        self._packer = packer
        self._prompts = prompts
        self._llm = llm
        self._policy = policy
        graph = StateGraph(_RisksState)
        graph.add_node("retrieve_risks", self.retrieve_risks)
        graph.add_node("generate_risks", self.generate_risks)
        graph.add_node("retrieve_requested", self.retrieve_requested)
        graph.add_node("regenerate_risks", self.regenerate_risks)
        graph.add_node("finalize_risks", self.finalize_risks)
        graph.add_edge(START, "retrieve_risks")
        graph.add_edge("retrieve_risks", "generate_risks")
        graph.add_conditional_edges(
            "generate_risks",
            self.route_request,
            {"retrieve": "retrieve_requested", "finalize": "finalize_risks"},
        )
        graph.add_conditional_edges(
            "retrieve_requested",
            self.route_regeneration,
            {"regenerate": "regenerate_risks", "finalize": "finalize_risks"},
        )
        graph.add_edge("regenerate_risks", "finalize_risks")
        graph.add_edge("finalize_risks", END)
        self.graph = graph.compile()

    async def ainvoke(self, state: ThesisRisksState) -> ThesisRisksState:
        output = await self.graph.ainvoke(state)
        return {
            "result": output["result"],
            "evidence": output.get("evidence", []),
            "dropped_claims": output.get("dropped_claims", []),
        }

    async def retrieve_risks(self, state: _RisksState) -> _RisksState:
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
            "thesis.risks.retrieved asset=%s excerpts=%d",
            state["asset"],
            len(context.packed.citations) if context.packed else 0,
        )
        return {"context": context}

    async def generate_risks(self, state: _RisksState) -> _RisksState:
        generation = await self._generate(state["context"], RisksWithRequestDraft)
        return {"draft": generation.draft, "dropped_claims": generation.notes}

    def route_request(self, state: _RisksState) -> Literal["retrieve", "finalize"]:
        draft = state["draft"]
        if (
            isinstance(draft, RisksWithRequestDraft)
            and draft.evidence_request
            and state["context"].bundle is not None
        ):
            return "retrieve"
        return "finalize"

    async def retrieve_requested(self, state: _RisksState) -> _RisksState:
        draft = state["draft"]
        assert isinstance(draft, RisksWithRequestDraft) and draft.evidence_request
        request = draft.evidence_request
        context = state["context"]
        corpus = state["prepared_data"].filings_index
        assert context.bundle is not None and corpus is not None
        extra = await self._retriever.retrieve(
            questions=(request,),
            asset=state["asset"],
            research_id=state["research_id"],
            as_of=state["as_of"],
            corpus=corpus,
        )
        # Interleaved by rank, so the requested excerpts compete for the budget
        # with the original ones instead of only filling what is left.
        requested = pack_section(
            self._packer,
            self._prompts.follow_up_prompt(context.prompt, request),
            merge_bundles([context.bundle, extra]),
            facts=context.facts,
            computed_percentages=context.computed_percentages,
        )
        before = set(context.packed.included_chunk_ids) if context.packed else set()
        after = set(requested.packed.included_chunk_ids) if requested.packed else set()
        added = len(after - before)
        logger.info(
            "thesis.risks.evidence_request asset=%s added_excerpts=%d request=%r",
            state["asset"],
            added,
            request,
        )
        if not added:
            return {
                "requested_context": None,
                "dropped_claims": [
                    *state.get("dropped_claims", []),
                    f"{_STAGE}: evidence request '{request}' found no new excerpts; "
                    "kept the first answer",
                ],
            }
        return {
            "requested_context": requested,
            "dropped_claims": [
                *state.get("dropped_claims", []),
                f"{_STAGE}: evidence request '{request}' added {added} excerpts; "
                "regenerated once",
            ],
        }

    def route_regeneration(
        self, state: _RisksState
    ) -> Literal["regenerate", "finalize"]:
        return "regenerate" if state.get("requested_context") else "finalize"

    async def regenerate_risks(self, state: _RisksState) -> _RisksState:
        context = state["requested_context"]
        assert context is not None
        generation = await self._generate(context, RisksDraft)
        return {
            "context": context,
            "draft": generation.draft,
            "dropped_claims": [*state.get("dropped_claims", []), *generation.notes],
        }

    async def finalize_risks(self, state: _RisksState) -> _RisksState:
        allowed = set(state["context"].allowed_percentages)
        draft = state["draft"]
        notes: list[str] = []
        kept_risks: list[RiskDraft] = []
        for item in draft.risks:
            bad = unsupported_in(
                [
                    item.observable_risk,
                    item.open_question,
                    item.exposure.basis,
                    *item.exposure.undisclosed,
                    *(signal.signal for signal in item.invalidation_signals),
                ],
                allowed,
            )
            if bad:
                notes.append(
                    f"dropped risk '{item.observable_risk[:80]}' with unsupported "
                    "percentage " + ", ".join(f"{value:g}%" for value in bad)
                )
                continue
            kept_risks.append(item)
        kept_gaps: list[ThesisClaim] = []
        for claim in draft.thesis_gaps:
            bad = unsupported_in([claim.text], allowed)
            if bad:
                notes.append(
                    "dropped thesis gap with unsupported percentage "
                    + ", ".join(f"{value:g}%" for value in bad)
                )
                continue
            kept_gaps.append(claim)

        resolved, cited, resolve_notes = self._registry(state["context"]).resolve(
            RisksDraft(risks=kept_risks, thesis_gaps=kept_gaps)
        )
        notes.extend(resolve_notes)
        exposure_map = state["asset_overview"].exposure_map
        market = state["prepared_data"].market_data
        next_earnings = (
            market.next_earnings.event_date
            if market is not None and market.next_earnings is not None
            else None
        )
        risks: list[ThesisRisk] = []
        for item in resolved.risks:
            label = f"risk '{item.observable_risk[:80]}'"
            missing = [
                name
                for name, value in (
                    ("supplied evidence", item.evidence_ids),
                    ("affected items", item.affected_items),
                    ("invalidation signals", item.invalidation_signals),
                )
                if not value
            ]
            if missing:
                notes.append(f"dropped {label}: no {', no '.join(missing)}")
                continue
            exposure, exposure_notes = finalize_exposure(item.exposure, exposure_map)
            notes.extend(f"{label}: {note}" for note in exposure_notes)
            risks.append(
                ThesisRisk(
                    observable_risk=item.observable_risk,
                    open_question=item.open_question,
                    affected_items=list(dict.fromkeys(item.affected_items)),
                    exposure=exposure,
                    invalidation_signals=[
                        signal.finalize(next_earnings)
                        for signal in item.invalidation_signals
                    ],
                    evidence_ids=item.evidence_ids,
                )
            )
        result = ThesisRisksAndInvalidation(
            risks=risks, thesis_gaps=resolved.thesis_gaps
        )
        cited_ids = referenced_evidence_ids(result)
        logger.info(
            "thesis.risks.done asset=%s risks=%d gaps=%d dropped=%d",
            state["asset"],
            len(risks),
            len(result.thesis_gaps),
            len(notes),
        )
        return {
            "result": result,
            "evidence": [r for r in cited if r.evidence_id in cited_ids],
            "dropped_claims": [
                *state.get("dropped_claims", []),
                *(f"{_STAGE}: {note}" for note in notes),
            ],
        }

    async def _generate(self, context: SectionContext, schema: type[RisksDraft]):
        return await generate_section(
            self._llm,
            context.prompt.render(
                context.packed.formatted_context if context.packed else ""
            ),
            schema,
            self._registry(context),
            stage=_STAGE,
            policy=self._policy,
        )

    def _registry(self, context: SectionContext) -> PromptEvidence:
        return build_registry(
            context.packed,
            context.facts,
            retrieved_at=context.prompt.as_of,
            stage=_STAGE,
        )
