"""Sections with a scripted model: what is kept, retried, linked, and filled in."""

from collections.abc import Callable
from datetime import date

import pytest
from pydantic import BaseModel

from app.domain.schemas.economic_thesis import Fact, ManagementPlan
from app.grounding.generation import GenerationPolicy
from app.llm.base import BaseChatModelClient
from app.workflows.asset_thesis.economic.letter import LetterFigures
from app.workflows.asset_thesis.economic.references import ReferenceBook
from app.workflows.asset_thesis.economic.sections import SectionWriter, passed, repeated
from app.workflows.asset_thesis.economic.sheet import FactSheet
from app.workflows.asset_thesis.economic.watch import Bar, NextReport, WatchCandidate
from app.workflows.asset_thesis.prompts.economic import CompanyFrame
from tests.thesis.economic.helpers import passage

FRAME = CompanyFrame(
    name="Example Inc",
    asset="EX",
    as_of=date(2026, 12, 17),
    label_type="steady",
    label_reason="It grows slowly.",
    distortion=None,
)
PLAN = ManagementPlan(id="M1", plan=Fact(text="It builds a plant.", refs=["E1"]))


class ScriptedModel(BaseChatModelClient):
    def __init__(self, *answers: dict) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []
        self.systems: list[str | None] = []

    async def generate(
        self,
        message: str,
        *,
        response_schema: type[BaseModel] | None = None,
        system: str | None = None,
    ) -> str | BaseModel:
        self.systems.append(system)
        self.prompts.append(message)
        assert response_schema is not None
        return response_schema.model_validate(self.answers.pop(0))


@pytest.fixture
def make_writer() -> Callable[..., tuple[SectionWriter, ScriptedModel, FactSheet]]:
    def make(*answers):
        model, book = ScriptedModel(*answers), ReferenceBook()
        text = "Spending on the plant: $4.00 billion, +60.0%."
        sheet = FactSheet(cash=[(book.figure(text, []), text)])
        book.passage(passage("We are building a plant that opens in 2027."))
        policy = GenerationPolicy(infra_retries=0, infra_backoff_seconds=0)
        return SectionWriter(model, model, book, policy), model, sheet

    return make


def _risk(title, text, refs, *, plan="M1", source="our_analysis"):
    return {
        "title": title,
        "source": source,
        "fact": {"text": text, "refs": refs},
        "threatens_plan": plan,
        "effect": "Less cash is left to finish the plant.",
    }


async def test_a_risk_is_linked_to_a_plan_that_exists(make_writer):
    bad = _risk("Cost", "Spending rose 60%.", ["F1"], plan="M7")
    writer, model, sheet = make_writer({"risks": [bad]}, {"risks": [bad]})

    risks = await writer.risks(FRAME, sheet, [], [], [PLAN], ["E1"])

    assert "M7 is not a plan" in model.prompts[1]
    assert "M1: It builds a plant." in model.prompts[0]
    assert risks[0].threatens_plan is None


async def test_only_the_unsupported_risk_is_dropped_after_one_retry(make_writer):
    good = _risk("Cost", "Spending rose 60% to $4.0 billion.", ["F1"])
    bad = _risk("Debt", "Debt is $90 billion.", ["F1"])
    writer, model, sheet = make_writer({"risks": [good, bad]}, {"risks": [good, bad]})

    risks = await writer.risks(FRAME, sheet, [], [], [PLAN], [])

    assert len(model.prompts) == 2
    assert [r.title for r in risks] == ["Cost"]
    assert any("Debt" in note for note in writer.notes)


async def test_management_is_the_source_only_with_a_passage(make_writer):
    claimed = _risk("Cost", "Spending rose 60%.", ["F1"], source="management")
    writer, _, sheet = make_writer({"risks": [claimed]}, {"risks": [claimed]})

    risks = await writer.risks(FRAME, sheet, [], [], [PLAN], [])

    assert risks[0].source == "our_analysis"


async def test_plans_get_ids_and_lose_unsupported_progress(make_writer):
    row = {
        "plan": {"text": "It is building a plant.", "refs": ["E1"]},
        "target": "opens in 2027",
        "progress": {"text": "It spent $7 billion.", "refs": ["F1"]},
    }
    writer, _, sheet = make_writer({"plans": [row]}, {"plans": [row]})

    plans = await writer.plans(FRAME, sheet, LetterFigures(), ["E1"])

    assert plans[0].id == "M1"
    assert plans[0].progress is None


def _conclusions(bar: str | None = "W1b") -> dict:
    return {
        "in_short": ["It builds a plant."],
        "uncertainties": [
            {
                "question": "Will the plant fill up?",
                "why_open": {"text": "It opens in 2027.", "refs": ["E1"]},
                "reading": "Demand is there.",
                "bar": bar,
                "holds_when": "at_or_above",
                "event": None,
                "event_refs": [],
                "if_holds": "Demand pays for the plant.",
                "if_breaks": "The plant is built on debt.",
            }
        ],
    }


REPORT = NextReport("Q4 FY2026", date(2026, 12, 31), "In January.", "The 10-K.")
MENU = [
    WatchCandidate(
        "W1",
        "Revenue in Q4 FY2026",
        "Management expects $9 million to $10 million.",
        (),
        (
            Bar("W1a", "$9 million, the low end of management's forecast"),
            Bar("W1b", "$10 million, the top of management's forecast"),
        ),
    )
]


