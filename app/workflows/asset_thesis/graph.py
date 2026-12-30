"""Parent Thesis workflow topology and explicit child-state boundaries."""

import logging
from datetime import UTC, datetime
from typing import Protocol
from uuid import uuid4

from langgraph.graph import END, START, StateGraph
from pydantic import TypeAdapter, ValidationError

from app.core.exceptions import AssetThesisNotImplementedError, ServiceError
from app.domain.schemas.asset_thesis import (
    StockAssetThesis,
    ThesisAssetOverview,
    ThesisCatalyst,
    ThesisEvidence,
    ThesisRisksAndInvalidation,
)
from app.workflows.asset_thesis.assembly import assemble_thesis
from app.workflows.asset_thesis.catalysts import ThesisCatalystsGraph
from app.workflows.asset_thesis.consensus.figures import (
    build_market_expectations,
    consensus_figures,
)
from app.workflows.asset_thesis.consensus.freshness import (
    FreshnessPolicy,
    consensus_freshness,
)
from app.workflows.asset_thesis.consensus.guidance import ThesisGuidanceService
from app.workflows.asset_thesis.consistency import check_consistency
from app.workflows.asset_thesis.data_preparation import ThesisDataPreparationGraph
from app.workflows.asset_thesis.overview import ThesisAssetOverviewGraph
from app.workflows.asset_thesis.position import compute_position_metrics
from app.workflows.asset_thesis.risks import ThesisRisksGraph
from app.workflows.asset_thesis.state import (
    PreparedThesisData,
    ThesisAssetOverviewState,
    ThesisCatalystsState,
    ThesisDataPreparationState,
    ThesisRisksState,
    ThesisState,
)
from app.workflows.asset_thesis.subgraphs import (
    UnconfiguredAssetOverviewGraph,
    UnconfiguredCatalystsGraph,
    UnconfiguredDataPreparationGraph,
    UnconfiguredRisksGraph,
)
from app.workflows.asset_thesis.synthesis import ThesisSynthesisService

_EVIDENCE_LIST = TypeAdapter(list[ThesisEvidence])
logger = logging.getLogger(__name__)


class ThesisArtifactWriter(Protocol):
    """Saves one validated thesis with its run metadata; returns the artifact ID."""

    async def persist(
        self,
        thesis: StockAssetThesis,
        *,
        research_id: str,
        as_of: datetime,
        corpus_id: str | None,
        dropped_claims: list[str],
    ) -> int: ...


