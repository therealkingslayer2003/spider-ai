"""T1 Asset Overview: retrieve_baseline → generate_overview → finalize_overview."""

import logging
from datetime import datetime
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from app.core.exceptions import ServiceError
from app.domain.schemas.asset_thesis import (
    CompanyFactEvidence,
    ThesisAssetOverview,
    ThesisEvidence,
    WorkingHypothesis,
)
from app.filings.context_builder import SecFilingContextBuilder
from app.filings.schemas import (
    FilingPackedContext,
)
from app.grounding.generation import GenerationPolicy
from app.grounding.numeric_check import (
    allowed_percentages,
    quarters_called_years,
    reversed_moves,
    unsupported_percentages,
)
from app.llm.base import BaseChatModelClient
from app.workflows.asset_snapshot.schemas import StockAssetSnapshot
from app.workflows.asset_thesis.claim_text import is_speculation
from app.workflows.asset_thesis.evidence import PromptEvidence
from app.workflows.asset_thesis.generation import generate_section
from app.workflows.asset_thesis.overview.draft import (
    AssetOverviewDraft,
    HypothesisDraft,
)
from app.workflows.asset_thesis.overview.exposure import build_exposure_map
from app.workflows.asset_thesis.overview.facts import build_facts_block, quarter_amounts
from app.workflows.asset_thesis.prompts.overview import (
    OverviewPrompt,
    ThesisOverviewPromptBuilder,
)
from app.workflows.asset_thesis.section_retrieval import SectionRetriever
from app.workflows.asset_thesis.state import (
    PreparedThesisData,
    ThesisAssetOverviewState,
)

logger = logging.getLogger(__name__)
_STAGE = "asset overview"


class _OverviewState(TypedDict, total=False):
    asset: str
    research_id: str
    as_of: datetime
    prepared_data: PreparedThesisData
    snapshot_context: StockAssetSnapshot
    facts: list[CompanyFactEvidence]
    prompt: OverviewPrompt
    packed: FilingPackedContext | None
    allowed_percentages: list[float]
    draft: AssetOverviewDraft
    result: ThesisAssetOverview
    evidence: list[ThesisEvidence]
    dropped_claims: list[str]


class ThesisAssetOverviewGraph:
    def __init__(
        self,
        retriever: SectionRetriever,
        packer: SecFilingContextBuilder,
        prompts: ThesisOverviewPromptBuilder,
        llm: BaseChatModelClient,
        *,
        policy: GenerationPolicy,
    ) -> None:
        self._retriever = retriever
        self._packer = packer
        self._prompts = prompts
        self._llm = llm
        self._policy = policy
        graph = StateGraph(_OverviewState)
        graph.add_node("retrieve_baseline", self.retrieve_baseline)
        graph.add_node("generate_overview", self.generate_overview)
        graph.add_node("finalize_overview", self.finalize_overview)
        graph.add_edge(START, "retrieve_baseline")
        graph.add_edge("retrieve_baseline", "generate_overview")
        graph.add_edge("generate_overview", "finalize_overview")
        graph.add_edge("finalize_overview", END)
        self.graph = graph.compile()

    async def ainvoke(
        self, state: ThesisAssetOverviewState
    ) -> ThesisAssetOverviewState:
        output = await self.graph.ainvoke(state)
        return {
            "result": output["result"],
            "evidence": output.get("evidence", []),
            "dropped_claims": output.get("dropped_claims", []),
        }

    async def retrieve_baseline(self, state: _OverviewState) -> _OverviewState:
        prepared = state["prepared_data"]
        facts = build_facts_block(prepared.financials)
        snapshot = state.get("snapshot_context")
        prompt = self._prompts.prompt(
            asset=state["asset"],
            company_name=prepared.entity.name if prepared.entity else state["asset"],
            as_of=state["as_of"],
            facts_block=facts.text,
            snapshot_background=snapshot.summary if snapshot else None,
        )
        corpus = prepared.filings_index
        bundle = (
            await self._retriever.retrieve(
                questions=self._prompts.questions,
                asset=state["asset"],
                research_id=state["research_id"],
                as_of=state["as_of"],
                corpus=corpus,
            )
            if corpus is not None
            else None
        )
        packed = self._packer.pack(bundle, prompt=prompt) if bundle else None
        logger.info(
            "thesis.overview.retrieved asset=%s excerpts=%d facts=%d",
            state["asset"],
            len(packed.citations) if packed else 0,
            len(facts.facts),
        )
        allowed = allowed_percentages(
            facts.computed_percentages,
            [excerpt.text for excerpt in packed.citations.values()] if packed else [],
        )
        return {
            "facts": facts.facts,
            "prompt": prompt,
            "packed": packed,
            "allowed_percentages": sorted(allowed),
        }

    async def generate_overview(self, state: _OverviewState) -> _OverviewState:
        registry = self._registry(state)
        packed = state.get("packed")
        generation = await generate_section(
            self._llm,
            state["prompt"].render(packed.formatted_context if packed else ""),
            AssetOverviewDraft,
            registry,
            stage=_STAGE,
            policy=self._policy,
        )
        return {"draft": generation.draft, "dropped_claims": generation.notes}

    async def finalize_overview(self, state: _OverviewState) -> _OverviewState:
        registry = self._registry(state)
        checked, number_notes = _check_numbers(
            state["draft"],
            set(state.get("allowed_percentages", [])),
            quarter_amounts(state["prepared_data"].financials),
        )
        draft, cited, notes = registry.resolve(checked)
        notes = [*number_notes, *notes]
        financials = state["prepared_data"].financials
        exposure_map, total_ids = build_exposure_map(draft.business_lines, financials)
        overview = ThesisAssetOverview(
            business_description=draft.business_description,
            main_economic_drivers=draft.main_economic_drivers,
            historical_financial_context=draft.historical_financial_context,
            exposure_map=exposure_map,
            working_hypothesis=_hypothesis(draft.working_hypothesis, notes),
        )
        cited_ids = {record.evidence_id for record in cited}
        totals = [
            record
            for record in (financials.evidence if financials else [])
            if record.evidence_id in total_ids - cited_ids
        ]
        return {
            "result": overview,
            "evidence": [*cited, *totals],
            "dropped_claims": [
                *state.get("dropped_claims", []),
                *(f"{_STAGE}: {note}" for note in notes),
            ],
        }

    def _registry(self, state: _OverviewState) -> PromptEvidence:
        """Rebuilt from state each time: labels are deterministic."""
        packed = state.get("packed")
        registry = (
            PromptEvidence.from_packed_context(packed, retrieved_at=state["as_of"])
            if packed
            else PromptEvidence()
        )
        labels = registry.add_company_facts(state["facts"])
        expected = {
            fact.evidence_id: f"F{i}" for i, fact in enumerate(state["facts"], 1)
        }
        if labels != expected:
            raise ServiceError("Overview fact labels differ from the prompt labels.")
        return registry


