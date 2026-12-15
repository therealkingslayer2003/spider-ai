"""Thesis data preparation: issuer → [filings ∥ financials ∥ market] →
expectations → readiness."""

import logging
from datetime import datetime
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.asset_thesis.data_preparation.readiness import build_prepared_data
from app.agents.asset_thesis.data_preparation.tools import (
    CompanyFactsTool,
    ExpectationsTool,
    MarketDataTool,
)
from app.agents.asset_thesis.rag.corpus_selector import (
    CorpusSelection,
    SecFilingCorpusSelector,
)
from app.agents.asset_thesis.state import ThesisDataPreparationState, merge_evidence
from app.core.exceptions import ServiceError
from app.domain.schemas.asset_thesis import ThesisEvidence
from app.domain.schemas.market_expectations import PreparedExpectations
from app.domain.schemas.thesis_data import (
    PreparedFinancials,
    PreparedMarketData,
    SecEntity,
)
from app.market_data.sec_edgar_provider import (
    SecEdgarClient,
    latest_periodic_accession,
)

logger = logging.getLogger(__name__)


class _PreparationState(TypedDict, total=False):
    asset: str
    research_id: str
    as_of: datetime
    entity: SecEntity
    filings: list[dict[str, Any]]
    selection: CorpusSelection
    financials: PreparedFinancials | None
    market: PreparedMarketData
    expectations: PreparedExpectations | None
    evidence: Annotated[list[ThesisEvidence], merge_evidence]
    prepared_data: Any


class ThesisDataPreparationGraph:
    def __init__(
        self,
        sec: SecEdgarClient,
        corpus_selector: SecFilingCorpusSelector,
        company_facts: CompanyFactsTool,
        market_data: MarketDataTool,
        expectations: ExpectationsTool | None = None,
    ) -> None:
        self._sec = sec
        self._corpus_selector = corpus_selector
        self._company_facts = company_facts
        self._market_data = market_data
        self._expectations = expectations
        self.graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(_PreparationState)
        graph.add_node("resolve_issuer", self.resolve_issuer)
        graph.add_node("prepare_filings", self.prepare_filings)
        graph.add_node("prepare_financials", self.prepare_financials)
        graph.add_node("prepare_market_data", self.prepare_market_data)
        graph.add_node("prepare_expectations", self.prepare_expectations)
        graph.add_node("validate_data_readiness", self.validate_data_readiness)
        branches = ["prepare_filings", "prepare_financials", "prepare_market_data"]
        graph.add_edge(START, "resolve_issuer")
        for branch in branches:
            graph.add_edge("resolve_issuer", branch)
        graph.add_edge(branches, "prepare_expectations")
        graph.add_edge("prepare_expectations", "validate_data_readiness")
        graph.add_edge("validate_data_readiness", END)
        return graph.compile()

    async def ainvoke(
        self, state: ThesisDataPreparationState
    ) -> ThesisDataPreparationState:
        output = await self.graph.ainvoke(state)
        return {
            "prepared_data": output["prepared_data"],
            "evidence": output.get("evidence", []),
        }

    async def resolve_issuer(self, state: _PreparationState) -> _PreparationState:
        cik = await self._sec.resolve_cik(state["asset"])
        if cik is None:
            raise ServiceError(f"The SEC lists no CIK for {state['asset']}.")
        entity, filings = await self._sec.issuer_filings(cik, state["as_of"])
        logger.info(
            "thesis.prepare.issuer asset=%s cik=%s filings=%d",
            state["asset"],
            cik,
            len(filings),
        )
        return {"entity": entity, "filings": filings}

    async def prepare_filings(self, state: _PreparationState) -> _PreparationState:
        selection = await self._corpus_selector.prepare(
            asset=state["asset"],
            cik=state["entity"].cik,
            as_of=state["as_of"],
            filings=state["filings"],
        )
        return {"selection": selection}

    async def prepare_financials(self, state: _PreparationState) -> _PreparationState:
        filings = state["filings"]
        financials = await self._company_facts.prepare(
            asset=state["asset"],
            cik=state["entity"].cik,
            as_of=state["as_of"],
            available_accessions={str(row["accessionNumber"]) for row in filings},
            latest_periodic_accession=latest_periodic_accession(filings),
        )
        return {"financials": financials, "evidence": list(financials.evidence)}

    async def prepare_market_data(self, state: _PreparationState) -> _PreparationState:
        market = await self._market_data.prepare(state["asset"], state["as_of"])
        evidence: list[ThesisEvidence] = []
        if market.quote is not None:
            evidence.append(market.quote.evidence)
        if market.history_evidence is not None:
            evidence.append(market.history_evidence)
        if market.next_earnings is not None:
            evidence.append(market.next_earnings)
        return {"market": market, "evidence": evidence}

    async def prepare_expectations(self, state: _PreparationState) -> _PreparationState:
        """Analyst, options and short-interest views; needs filings and prices."""
        if self._expectations is None:
            return {"expectations": None}
        expectations = await self._expectations.prepare(
            asset=state["asset"],
            as_of=state["as_of"],
            filings=state["filings"],
            market=state.get("market"),
            financials=state.get("financials"),
        )
        logger.info(
            "thesis.prepare.expectations asset=%s firms=%s gaps=%d",
            state["asset"],
            expectations.targets.firms if expectations.targets else 0,
            len(expectations.gaps),
        )
        return {"expectations": expectations, "evidence": list(expectations.evidence)}

    async def validate_data_readiness(
        self, state: _PreparationState
    ) -> _PreparationState:
        prepared = build_prepared_data(
            entity=state["entity"],
            selection=state["selection"],
            financials=state.get("financials"),
            market=state.get("market"),
            expectations=state.get("expectations"),
        )
        logger.info(
            "thesis.prepare.ready asset=%s eligibility=%s gaps=%d",
            state["asset"],
            prepared.valuation_eligibility,
            len(prepared.data_gaps),
        )
        return {"prepared_data": prepared}