class AssetThesisGraph:
    """Overview → market expectations → [catalysts ∥ risks] → code check →
    position (with consensus freshness) → synthesis → assembly → persist.

    Without a writer (unit tests) the persist step is skipped and the result
    carries no artifact ID; the service refuses such a result.
    """

    def __init__(
        self,
        data_preparation: ThesisDataPreparationGraph
        | UnconfiguredDataPreparationGraph
        | None = None,
        asset_overview: ThesisAssetOverviewGraph
        | UnconfiguredAssetOverviewGraph
        | None = None,
        catalysts: ThesisCatalystsGraph | UnconfiguredCatalystsGraph | None = None,
        risks: ThesisRisksGraph | UnconfiguredRisksGraph | None = None,
        guidance: ThesisGuidanceService | None = None,
        synthesis: ThesisSynthesisService | None = None,
        persistence: ThesisArtifactWriter | None = None,
        freshness_policy: FreshnessPolicy | None = None,
    ) -> None:
        self._data_preparation = data_preparation or UnconfiguredDataPreparationGraph()
        self._asset_overview = asset_overview or UnconfiguredAssetOverviewGraph()
        self._catalysts = catalysts or UnconfiguredCatalystsGraph()
        self._risks = risks or UnconfiguredRisksGraph()
        self._guidance = guidance
        self._freshness_policy = freshness_policy
        self._synthesis = synthesis
        self._persistence = persistence
        self.graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(ThesisState)
        graph.add_node("initialize_research", self.initialize_research)
        graph.add_node("prepare_data", self.prepare_data)
        graph.add_node("asset_overview", self.run_asset_overview)
        graph.add_node("market_expectations", self.market_expectations)
        graph.add_node("current_catalysts", self.run_current_catalysts)
        graph.add_node(
            "thesis_risks_and_invalidation", self.run_thesis_risks_and_invalidation
        )
        graph.add_node("consistency_check", self.consistency_check)
        graph.add_node("current_position", self.current_position)
        graph.add_node("short_thesis_overview", self.short_thesis_overview)
        graph.add_node("assemble_and_validate", self.assemble_and_validate)
        graph.add_node("persist_thesis", self.persist_thesis)

        graph.add_edge(START, "initialize_research")
        graph.add_edge("initialize_research", "prepare_data")
        graph.add_edge("prepare_data", "asset_overview")
        graph.add_edge("asset_overview", "market_expectations")
        for branch in ("current_catalysts", "thesis_risks_and_invalidation"):
            graph.add_edge("market_expectations", branch)
        graph.add_edge(
            ["current_catalysts", "thesis_risks_and_invalidation"],
            "consistency_check",
        )
        graph.add_edge("consistency_check", "current_position")
        graph.add_edge("current_position", "short_thesis_overview")
        graph.add_edge("short_thesis_overview", "assemble_and_validate")
        graph.add_edge("assemble_and_validate", "persist_thesis")
        graph.add_edge("persist_thesis", END)
        return graph.compile()

    async def ainvoke(self, state: ThesisState) -> ThesisState:
        return await self.graph.ainvoke(state)

    async def initialize_research(self, state: ThesisState) -> ThesisState:
        research_id = state.get("research_id")
        as_of = state.get("as_of")
        if (research_id is None) != (as_of is None):
            raise ServiceError("Research ID and as_of must be initialized together.")
        if research_id is not None and not research_id.strip():
            raise ServiceError("Research ID must not be empty.")
        if as_of is not None and as_of.utcoffset() is None:
            raise ServiceError("Research as_of must have a timezone.")
        return {
            "asset": state["request"].asset,
            "research_id": research_id if research_id is not None else uuid4().hex,
            "as_of": as_of if as_of is not None else datetime.now(UTC),
        }

    async def prepare_data(self, state: ThesisState) -> ThesisState:
        child_input: ThesisDataPreparationState = {
            "asset": state["asset"],
            "research_id": state["research_id"],
            "as_of": state["as_of"],
        }
        child_output = await self._data_preparation.ainvoke(child_input)
        prepared_data = child_output.get("prepared_data")
        if not isinstance(prepared_data, PreparedThesisData):
            raise ServiceError("Thesis data preparation produced no valid result.")
        return {
            "prepared_data": prepared_data,
            "evidence": _child_evidence(child_output, "data preparation"),
        }

    async def run_asset_overview(self, state: ThesisState) -> ThesisState:
        child_input: ThesisAssetOverviewState = {
            "asset": state["asset"],
            "research_id": state["research_id"],
            "as_of": state["as_of"],
            "prepared_data": state["prepared_data"],
        }
        snapshot_context = state["request"].snapshot_context
        if snapshot_context is not None:
            child_input["snapshot_context"] = snapshot_context
        child_output = await self._asset_overview.ainvoke(child_input)
        overview = child_output.get("result")
        if not isinstance(overview, ThesisAssetOverview):
            raise ServiceError("Thesis asset overview produced no valid result.")
        return {
            "asset_overview": overview,
            "evidence": _child_evidence(child_output, "asset overview"),
            "dropped_claims": list(child_output.get("dropped_claims", [])),
        }

    async def market_expectations(self, state: ThesisState) -> ThesisState:
        """T2: consensus figures in code, then management guidance (one call)."""
        if self._guidance is None:
            raise AssetThesisNotImplementedError(
                "Asset thesis research is not implemented yet."
            )
        figures = consensus_figures(state["prepared_data"])
        outcome = await self._guidance.extract(
            asset=state["asset"],
            research_id=state["research_id"],
            as_of=state["as_of"],
            prepared=state["prepared_data"],
            figures=figures,
        )
        return {
            "consensus": figures,
            "guidance": outcome.items,
            "evidence": outcome.evidence,
            "dropped_claims": outcome.notes,
        }

    async def run_current_catalysts(self, state: ThesisState) -> ThesisState:
        child_input: ThesisCatalystsState = _analysis_input(state)
        child_output = await self._catalysts.ainvoke(child_input)
        catalysts = child_output.get("result")
        if not isinstance(catalysts, list) or any(
            not isinstance(catalyst, ThesisCatalyst) for catalyst in catalysts
        ):
            raise ServiceError("Thesis catalysts produced no valid result.")
        return {
            "current_catalysts": catalysts,
            "evidence": _child_evidence(child_output, "catalysts"),
            "dropped_claims": list(child_output.get("dropped_claims", [])),
        }

    async def run_thesis_risks_and_invalidation(
        self, state: ThesisState
    ) -> ThesisState:
        child_input: ThesisRisksState = _analysis_input(state)
        child_output = await self._risks.ainvoke(child_input)
        risks = child_output.get("result")
        if not isinstance(risks, ThesisRisksAndInvalidation):
            raise ServiceError("Thesis risks produced no valid result.")
        return {
            "thesis_risks_and_invalidation": risks,
            "evidence": _child_evidence(child_output, "risks"),
            "dropped_claims": list(child_output.get("dropped_claims", [])),
        }

    async def consistency_check(self, state: ThesisState) -> ThesisState:
        result = check_consistency(
            catalysts=state["current_catalysts"],
            risks=state["thesis_risks_and_invalidation"],
            evidence=state.get("evidence", []),
            as_of=state["as_of"],
        )
        return {
            "current_catalysts": result.catalysts,
            "thesis_risks_and_invalidation": result.risks,
            "dropped_claims": result.dropped_claims,
        }

    async def current_position(self, state: ThesisState) -> ThesisState:
        """Code only: consensus freshness, the expectations section, metrics."""
        if self._freshness_policy is None:
            raise AssetThesisNotImplementedError(
                "Asset thesis research is not implemented yet."
            )
        prepared = state["prepared_data"]
        freshness = consensus_freshness(
            prepared,
            state["current_catalysts"],
            state["as_of"],
            self._freshness_policy,
        )
        market = build_market_expectations(
            prepared, state.get("consensus", []), state.get("guidance", []), freshness
        )
        return {
            "market_expectations": market,
            "position_metrics": compute_position_metrics(
                prepared, market, state["as_of"]
            ),
        }

    async def short_thesis_overview(self, state: ThesisState) -> ThesisState:
        if self._synthesis is None:
            raise AssetThesisNotImplementedError(
                "Asset thesis research is not implemented yet."
            )
        outcome = await self._synthesis.synthesize(
            asset=state["asset"],
            as_of=state["as_of"],
            prepared=state["prepared_data"],
            overview=state["asset_overview"],
            market=state["market_expectations"],
            metrics=state["position_metrics"],
            catalysts=state["current_catalysts"],
            risks=state["thesis_risks_and_invalidation"],
            evidence=state.get("evidence", []),
        )
        return {
            "short_thesis_overview": outcome.short_thesis_overview,
            "current_position": outcome.current_position,
            "dropped_claims": outcome.notes,
        }

    async def assemble_and_validate(self, state: ThesisState) -> ThesisState:
        thesis = assemble_thesis(
            asset=state["asset"],
            as_of=state["as_of"],
            prepared=state["prepared_data"],
            current_position=state["current_position"],
            short_thesis_overview=state["short_thesis_overview"],
            asset_overview=state["asset_overview"],
            market_expectations=state["market_expectations"],
            catalysts=state["current_catalysts"],
            risks=state["thesis_risks_and_invalidation"],
            evidence=state.get("evidence", []),
        )
        return {"final_response": thesis}

    async def persist_thesis(self, state: ThesisState) -> ThesisState:
        thesis = state.get("final_response")
        if self._persistence is None or thesis is None:
            return {"research_artifact_id": None}
        corpus = state["prepared_data"].filings_index
        try:
            artifact_id = await self._persistence.persist(
                thesis,
                research_id=state["research_id"],
                as_of=state["as_of"],
                corpus_id=corpus.corpus_id if corpus is not None else None,
                dropped_claims=list(state.get("dropped_claims", [])),
            )
        except Exception as exc:
            logger.exception(
                "asset_thesis.persistence_failed asset=%s research_id=%s",
                state["asset"],
                state["research_id"],
            )
            raise ServiceError(
                "Asset thesis persistence failed. Please try again."
            ) from exc
        return {"research_artifact_id": artifact_id}


def _analysis_input(state: ThesisState) -> ThesisCatalystsState:
    """Shared baseline for the parallel catalyst and risk branches."""
    return {
        "asset": state["asset"],
        "research_id": state["research_id"],
        "as_of": state["as_of"],
        "prepared_data": state["prepared_data"],
        "asset_overview": state["asset_overview"],
        "consensus": state.get("consensus", []),
        "guidance": state.get("guidance", []),
    }


def _child_evidence(child_output: dict, stage: str) -> list[ThesisEvidence]:
    try:
        return _EVIDENCE_LIST.validate_python(child_output.get("evidence", []))
    except ValidationError as exc:
        raise ServiceError(f"Thesis {stage} produced invalid evidence.") from exc
