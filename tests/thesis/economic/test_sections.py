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
from app.workflows.asset_thesis.economic.sections import SectionWriter
from app.workflows.asset_thesis.economic.sheet import FactSheet
from app.workflows.asset_thesis.economic.watch import NextReport, WatchCandidate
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

    async def generate(
        self, message: str, *, response_schema: type[BaseModel] | None = None
    ) -> str | BaseModel:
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

    risks = await writer.risks(FRAME, sheet, [], [PLAN], ["E1"])

    assert "M7 is not a plan" in model.prompts[1]
    assert "M1: It builds a plant." in model.prompts[0]
    assert risks[0].threatens_plan is None


async def test_only_the_unsupported_risk_is_dropped_after_one_retry(make_writer):
    good = _risk("Cost", "Spending rose 60% to $4.0 billion.", ["F1"])
    bad = _risk("Debt", "Debt is $90 billion.", ["F1"])
    writer, model, sheet = make_writer({"risks": [good, bad]}, {"risks": [good, bad]})

    risks = await writer.risks(FRAME, sheet, [], [PLAN], [])

    assert len(model.prompts) == 2
    assert [r.title for r in risks] == ["Cost"]
    assert any("Debt" in note for note in writer.notes)


async def test_management_is_the_source_only_with_a_passage(make_writer):
    claimed = _risk("Cost", "Spending rose 60%.", ["F1"], source="management")
    writer, _, sheet = make_writer({"risks": [claimed]}, {"risks": [claimed]})

    risks = await writer.risks(FRAME, sheet, [], [PLAN], [])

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


def _conclusions() -> dict:
    return {
        "in_short": ["It builds a plant."],
        "uncertainties": [
            {
                "question": "Will the plant fill up?",
                "why_open": {"text": "It opens in 2027.", "refs": ["E1"]},
                "reading": "Demand is there.",
                "holds_if": "Orders arrive before it opens.",
                "breaks_if": "It opens without orders.",
            }
        ],
        "watch": [
            {
                "question": 1,
                "candidate": "W1",
                "event": None,
                "refs": [],
                "if_better": "Demand pays for the plant.",
                "if_worse": "The plant is built on debt.",
            }
        ],
    }


REPORT = NextReport("Q4 FY2026", date(2026, 12, 31), "In January.", "The 10-K.")
MENU = [WatchCandidate("W1", "Revenue", "$10 million keeps the pace.", ())]


async def test_watch_levels_come_from_code(make_writer):
    writer, _, sheet = make_writer(_conclusions())

    _, uncertainties, watch = await writer.conclusions(FRAME, sheet, "", MENU, REPORT)

    assert uncertainties[0].why_open.refs == ["E1"]
    assert watch[0].level == "$10 million keeps the pace."
    assert (watch[0].when, watch[0].where) == ("In January.", "The 10-K.")
    assert watch[0].question == "Will the plant fill up?"


async def test_a_conflict_in_the_figures_must_be_addressed(make_writer):
    writer, model, sheet = make_writer(_conclusions(), _conclusions())
    text = "Profit rose, but cash from operations fell 25%."
    sheet.tensions = [(writer.book.figure(text, []), text)]

    await writer.conclusions(FRAME, sheet, "", MENU, REPORT)
    assert "nobody explains F2" in model.prompts[1]

    model.answers = [_conclusions()]
    await writer.conclusions(FRAME, sheet, "Cash fell. [F2]", MENU, REPORT)
    assert len(model.prompts) == 3