async def test_code_writes_both_outcomes_from_the_chosen_threshold(make_writer):
    writer, _, sheet = make_writer(_conclusions())

    _, uncertainties, watch = await writer.conclusions(FRAME, sheet, "", MENU, REPORT)

    top = "$10 million, the top of management's forecast"
    assert uncertainties[0].holds_if == f"Revenue in Q4 FY2026 at or above {top}."
    assert uncertainties[0].breaks_if == f"Revenue in Q4 FY2026 below {top}."
    assert watch[0].level == "Management expects $9 million to $10 million."
    assert (watch[0].when, watch[0].where) == ("In January.", "The 10-K.")
    assert watch[0].question == "Will the plant fill up?"


async def test_an_unknown_threshold_is_retried_then_dropped(make_writer):
    writer, model, sheet = make_writer(_conclusions("W9a"), _conclusions("W9a"))

    _, uncertainties, watch = await writer.conclusions(FRAME, sheet, "", MENU, REPORT)

    assert "W9a is not a threshold" in model.prompts[1]
    assert uncertainties == [] and watch == []


async def test_a_conflict_in_the_figures_must_be_addressed(make_writer):
    writer, model, sheet = make_writer(_conclusions(), _conclusions())
    text = "Profit rose, but cash from operations fell 25%."
    sheet.tensions = [(writer.book.figure(text, []), text)]

    await writer.conclusions(FRAME, sheet, "", MENU, REPORT)
    assert "nobody explains F2" in model.prompts[1]

    model.answers = [_conclusions()]
    await writer.conclusions(FRAME, sheet, "Cash fell. [F2]", MENU, REPORT)
    assert len(model.prompts) == 3


async def test_sections_get_the_rules_as_a_system_message(make_writer):
    writer, model, sheet = make_writer(_conclusions())

    await writer.conclusions(FRAME, sheet, "", MENU, REPORT)

    assert model.systems[0] is not None and "## Rules" in model.systems[0]
    assert "## Rules" not in model.prompts[0]


def test_an_item_that_says_the_same_as_an_earlier_one_is_a_repeat():
    change = Fact(text="Revenue grew 10% to $5 billion on data center demand.", refs=[])
    same = Fact(text="Data center demand: revenue grew 10% to $5 billion.", refs=[])
    other = Fact(text="The company will repay $1 billion of notes in March.", refs=[])

    assert repeated(same, [("Growth", change)]) == "Growth"
    assert repeated(other, [("Growth", change)]) is None


def test_a_timing_that_has_passed_is_found():
    today = date(2026, 12, 17)

    assert passed("Closed on 2026-07-30.", today)
    assert passed("July 30, 2026", today)
    assert not passed(
        "Closed on 2026-07-30; the cash effect shows in coming quarters.", today
    )
    assert not passed("Expected around February 25, 2027.", today)
    assert not passed("no date given", today)


def _leaning(reading: str, holds_when: str = "at_or_above", **extra) -> dict:
    draft = _conclusions("W1b")
    draft["uncertainties"][0] |= {
        "reading": reading,
        "holds_when": holds_when,
        "if_holds": "Demand pays for the plant.",
        "if_breaks": "The plant is built on debt.",
    } | extra
    return draft


async def test_a_reading_must_point_the_way_its_test_holds(make_writer):
    fall = _leaning("Revenue will fall short of the top.")
    writer, model, sheet = make_writer(fall, fall)

    _, uncertainties, _ = await writer.conclusions(FRAME, sheet, "", MENU, REPORT)

    assert "describes a fall in Revenue in Q4 FY2026" in model.prompts[1]
    assert uncertainties == []


async def test_beating_the_forecast_needs_a_passage_that_says_why(make_writer):
    outside = [
        WatchCandidate(
            "W1",
            "Revenue in Q4 FY2026",
            "Management expects $9 million to $10 million.",
            (),
            (
                Bar(
                    "W1b", "$12 million, which keeps the last quarter's growth", "above"
                ),
            ),
        )
    ]
    weak = _leaning("Revenue will rise past it.")
    weak["uncertainties"][0]["why_open"] = {"text": "It builds a plant.", "refs": []}
    writer, model, sheet = make_writer(weak, _leaning("Revenue will rise past it."))

    _, uncertainties, _ = await writer.conclusions(FRAME, sheet, "", outside, REPORT)

    assert "beating management's own forecast" in model.prompts[1]
    assert "outside: above management's forecast" in model.prompts[0]
    assert len(uncertainties) == 1


async def test_a_cash_reading_must_cite_where_cash_came_from(make_writer):
    squeeze = _risk(
        "Cash squeeze",
        "Spending on the plant: $4.00 billion, +60.0%.",
        ["F1"],
    ) | {"effect": "The company may need to raise more debt."}
    writer, model, sheet = make_writer({"risks": [squeeze]}, {"risks": [squeeze]})
    writer.anchors = {"cash": "F1"}
    assert await writer.risks(FRAME, sheet, [], [], [PLAN], [])
    assert len(model.prompts) == 1

    writer, model, sheet = make_writer({"risks": [squeeze]}, {"risks": [squeeze]})
    writer.anchors = {"cash": "F9"}
    await writer.risks(FRAME, sheet, [], [], [PLAN], [])
    assert "cite F9 as well" in model.prompts[1]
