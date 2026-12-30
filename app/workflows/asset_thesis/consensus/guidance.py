"""T2 guidance extraction: one structured call, then code checks.

The model copies management's outlook as printed. Code then:
- drops an item that cites no excerpt;
- drops a result of a period already reported: guidance looks forward;
- clears low/high when a number does not appear in the cited excerpts;
- scales amounts and converts percentages to decimals;
- compares a fiscal-year revenue or EPS outlook with the consensus figure, EPS
  only on the basis (GAAP or adjusted) analysts forecast.
"""

import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field, FiniteFloat

from app.domain.schemas.asset_thesis import (
    ConsensusFigure,
    EpsBasis,
    GuidanceItem,
    Text,
    ThesisEvidence,
)
from app.filings.context_builder import SecFilingContextBuilder
from app.grounding.generation import GenerationPolicy
from app.llm.base import BaseChatModelClient
from app.workflows.asset_thesis.analysis import build_registry
from app.workflows.asset_thesis.generation import generate_section
from app.workflows.asset_thesis.prompts.guidance import ThesisGuidancePromptBuilder
from app.workflows.asset_thesis.section_retrieval import SectionRetriever
from app.workflows.asset_thesis.state import PreparedThesisData

logger = logging.getLogger(__name__)
_STAGE = "guidance"
_SCALE = {"units": 1.0, "thousands": 1e3, "millions": 1e6, "billions": 1e9}
_QUARTER = re.compile(
    r"\b(?:(first|second|third|fourth)[- ]quarter|q([1-4]))\b", re.IGNORECASE
)
_QUARTER_NUMBER = {"first": 1, "second": 2, "third": 3, "fourth": 4}
_PAST = re.compile(
    r"\b(was|were|increased|decreased|grew|rose|fell|declined)\b", re.IGNORECASE
)
_FORWARD = re.compile(
    r"\b(expect\w*|anticipat\w*|outlook|guid\w*|forecast\w*|project\w*|target\w*|"
    r"will|should|plan\w*|estimat\w*|reaffirm\w*|rais\w*|maintain\w*)\b",
    re.IGNORECASE,
)
_PERIOD_SLACK = timedelta(days=30)
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


class GuidanceDraftItem(BaseModel):
    metric: Literal["revenue", "eps", "operating_margin", "other"]
    statement: Text
    period: Text
    period_type: Literal["quarter", "fiscal_year"]
    fiscal_year: int | None
    low: FiniteFloat | None
    high: FiniteFloat | None
    scale: Literal["units", "thousands", "millions", "billions"] | None
    unit: Literal["USD", "USD_per_share", "growth_rate", "margin"] | None
    eps_basis: EpsBasis | None = None
    evidence_ids: list[Text]


class GuidanceDraft(BaseModel):
    items: list[GuidanceDraftItem] = Field(max_length=6)


@dataclass
class GuidanceOutcome:
    items: list[GuidanceItem]
    evidence: list[ThesisEvidence]
    notes: list[str] = field(default_factory=list)


class ThesisGuidanceService:
    def __init__(
        self,
        retriever: SectionRetriever,
        packer: SecFilingContextBuilder,
        prompts: ThesisGuidancePromptBuilder,
        llm: BaseChatModelClient,
        *,
        policy: GenerationPolicy,
    ) -> None:
        self._retriever = retriever
        self._packer = packer
        self._prompts = prompts
        self._llm = llm
        self._policy = policy

    async def extract(
        self,
        *,
        asset: str,
        research_id: str,
        as_of: datetime,
        prepared: PreparedThesisData,
        figures: list[ConsensusFigure],
    ) -> GuidanceOutcome:
        corpus = prepared.filings_index
        if corpus is None:
            return GuidanceOutcome([], [], [f"{_STAGE}: no filing corpus"])
        prompt = self._prompts.prompt(
            asset=asset,
            company_name=prepared.entity.name if prepared.entity else asset,
            as_of=as_of,
        )
        bundle = await self._retriever.retrieve(
            questions=self._prompts.questions,
            asset=asset,
            research_id=research_id,
            as_of=as_of,
            corpus=corpus,
        )
        packed = self._packer.pack(bundle, prompt=prompt)
        registry = build_registry(packed, [], retrieved_at=as_of, stage=_STAGE)
        generation = await generate_section(
            self._llm,
            prompt.render(packed.formatted_context),
            GuidanceDraft,
            registry,
            stage=_STAGE,
            policy=self._policy,
        )
        notes = list(generation.notes)
        texts = {label: excerpt.text for label, excerpt in packed.citations.items()}
        checked: list[GuidanceDraftItem] = []
        for item in generation.draft.items:
            cited = [texts[label] for label in item.evidence_ids if label in texts]
            if not cited:
                notes.append(f"{_STAGE}: dropped '{item.period}' outlook: no excerpt")
                continue
            if _already_reported(item, prepared):
                notes.append(
                    f"{_STAGE}: dropped '{item.period}' outlook: it states a result "
                    "already reported, not guidance"
                )
                continue
            if not all(
                value is None or _printed(value, cited)
                for value in (item.low, item.high)
            ):
                notes.append(
                    f"{_STAGE}: cleared numbers of '{item.period}' outlook: not in "
                    "the cited excerpts"
                )
                item = item.model_copy(update={"low": None, "high": None})
            checked.append(item)
        draft, cited_records, resolve_notes = registry.resolve(
            GuidanceDraft(items=checked)
        )
        notes.extend(f"{_STAGE}: {n}" for n in resolve_notes)
        items = [_finalize(item, figures) for item in draft.items if item.evidence_ids]
        logger.info(
            "thesis.guidance.done asset=%s items=%d notes=%d",
            asset,
            len(items),
            len(notes),
        )
        return GuidanceOutcome(items, cited_records, notes)


