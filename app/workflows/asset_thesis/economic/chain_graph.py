"""The chain thesis graph: the same sources and facts, then chains instead of
six free-standing sections.

    resolve_issuer → [index_filings ∥ read_recent ∥ load_history ∥ load_calendar]
      → load_peers → read_special_costs → write_facts → read_letters
      → write_business (its claims checked)
      → write_chains → check_chains → write_conclusions → assemble

``split`` asks for chains one topic at a time, each with only that topic's
passages and figures, checks each topic's chains in their own call, and then
leaves out chains that tell the same story twice;
``single`` asks once with all the material and checks once. Both are kept so the
two can be compared on the same companies.
"""

from dataclasses import dataclass
from typing import Literal

from langgraph.graph import END, START, StateGraph

from app.domain.schemas.economic_chains import (
    BusinessView,
    Chain,
    ChainThesis,
    OpenQuestion,
    WatchSignal,
    chain_refs,
)
from app.grounding.generation import generate_checked
from app.llm.tracing import llm_stage
from app.workflows.asset_thesis.economic.chains import ChainWriter
from app.workflows.asset_thesis.economic.checks import listed
from app.workflows.asset_thesis.economic.graph import (
    _OVERVIEW,
    _PLANS,
    EconomicState,
    EconomicThesisGraph,
)
from app.workflows.asset_thesis.economic.references import ReferenceBook
from app.workflows.asset_thesis.economic.special_costs import (
    SpecialCostsDraft,
    special_cost_problems,
    special_costs,
)
from app.workflows.asset_thesis.prompts.economic import (
    retry_prompt,
    special_costs_prompt,
)

ChainMode = Literal["single", "split"]
# One call on all the material may find as many chains as the topics together.
_SINGLE_COUNT = (
    "four to eight, with at least one change that already shows in the figures, the "
    "catalysts the material has, and one risk for each new bet on how the bet itself "
    "could fail"
)
_SINGLE_AT_LEAST = 4
# Every chain is sized against these, whatever its topic.
_SCALE = ("results", "lines")


@dataclass(frozen=True)
class Topic:
    name: str
    figures: tuple[str, ...]
    questions: tuple[str, ...]
    news: bool = False
    count: str = "none to three"
    detail: str = ""
    # Whether the bets lead this topic; the others start from their own passages.
    bets: bool = False


# Topics every US 10-K and 10-Q covers, so none is tuned to one company.
TOPICS = (
    Topic(
        "what the company announced and what is new in its latest report",
        ("results", "tensions", "leadership", "outlook"),
        (),
        news=True,
        bets=True,
    ),
    Topic(
        "growth bets: new products, markets, and capacity",
        ("lines", "measures", "outlook"),
        (
            "What new products, markets, or capacity is the company investing in?",
            "What capital expenditures or investments does the company plan?",
            "What acquisitions, partnerships, or launches were announced?",
        ),
        bets=True,
    ),
    Topic(
        "customers and demand",
        ("lines", "measures", "results"),
        (
            "Which customers, partners, or countries is revenue concentrated in?",
            "What drives demand and pricing for the main products?",
            "Does the company finance, invest in, or guarantee its customers?",
        ),
    ),
    Topic(
        "money owed, funding, and capital returns",
        ("cash", "results"),
        (
            "What purchase commitments, guarantees, or leases has the company made?",
            "How is the company funded: debt, borrowing, and its maturities?",
            "What share repurchase and dividend decisions were made?",
        ),
    ),
    Topic(
        "legal, regulatory, and leadership",
        ("leadership",),
        (
            "What lawsuits or government investigations is the company part of?",
            "What regulation, export rules, or taxes could change the business?",
            "What changes in executives or the board were reported?",
        ),
    ),
    Topic(
        "costs, supply, and margins",
        ("results", "lines", "tensions"),
        (
            "What supply, manufacturing, or capacity limits does the company face?",
            "What is driving the company's costs and margins?",
            "What restructuring or cost reductions are under way?",
        ),
    ),
)


