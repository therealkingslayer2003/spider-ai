"""The economic thesis graph: gather sources, write facts, then six sections.

    resolve_issuer → [index_filings ∥ read_recent ∥ load_history ∥ load_calendar]
      → load_peers → write_facts → read_letters → overview → changes
      → catalysts → plans → risks → conclusions → assemble

Sources load in parallel. The model steps run one after another, because each
builds on the ones before it and a local model serves one call at a time anyway.
"""

import logging
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.core.exceptions import ServiceError
from app.domain.schemas.asset_thesis import MarketCalendarEvidence
from app.domain.schemas.economic_data import FinancialHistory, PeerFigures
from app.domain.schemas.economic_thesis import (
    BusinessChange,
    BusinessOverview,
    EconomicCatalyst,
    EconomicRisk,
    EconomicThesis,
    ManagementPlan,
    StockLabel,
    Uncertainty,
    WatchItem,
    cited_refs,
)
from app.domain.schemas.sec_entity import SecEntity
from app.filings.corpus_selector import CorpusSelection, SecFilingCorpusSelector
from app.grounding.generation import GenerationPolicy
from app.llm.base import BaseChatModelClient
from app.llm.tracing import llm_stage
from app.market_data.sec_edgar_provider import SecEdgarClient, latest_periodic_accession
from app.workflows.asset_thesis.data_preparation.readiness import corpus_reference
from app.workflows.asset_thesis.data_preparation.tools import MarketDataTool
from app.workflows.asset_thesis.economic.checks import quarter_of
from app.workflows.asset_thesis.economic.data import FinancialHistoryTool, PeersTool
from app.workflows.asset_thesis.economic.filing_changes import new_passages
from app.workflows.asset_thesis.economic.filings import (
    Passage,
    RecentFilings,
    RecentFilingsReader,
)
from app.workflows.asset_thesis.economic.label import LabelPolicy, stock_label
from app.workflows.asset_thesis.economic.letter import (
    LetterFigures,
    letter_facts,
    letter_figures,
)
from app.workflows.asset_thesis.economic.references import ReferenceBook
from app.workflows.asset_thesis.economic.sections import SectionWriter, analysis_text
from app.workflows.asset_thesis.economic.sheet import FactSheet, SheetBuilder
from app.workflows.asset_thesis.economic.special_costs import SpecialCost
from app.workflows.asset_thesis.economic.trends import Trends
from app.workflows.asset_thesis.economic.watch import (
    NextReport,
    forecast_conflicts,
    next_report,
    watch_candidates,
)
from app.workflows.asset_thesis.evidence import filing_evidence
from app.workflows.asset_thesis.prompts.economic import CompanyFrame
from app.workflows.asset_thesis.section_retrieval import SectionRetriever

logger = logging.getLogger(__name__)

_OVERVIEW = (
    "What does the company sell, who are its customers, and how does it earn revenue?",
    "What are the company's segments and main products or services?",
    "What competitive strengths does the company describe?",
    "Does the company depend on a few large customers, suppliers, or partners?",
)
_CATALYSTS = (
    "What acquisitions, divestitures, or investments were announced or completed?",
    "What new products, contracts, or capacity start in the coming year?",
    "What legal, regulatory, or tax decisions are pending?",
    "What share repurchase, dividend, or financing decisions were made?",
)
_PLANS = (
    "What is the company's strategy and what does it plan to do next?",
    "What capital expenditures or investments does the company plan?",
    "What cost reductions or restructuring does the company plan and by when?",
    "What products or markets does the company intend to launch or expand into?",
)
_RISKS = (
    "What could reduce demand or revenue for the company's main products?",
    "Which customers, suppliers, or countries is revenue concentrated in?",
    "What lawsuits, investigations, or regulations could change the business?",
    "What purchase commitments, guarantees, or debt could strain cash?",
    "What could delay or stop the company's plans?",
)


@dataclass(frozen=True)
class PassageLimits:
    """Characters of filing text one prompt may hold."""

    passages: int
    new: int
    letter: int


class EconomicState(TypedDict, total=False):
    asset: str
    research_id: str
    as_of: datetime
    entity: SecEntity
    filings: list[dict[str, Any]]
    selection: CorpusSelection
    recent: RecentFilings
    history: FinancialHistory
    calendar: MarketCalendarEvidence | None
    calendar_gaps: list[str]
    peers: list[PeerFigures]
    peer_gaps: list[str]
    special_costs: list[SpecialCost]
    writer: SectionWriter
    builder: SheetBuilder
    sheet: FactSheet
    label: StockLabel
    frame: CompanyFrame
    letter: LetterFigures
    overview: BusinessOverview
    changes: list[BusinessChange]
    catalysts: list[EconomicCatalyst]
    plans: list[ManagementPlan]
    risks: list[EconomicRisk]
    in_short: list[str]
    uncertainties: list[Uncertainty]
    watch: list[WatchItem]
    thesis: EconomicThesis
    notes: list[str]