def _already_reported(item: GuidanceDraftItem, prepared: PreparedThesisData) -> bool:
    """Does the item describe a period whose results are out?"""
    if _PAST.search(item.statement) and not _FORWARD.search(item.statement):
        return True
    financials = prepared.financials
    if financials is None or not financials.fiscal_year_ends:
        return False
    year_end = financials.fiscal_year_ends[0]
    if item.fiscal_year is None:
        return False
    if item.period_type == "fiscal_year":
        return item.fiscal_year <= year_end.year
    match = _QUARTER.search(item.period)
    if match is None or not financials.quarterly:
        return False
    number = int(match[2]) if match[2] else _QUARTER_NUMBER[match[1].lower()]
    end: date = year_end + timedelta(
        days=round(365.25 * (item.fiscal_year - year_end.year) - 91.3 * (4 - number))
    )
    reported = max(i.period_end for i in financials.quarterly)
    return end <= reported + _PERIOD_SLACK


def _printed(value: float, texts: list[str]) -> bool:
    for text in texts:
        for match in _NUMBER.findall(text):
            if abs(float(match.replace(",", "")) - value) < 1e-9:
                return True
    return False


def _finalize(item: GuidanceDraftItem, figures: list[ConsensusFigure]) -> GuidanceItem:
    low, high, unit = item.low, item.high, item.unit
    if low is None and high is None:
        unit = None
    elif unit == "USD":
        factor = _SCALE[item.scale or "units"]
        low = low * factor if low is not None else None
        high = high * factor if high is not None else None
    elif unit in ("growth_rate", "margin"):
        low = low / 100 if low is not None else None
        high = high / 100 if high is not None else None
    return GuidanceItem(
        metric=item.metric,
        statement=item.statement,
        period=item.period,
        fiscal_year=item.fiscal_year,
        low=low,
        high=high,
        unit=unit,
        eps_basis=item.eps_basis if item.metric == "eps" else None,
        vs_consensus=_vs_consensus(item, low, high, unit, figures),
        evidence_ids=item.evidence_ids,
    )


def _vs_consensus(
    item: GuidanceDraftItem,
    low: float | None,
    high: float | None,
    unit: str | None,
    figures: list[ConsensusFigure],
) -> float | None:
    """Guidance midpoint against the consensus for the same metric and year."""
    if item.period_type != "fiscal_year" or item.metric not in ("revenue", "eps"):
        return None
    values = [v for v in (low, high) if v is not None]
    if not values:
        return None
    mid = sum(values) / len(values)
    figure = next(
        (
            f
            for f in figures
            if f.item.startswith(item.metric) and f.fiscal_year == item.fiscal_year
        ),
        None,
    )
    if figure is None:
        return None
    if item.metric == "eps" and (
        item.eps_basis is None or item.eps_basis != figure.eps_basis
    ):
        return None  # GAAP and adjusted EPS are different measures.
    if unit in ("USD", "USD_per_share") and figure.average > 0:
        return mid / figure.average - 1
    if unit == "growth_rate" and figure.growth is not None:
        # Both grow from the same reported base, so the ratio of the two
        # implied levels is (1 + guided growth) / (1 + consensus growth).
        return (1 + mid) / (1 + figure.growth) - 1
    return None
