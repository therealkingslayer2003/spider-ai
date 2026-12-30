"""Results as chat blocks. Only layout: every word and number comes from the result."""

from collections.abc import Iterator

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.content import Content
from textual.widget import Widget
from textual.widgets import Link, Static

from app.cli.commands import COMMANDS
from app.cli.setup import SetupField
from app.cli.theme import GRAY, LIGHT, WHITE
from app.workflows.asset_snapshot.schemas import (
    PeerRelationship,
    StockAssetSnapshot,
    StructuralDriver,
    StructuralRisk,
)
from app.workflows.sec_analyst.analyst import CompanyAnswer
from app.workflows.sec_analyst.schemas import AnswerSource

_MATERIALITY = {"high": "●●●", "medium": "●●○", "low": "●○○"}
_PEER_TYPES = {
    "direct_competitor": "direct competitor",
    "indirect_competitor": "indirect competitor",
    "comparable": "comparable company",
    "unclear": "relationship unclear",
}
# The prompt builder's ``data_scope`` codes in words; an unknown code is shown as it is.
_DATA_SCOPES = {
    "profile_only": "the company profile",
    "profile_with_peers": "the company profile and its peers",
    "profile_with_financial_signals": "the company profile and its financials",
    "profile_with_peers_and_financial_signals": (
        "the company profile, its peers and its financials"
    ),
    "fmp_profile_fallback": "the company profile of the backup provider (FMP)",
}
_FROM_MEMORY = "model_static_knowledge_fallback"
_STATUS = {
    "answered": "answered from SEC filings",
    "partial_evidence": "partly answered from SEC filings",
    "insufficient_evidence": "not answered by the SEC filings",
}


class Block(Vertical):
    """One entry of the chat."""


class Row(Horizontal):
    """A marker and a text that wraps beside it, not under it."""

    def __init__(self, marker: str | Content, *body: Widget, classes: str = "") -> None:
        super().__init__(classes=classes)
        self._marker = marker
        self._body = body

    def compose(self) -> ComposeResult:
        yield Static(self._marker, classes="marker", markup=False)
        with Vertical(classes="body"):
            yield from self._body


class SourceLink(Link, can_focus=False):
    """Opens a filing in the browser; the keyboard stays with the input."""


def text(value: str | Content, classes: str = "") -> Static:
    # Model and filing text may contain square brackets, which are not markup here.
    return Static(value, classes=classes, markup=False)


def question(line: str) -> Block:
    return Block(Row("❯", text(line)), classes="question")


def note(message: str) -> Block:
    return Block(Row("·", text(message)), classes="note")


def failure(message: str) -> Block:
    return Block(Row("×", text(message)), classes="failure")


def help_block() -> Block:
    width = max(len(command.usage) for command in COMMANDS) + 3
    lines = [
        Content.assemble((command.usage.ljust(width), WHITE), (command.summary, GRAY))
        for command in COMMANDS
    ]
    return Block(
        *(text(line) for line in lines),
        text(
            "Once a company is chosen, just type your question. "
            "↑ ↓ bring back earlier lines, PgUp and PgDn scroll, "
            "esc stops a running answer.",
            "gap quiet",
        ),
        classes="note",
    )


def setup_block(item: SetupField, progress: str, *, is_set: bool) -> Block:
    state = "already set, enter keeps it" if is_set else "not set, enter skips it"
    title = Content.assemble(
        (item.title, f"bold {WHITE}"), (f"  {progress} · {state}", GRAY)
    )
    return Block(text(title), text(item.purpose), classes="result")


def snapshot_block(snapshot: StockAssetSnapshot) -> Block:
    return Block(*_snapshot(snapshot), classes="result")


def _snapshot(snapshot: StockAssetSnapshot) -> Iterator[Widget]:
    yield _title(snapshot.asset, "asset snapshot")
    if snapshot.data_scope == _FROM_MEMORY:
        yield Row(
            "!",
            text(
                "No company data was found. The model wrote this from memory, so it "
                "may be wrong or out of date. Check the ticker.",
                "warning",
            ),
        )
    yield text(snapshot.summary)
    yield text("Business", "heading")
    yield text(snapshot.business_or_asset_profile)
    yield text("Market context", "heading")
    yield text(snapshot.market_context)
    if snapshot.structural_drivers:
        yield text("What drives it", "heading")
        yield from (_factor(driver) for driver in snapshot.structural_drivers)
    if snapshot.structural_risks:
        yield text("Risks", "heading")
        yield from (_factor(risk) for risk in snapshot.structural_risks)
    if snapshot.peer_landscape:
        yield text("Peers", "heading")
        yield from (_peer(peer) for peer in snapshot.peer_landscape)
    if snapshot.data_scope != _FROM_MEMORY:
        scope = _DATA_SCOPES.get(snapshot.data_scope, snapshot.data_scope)
        yield text(f"Based on {scope}", "gap quiet")


def _factor(factor: StructuralDriver | StructuralRisk) -> Row:
    title = Content.assemble(
        (factor.title, f"bold {WHITE}"), (f"  {factor.materiality} impact", GRAY)
    )
    body = [text(title), text(factor.explanation)]
    if isinstance(factor, StructuralRisk) and factor.related_entities:
        body.append(text(f"Related: {', '.join(factor.related_entities)}", "quiet"))
    return Row(_MATERIALITY[factor.materiality], *body)


def _peer(peer: PeerRelationship) -> Row:
    name = f"{peer.name} ({peer.ticker})" if peer.ticker else peer.name
    title = Content.assemble(
        (name, f"bold {WHITE}"), (f"  {_PEER_TYPES[peer.peer_type]}", GRAY)
    )
    return Row(
        "•", text(title), text(peer.relationship_area, "quiet"), text(peer.why_relevant)
    )


def answer_block(result: CompanyAnswer) -> Block:
    return Block(*_answer(result), classes="result")


def _answer(result: CompanyAnswer) -> Iterator[Widget]:
    answer = result.answer
    yield _title(result.company, _STATUS[answer.status])
    unanswered = answer.status == "insufficient_evidence"
    if unanswered and answer.missing:
        yield text(answer.missing)
    if answer.judgement:
        yield text(answer.judgement)
    for fact in answer.facts:
        numbers = "".join(f"[{number}]" for number in fact.sources)
        name = f"{fact.candidate}: " if fact.candidate else ""
        yield Row(
            "•",
            text(
                Content.assemble(
                    (name, f"bold {WHITE}"), (fact.text, LIGHT), (f" {numbers}", GRAY)
                )
            ),
        )
    if answer.reading:
        yield text("Our reading", "heading")
        yield text(answer.reading)
    if answer.missing and not unanswered:
        yield text("Not in the filings", "heading")
        yield text(answer.missing)
    if answer.sources:
        yield text("Sources", "heading")
        for source in answer.sources:
            yield Row(
                f"[{source.number}]",
                SourceLink(source_label(source), url=source.url, tooltip=source.url),
                classes="source",
            )


def source_label(source: AnswerSource) -> str:
    form = f"{source.form} {source.exhibit}" if source.exhibit else source.form
    label = f"{form}, filed {source.filed:%b %-d, %Y}"
    return f"{label} · {source.section}" if source.section else label


def _title(name: str, kind: str) -> Static:
    return text(Content.assemble((name, f"bold {WHITE}"), (f"  {kind}", GRAY)), "title")