def _bet_failure(business: BusinessView) -> Topic | None:
    """How the bets not yet earning could fail; funding them is another topic.

    A note that only asks whether a bet can be paid for misses the larger danger,
    that a rival's product wins or customers do not pay.
    """
    bets = [b.name for b in business.bets if b.today == "new"]
    bets = bets or [b.name for b in business.bets[:1]]
    if not bets:
        return None
    return Topic(
        "how the bets could fail",
        ("lines", "measures", "outlook"),
        tuple(
            question
            for name in bets
            for question in (
                f"Who competes with the company in {name}?",
                f"What has to go right for {name} to earn money?",
            )
        ),
        count="one risk for each of these bets",
        bets=True,
        detail=(
            f"The bets: {'; '.join(bets)}. Look at the bet on its own terms: a "
            "rival's product wins, customers do not pay, or it does not work or comes "
            "late. What the company has already put into the bet is known today and "
            "can be the start. How the bet is funded is another topic."
        ),
    )


def topics(business: BusinessView) -> list[Topic]:
    failure = _bet_failure(business)
    return [*TOPICS[:2], *([failure] if failure else []), *TOPICS[2:]]


class ChainState(EconomicState, total=False):
    special_cost_notes: list[str]
    chain_writer: ChainWriter
    business: BusinessView
    chains: list[Chain]
    questions: list[OpenQuestion]
    signals: list[WatchSignal]
    chain_thesis: ChainThesis