def _hypothesis(draft: HypothesisDraft, notes: list[str]) -> WorkingHypothesis:
    """Keep sourced facts; without one the idea is untested, whatever it says."""
    facts = [fact for fact in draft.observed_facts if fact.evidence_ids]
    if len(facts) < len(draft.observed_facts):
        notes.append("dropped a hypothesis fact that cites no source")
    status = draft.status
    if status == "supported" and not facts:
        notes.append("hypothesis has no sourced fact; marked untested")
        status = "untested"
    return WorkingHypothesis(
        observed_facts=facts,
        statement=draft.statement,
        affected_items=list(dict.fromkeys(draft.affected_items)),
        strongest_alternative_explanation=draft.strongest_alternative_explanation,
        status=status,
    )


def _check_numbers(
    draft: AssetOverviewDraft, allowed: set[float], quarters: list[float]
) -> tuple[AssetOverviewDraft, list[str]]:
    """Drop list claims with unsupported percentages; note required ones."""
    notes: list[str] = []

    def keep(claim, field: str) -> bool:
        bad = unsupported_percentages(claim.text, allowed)
        if bad:
            notes.append(
                f"dropped {field} claim with unsupported percentage "
                f"{', '.join(f'{v:g}%' for v in bad)}: {claim.text[:80]}"
            )
            return False
        mislabelled = quarters_called_years(claim.text, quarters)
        if mislabelled:
            notes.append(
                f"dropped {field} claim that calls a quarter's {mislabelled[0]} a "
                f"fiscal year's: {claim.text[:80]}"
            )
            return False
        if moves := reversed_moves(claim.text):
            notes.append(
                f"dropped {field} claim that states a move the wrong way round: "
                f"{moves[0]}"
            )
        elif field == "hypothesis fact" and is_speculation(claim.text):
            notes.append(f"dropped {field} that is speculation: {claim.text[:80]}")
        else:
            return True
        return False

    for field, claim in [
        ("business description", draft.business_description),
        ("working hypothesis", draft.working_hypothesis.statement),
        (
            "alternative explanation",
            draft.working_hypothesis.strongest_alternative_explanation,
        ),
    ]:
        bad = unsupported_percentages(claim.text, allowed)
        if bad:
            notes.append(
                f"{field} states unsupported percentage "
                f"{', '.join(f'{v:g}%' for v in bad)}"
            )
    return (
        draft.model_copy(
            update={
                "main_economic_drivers": [
                    c for c in draft.main_economic_drivers if keep(c, "driver")
                ],
                "historical_financial_context": [
                    c
                    for c in draft.historical_financial_context
                    if keep(c, "historical context")
                ],
                "working_hypothesis": draft.working_hypothesis.model_copy(
                    update={
                        "observed_facts": [
                            c
                            for c in draft.working_hypothesis.observed_facts
                            if keep(c, "hypothesis fact")
                        ]
                    }
                ),
            }
        ),
        notes,
    )