class EconomicThesisGraph:
    def __init__(
        self,
        *,
        sec: SecEdgarClient,
        corpus_selector: SecFilingCorpusSelector,
        recent_filings: RecentFilingsReader,
        history: FinancialHistoryTool,
        market_data: MarketDataTool,
        peers: PeersTool,
        retriever: SectionRetriever,
        llm: BaseChatModelClient,
        copier: BaseChatModelClient,
        label_policy: LabelPolicy,
        limits: PassageLimits,
        policy: GenerationPolicy,
    ) -> None:
        self._sec = sec
        self._corpus_selector = corpus_selector
        self._recent_filings = recent_filings
        self._history = history
        self._market_data = market_data
        self._peers = peers
        self._retriever = retriever
        self._llm = llm
        self._copier = copier
        self._label_policy = label_policy
        self._limits = limits
        self._policy = policy
        self.graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(EconomicState)
        sources = [
            self.index_filings,
            self.read_recent,
            self.load_history,
            self.load_calendar,
        ]
        steps = [
            self.load_peers,
            self.write_facts,
            self.read_letters,
            self.write_overview,
            self.write_changes,
            self.write_catalysts,
            self.write_plans,
            self.write_risks,
            self.write_conclusions,
            self.assemble,
        ]
        graph.add_node("resolve_issuer", self.resolve_issuer)
        graph.add_edge(START, "resolve_issuer")
        for node in sources:
            graph.add_node(node.__name__, node)
            graph.add_edge("resolve_issuer", node.__name__)
        previous: str | list[str] = [node.__name__ for node in sources]
        for node in steps:
            graph.add_node(node.__name__, node)
            graph.add_edge(previous, node.__name__)
            previous = node.__name__
        graph.add_edge(previous, END)
        return graph.compile()

    async def ainvoke(self, state: EconomicState) -> EconomicState:
        return await self.graph.ainvoke(state)

    # -- sources ---------------------------------------------------------------

    async def resolve_issuer(self, state: EconomicState) -> EconomicState:
        asset = state["asset"]
        cik = await self._sec.resolve_cik(asset)
        if cik is None:
            raise ServiceError(f"The SEC lists no CIK for {asset}.")
        entity, filings = await self._sec.issuer_filings(cik, state["as_of"])
        reason = unsupported_reason(entity, filings)
        if reason is not None:
            raise ServiceError(f"{asset} is not supported: {reason}")
        return {"entity": entity, "filings": filings}

    async def index_filings(self, state: EconomicState) -> EconomicState:
        selection = await self._corpus_selector.prepare(
            asset=state["asset"],
            cik=state["entity"].cik,
            as_of=state["as_of"],
            filings=state["filings"],
        )
        if selection.manifest is None:
            raise ServiceError(f"No SEC filing of {state['asset']} could be indexed.")
        return {"selection": selection}

    async def read_recent(self, state: EconomicState) -> EconomicState:
        recent = await self._recent_filings.read(
            cik=state["entity"].cik, as_of=state["as_of"], filings=state["filings"]
        )
        return {"recent": recent}

    async def load_history(self, state: EconomicState) -> EconomicState:
        filings = state["filings"]
        history = await self._history.prepare(
            asset=state["asset"],
            cik=state["entity"].cik,
            as_of=state["as_of"],
            available_accessions={str(row["accessionNumber"]) for row in filings},
            source_version=latest_periodic_accession(filings) or "none",
        )
        if not history.series("revenue", "quarter"):
            raise ServiceError(
                f"{state['asset']} reports no quarterly revenue in US dollars to the "
                "SEC."
            )
        return {"history": history}

    async def load_calendar(self, state: EconomicState) -> EconomicState:
        gaps: list[str] = []
        event = await self._market_data.next_earnings(
            state["asset"], state["as_of"], gaps
        )
        return {"calendar": event, "calendar_gaps": gaps}

    async def load_peers(self, state: EconomicState) -> EconomicState:
        gaps: list[str] = []
        peers = await self._peers.prepare(
            state["asset"], state["as_of"], Trends(state["history"]).profit, gaps
        )
        return {"peers": peers, "peer_gaps": gaps}

    # -- facts -----------------------------------------------------------------

    async def write_facts(self, state: EconomicState) -> EconomicState:
        trends = Trends(state["history"], state.get("special_costs", ()))
        recent = state["recent"]
        book = ReferenceBook()
        builder = SheetBuilder(
            trends,
            book,
            lines=recent.lines,
            prior_lines=recent.prior_lines,
            annual_lines=recent.annual_lines,
            retrieved_at=state["as_of"],
        )
        label = stock_label(trends, self._label_policy)
        sheet = builder.build(state["peers"])
        sheet.leadership = builder.leadership(recent.events)
        if sheet.leadership:
            sheet.anchors["leadership"] = sheet.leadership[0][0]
        writer = SectionWriter(self._llm, self._copier, book, self._policy)
        writer.anchors = sheet.anchors
        if trends.latest is not None:
            writer.latest = quarter_of(builder.quarter(trends.latest))
        return {
            "builder": builder,
            "sheet": sheet,
            "label": label,
            "writer": writer,
            "frame": CompanyFrame(
                name=state["entity"].name,
                asset=state["asset"],
                as_of=state["as_of"].date(),
                label_type=label.type,
                label_reason=label.reason,
                distortion=label.distortion,
            ),
        }

    async def read_letters(self, state: EconomicState) -> EconomicState:
        recent, writer = state["recent"], state["writer"]
        if recent.letter is None:
            return {"letter": LetterFigures()}
        name = state["entity"].name
        with llm_stage("letter"):
            current = await writer.letter(name, recent.letter, None)
            prior = None
            if recent.prior_letter is not None:
                wanted = [m.name for m in current.measures]
                prior = await writer.letter(name, recent.prior_letter, wanted)
        builder = state["builder"]
        figures = letter_figures(current, prior, writer.book, builder.trends)
        sheet = state["sheet"]
        sheet.measures, sheet.outlook = letter_facts(figures, writer.book)
        report = next_report(builder, None)
        if report is not None:
            sources = writer.book.sources(
                r for o in figures.outlook for r in o.item.refs
            )
            sheet.tensions += [
                (writer.book.figure(text, sources), text)
                for text in forecast_conflicts(builder, figures, report)
            ]
        writer.notes += figures.notes
        return {"letter": figures}

    # -- sections --------------------------------------------------------------

    async def write_overview(self, state: EconomicState) -> EconomicState:
        passages = await self._passages(state, _OVERVIEW)
        with llm_stage("overview"):
            overview = await state["writer"].overview(
                state["frame"], state["sheet"], passages
            )
        return {"overview": overview}

    async def write_changes(self, state: EconomicState) -> EconomicState:
        with llm_stage("changes"):
            changes = await state["writer"].changes(
                state["frame"],
                state["sheet"],
                self._cited(state, self._new(state)),
                self._cited(state, self._letter(state)),
            )
        return {"changes": changes}

    async def write_catalysts(self, state: EconomicState) -> EconomicState:
        passages = await self._passages(
            state, _CATALYSTS, [*self._new(state), *self._letter(state)]
        )
        report = self._report(state)
        with llm_stage("catalysts"):
            catalysts = await state["writer"].catalysts(
                state["frame"],
                state["sheet"],
                state["changes"],
                passages,
                report.when if report else "The date is not known.",
            )
        return {"catalysts": catalysts}

    async def write_plans(self, state: EconomicState) -> EconomicState:
        carried = self._carried(state, state["changes"], state["catalysts"])
        passages = await self._passages(
            state, _PLANS, self._letter(state), carried=carried
        )
        with llm_stage("plans"):
            plans = await state["writer"].plans(
                state["frame"], state["sheet"], state["letter"], passages
            )
        return {"plans": plans}

    async def write_risks(self, state: EconomicState) -> EconomicState:
        carried = self._carried(
            state, state["changes"], state["catalysts"], state["plans"]
        )
        passages = await self._passages(
            state, _RISKS, self._new(state), carried=carried
        )
        with llm_stage("risks"):
            risks = await state["writer"].risks(
                state["frame"],
                state["sheet"],
                state["changes"],
                state["catalysts"],
                state["plans"],
                passages,
            )
        return {"risks": risks}

    def _report(self, state: EconomicState) -> NextReport | None:
        calendar = state.get("calendar")
        return next_report(state["builder"], calendar.event_date if calendar else None)

    async def write_conclusions(self, state: EconomicState) -> EconomicState:
        report = self._report(state)
        candidates = (
            watch_candidates(state["builder"], state["letter"], report)
            if report
            else []
        )
        with llm_stage("conclusions"):
            short, uncertainties, watch = await state["writer"].conclusions(
                state["frame"],
                state["sheet"],
                analysis_text(
                    state["overview"],
                    state["changes"],
                    state["catalysts"],
                    state["plans"],
                    state["risks"],
                ),
                candidates,
                report,
            )
        return {"in_short": short, "uncertainties": uncertainties, "watch": watch}

    async def assemble(self, state: EconomicState) -> EconomicState:
        writer, letter = state["writer"], state["letter"]
        parts = {
            "overview": state["overview"],
            "changes": state["changes"],
            "catalysts": state["catalysts"],
            "outlook": [o.item for o in letter.outlook],
            "outlook_record": letter.checks,
            "plans": state["plans"],
            "risks": state["risks"],
            "uncertainties": state["uncertainties"],
            "watch": state["watch"],
        }
        refs = {ref for part in parts.values() for ref in cited_refs(part)}
        references, sources = writer.book.cited(refs)
        gaps = [
            *state["selection"].gaps,
            *state["recent"].gaps,
            *state["history"].gaps,
            *state["calendar_gaps"],
            *state["peer_gaps"],
        ]
        thesis = EconomicThesis(
            asset=state["asset"],
            company_name=state["entity"].name,
            researched_at=state["as_of"],
            latest_period_end=state["builder"].trends.latest,
            in_short=state["in_short"],
            label=state["label"],
            references=references,
            sources=sources,
            data_gaps=gaps,
            **parts,
        )
        for note in writer.notes:
            logger.info("thesis.economic.note asset=%s %s", state["asset"], note)
        return {"thesis": thesis, "notes": writer.notes}

    # -- passages --------------------------------------------------------------

    def _new(self, state: EconomicState) -> list[Passage]:
        """Company announcements first, then what the latest report says anew."""
        recent = state["recent"]
        if recent.report is None or recent.prior_report is None:
            return recent.events
        return [
            *recent.events,
            *new_passages(
                recent.report, recent.prior_report, max_chars=self._limits.new
            ),
        ]

    def _letter(self, state: EconomicState) -> list[Passage]:
        letter = state["recent"].letter
        return _within(letter.passages, self._limits.letter) if letter else []

    async def _passages(
        self,
        state: EconomicState,
        questions: tuple[str, ...],
        first: Iterable[Passage] = (),
        *,
        carried: Iterable[str] = (),
        limit: int | None = None,
    ) -> list[str]:
        """Carried, then ``first``, then retrieved passages, within the limit.

        ``carried`` are passages earlier steps cited: a plan to buy a company can
        only be listed if the passage announcing it is shown again.
        """
        book = state["writer"].book
        kept = list(carried)
        room = (limit or self._limits.passages) - len(book.text(kept))
        corpus = corpus_reference(state["entity"], state["selection"])
        if corpus is None:
            raise ServiceError(f"The filing index of {state['asset']} is not ready.")
        bundle = await self._retriever.retrieve(
            questions=questions,
            asset=state["asset"],
            research_id=state["research_id"],
            as_of=state["as_of"],
            corpus=corpus,
        )
        given = list(first)
        seen = {p.evidence.evidence_id for p in given}
        seen |= {record.evidence_id for record in book.sources(kept)}
        for excerpt in bundle.excerpts:
            evidence = filing_evidence(excerpt, retrieved_at=state["as_of"])
            if evidence.evidence_id not in seen:
                section = " > ".join(excerpt.source.section_path)
                given.append(Passage(excerpt.text, section, evidence))
        shown = self._cited(state, _within(given, room))
        return list(dict.fromkeys([*kept, *shown]))

    def _carried(self, state: EconomicState, *parts: object) -> list[str]:
        refs = {ref for part in parts for ref in cited_refs(part)}
        return sorted(
            (r for r in refs if r.startswith("E")), key=lambda ref: int(ref[1:])
        )

    def _cited(self, state: EconomicState, passages: list[Passage]) -> list[str]:
        return [state["writer"].book.passage(p) for p in passages]


def unsupported_reason(entity: SecEntity, filings: list[dict[str, Any]]) -> str | None:
    """The first version covers US companies with ordinary income statements."""
    sic = int(entity.sic) if entity.sic and entity.sic.isdigit() else 0
    if 6000 <= sic < 6200 or sic == 6211 or 6300 <= sic < 6412:
        return "banks, brokers, and insurers report a different kind of accounts."
    if not any(row.get("form") == "10-K" for row in filings):
        return "it files no 10-K; foreign issuers are not covered yet."
    return None


def _within(passages: Iterable[Passage], max_chars: int) -> list[Passage]:
    kept, used = [], 0
    for passage in passages:
        if used + len(passage.text) > max_chars:
            continue
        used += len(passage.text)
        kept.append(passage)
    return kept
