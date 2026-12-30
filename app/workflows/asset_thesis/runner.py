from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from app.core.exceptions import ServiceError
from app.domain.schemas.asset_thesis import AssetThesisRequest, StockAssetThesis
from app.llm.tracing import llm_trace
from app.workflows.asset_thesis.graph import AssetThesisGraph


@dataclass(frozen=True)
class AssetThesisRunResult:
    """The validated thesis plus the run metadata the service persists."""

    thesis: StockAssetThesis
    research_id: str
    as_of: datetime
    corpus_id: str | None
    dropped_claims: list[str] = field(default_factory=list)
    research_artifact_id: int | None = None


class AssetThesisGraphRunner:
    def __init__(
        self, thesis_graph: AssetThesisGraph, trace_dir: Path | None = None
    ) -> None:
        self._thesis_graph = thesis_graph
        self._trace_dir = trace_dir

    async def run(self, request: AssetThesisRequest) -> StockAssetThesis:
        return (await self.run_result(request)).thesis

    async def run_result(self, request: AssetThesisRequest) -> AssetThesisRunResult:
        with llm_trace(self._trace_path(request)):
            final_state = await self._thesis_graph.ainvoke({"request": request})
        final_response = final_state.get("final_response")
        if final_response is None:
            raise ServiceError("Asset thesis generation failed. Please try again.")
        prepared = final_state.get("prepared_data")
        corpus = prepared.filings_index if prepared is not None else None
        return AssetThesisRunResult(
            thesis=final_response,
            research_id=final_state["research_id"],
            as_of=final_state["as_of"],
            corpus_id=corpus.corpus_id if corpus is not None else None,
            dropped_claims=list(final_state.get("dropped_claims", [])),
            research_artifact_id=final_state.get("research_artifact_id"),
        )

    def _trace_path(self, request: AssetThesisRequest) -> Path | None:
        """One plain-text LLM trace per run, named by asset and start time."""
        if self._trace_dir is None:
            return None
        started = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        return self._trace_dir / f"thesis_{request.asset}_{started}.txt"