class ChainThesisGraph(EconomicThesisGraph):
    def __init__(self, *, mode: ChainMode, topic_max_chars: int, **kwargs) -> None:
        if topic_max_chars <= 0:
            raise ValueError("The passage limit of a topic must be positive.")
        self._mode = mode
        self._topic_max_chars = topic_max_chars
        super().__init__(**kwargs)

    def _build_graph(self):
        graph = StateGraph(ChainState)
        sources = [
            self.index_filings,
            self.read_recent,
            self.load_history,
            self.load_calendar,
        ]
        steps = [
            self.load_peers,
            self.read_special_costs,
            self.write_facts,
            self.read_letters,
            self.write_business,
            self.write_chains,
            self.check_chains,
            self.write_chain_conclusions,
            self.assemble_chains,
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

    async def read_special_costs(self, state: ChainState) -> ChainState:
        """Before the facts, so every margin is also given without these costs."""
        letter, latest = state["recent"].letter, state["history"].latest_quarter_end
        if letter is None or latest is None:
            return {"special_costs": []}
        # A book of its own: these passages are numbered again when a claim cites
        # them, and the facts carry the source.
        book = ReferenceBook()
        refs = [book.passage(p) for p in letter.passages]
        with llm_stage("special costs"):
            result = await generate_checked(
                self._copier,
                special_costs_prompt(
                    company=state["entity"].name,
                    letter=listed(
                        zip(refs, (p.text for p in letter.passages), strict=True)
                    ),
                    filed_on=letter.filed_on,
                ),
                SpecialCostsDraft,
                lambda draft: special_cost_problems(draft, book),
                retry_prompt,
                stage="special costs",
                policy=self._policy,
            )
        return {
            "special_costs": special_costs(result.draft, latest, book),
            "special_cost_notes": result.notes,
        }

    async def write_business(self, state: ChainState) -> ChainState:
        writer = ChainWriter(self._llm, state["writer"].book, self._policy)
        passages = await self._passages(state, _OVERVIEW + _PLANS, self._letter(state))
        with llm_stage("business"):
            business = await writer.business(
                state["frame"], state["sheet"].render(), passages
            )
        with llm_stage("check: business"):
            business = await writer.check_business(business)
        return {"chain_writer": writer, "business": business}

    async def write_chains(self, state: ChainState) -> ChainState:
        writer, sheet = state["chain_writer"], state["sheet"]
        today = state["as_of"].date()
        carried = self._bet_refs(state)
        chosen = topics(state["business"])
        if self._mode == "single":
            questions = tuple(q for t in chosen for q in t.questions)
            first = [*self._new(state), *self._letter(state)]
            passages = await self._passages(state, questions, first, carried=carried)
            with llm_stage("chains"):
                chains = await writer.chains(
                    state["frame"],
                    topic="the whole business",
                    business=state["business"],
                    figures=sheet.render(),
                    passages=passages,
                    today=today,
                    count=_SINGLE_COUNT,
                    at_least=_SINGLE_AT_LEAST,
                )
            return {"chains": chains}
        chains: list[Chain] = []
        for topic in chosen:
            of_bets = carried if topic.bets else []
            if topic.news:
                news = self._cited(state, [*self._new(state), *self._letter(state)])
                passages = list(dict.fromkeys([*of_bets, *news]))
            else:
                passages = await self._passages(
                    state,
                    topic.questions,
                    carried=of_bets,
                    limit=self._topic_max_chars,
                )
            with llm_stage(f"chains: {topic.name}"):
                chains += await writer.chains(
                    state["frame"],
                    topic=topic.name,
                    business=state["business"],
                    figures=sheet.render(*dict.fromkeys([*_SCALE, *topic.figures])),
                    passages=passages,
                    today=today,
                    found=chains,
                    count=topic.count,
                    detail=topic.detail,
                    bets_in_full=topic.bets,
                )
        return {"chains": chains}

    def _bet_refs(self, state: ChainState) -> list[str]:
        """Passages the bets cite, shown again so a chain can cite them too."""
        refs = chain_refs(state["business"].bets)
        return sorted(
            (r for r in refs if r.startswith("E")), key=lambda ref: int(ref[1:])
        )

    async def check_chains(self, state: ChainState) -> ChainState:
        writer, chains = state["chain_writer"], state["chains"]
        if self._mode == "single":
            with llm_stage("check"):
                return {"chains": await writer.check(chains, "all")}
        checked: list[Chain] = []
        for topic in dict.fromkeys(c.topic for c in chains):
            group = [c for c in chains if c.topic == topic]
            with llm_stage(f"check: {topic}"):
                checked += await writer.check(group, topic)
        with llm_stage("repeats"):
            return {"chains": await writer.distinct(checked)}

    async def write_chain_conclusions(self, state: ChainState) -> ChainState:
        writer = state["chain_writer"]
        with llm_stage("conclusions"):
            short, questions, signals = await writer.conclusions(
                state["frame"], state["business"], state["chains"], self._report(state)
            )
        return {"in_short": short, "questions": questions, "signals": signals}

    async def assemble_chains(self, state: ChainState) -> ChainState:
        writer = state["chain_writer"]
        parts = [state["business"], state["chains"], state["questions"]]
        parts.append(state["signals"])
        references, sources = writer.book.cited(chain_refs(parts))
        gaps = [
            *state["selection"].gaps,
            *state["recent"].gaps,
            *state["history"].gaps,
            *state["calendar_gaps"],
            *state["peer_gaps"],
        ]
        notes = [
            *state.get("special_cost_notes", []),
            *state["writer"].notes,
            *writer.notes,
        ]
        thesis = ChainThesis(
            asset=state["asset"],
            company_name=state["entity"].name,
            researched_at=state["as_of"],
            latest_period_end=(
                str(state["builder"].trends.latest)
                if state["builder"].trends.latest
                else None
            ),
            mode=self._mode,
            label=state["label"],
            in_short=state["in_short"],
            business=state["business"],
            chains=state["chains"],
            questions=state["questions"],
            watch=state["signals"],
            references=references,
            sources=sources,
            data_gaps=gaps,
        )
        return {"chain_thesis": thesis, "notes": notes}
