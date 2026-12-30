"""Regression cases for direct monetary claims in SEC period tables."""

import json
from pathlib import Path

import pytest

from evals.thesis_rag.numeric_support import (
    missing_fiscal_period_citation,
    numeric_table_mismatch,
)

DATASET = Path("evals/datasets/thesis_rag_gold.jsonl")
CALIBRATION = Path("evals/datasets/thesis_rag_judge_calibration.jsonl")


@pytest.mark.parametrize(
    ("example_id", "contradicted"),
    [
        ("ma_correct_fact", False),
        ("ma_wrong_number", True),
        ("ma_wrong_period", True),
        ("ma_category_correct", False),
        ("nvda_segment_correct", False),
        ("nvda_segment_wrong_columns", True),
        ("nvda_china_wrong_period", True),
        ("amzn_aws_correct", False),
        ("amzn_aws_swapped_years", True),
    ],
)
def test_period_table_claims_use_the_cited_columns(
    example_id: str, contradicted: bool
) -> None:
    cases = {item["case_id"]: item for item in map(json.loads, DATASET.open())}
    examples = {
        item["example_id"]: item for item in map(json.loads, CALIBRATION.open())
    }
    example = examples[example_id]
    answer = example["answer"]["answer"]
    cited = {
        f"E{position}": passage["text"]
        for position, passage in enumerate(
            cases[example["case_id"]]["gold_evidence"], 1
        )
        if f"E{position}" in answer["evidence_ids"]
    }
    assert bool(numeric_table_mismatch(answer["text"], cited)) is contradicted


def test_ambiguous_or_calculated_claims_defer_to_semantic_judge() -> None:
    cited = {
        "E1": "Three Months Ended | Six Months Ended\n"
        "2026 | 2025 | 2026 | 2025\n"
        "Net revenue | $ | 9,277 | $ | 8,133 | $ | 17,675 | $ | 15,383"
    }
    assert (
        numeric_table_mismatch(
            "Revenue rose by a calculated $1,144 million in Q2 2026.", cited
        )
        is None
    )
    assert (
        numeric_table_mismatch("Reported net revenue was $9,277 million.", cited)
        is None
    )
    assert (
        numeric_table_mismatch(
            "Net revenue for Q2 2026 was $9,277 million.",
            {"E1": "Net revenue was $9,277 million."},
        )
        is None
    )


def test_fiscal_year_is_not_mistaken_for_table_calendar_year() -> None:
    cited = {
        "E1": "Three Months Ended | Six Months Ended\n"
        "2026 | 2025 | 2026 | 2025\n"
        "Revenue | $ | 96,221 | $ | 46,743 | $ | 183,569 | $ | 90,550",
        "E2": "Second Quarter of Fiscal Year 2027 Summary\n"
        "Three Months Ended Jul 26, 2026\nRevenue | 96,221",
    }
    assert (
        numeric_table_mismatch("Q2 FY2027 revenue was $96,221 million.", cited) is None
    )
    assert (
        missing_fiscal_period_citation("Q2 FY2027 revenue was $96,221 million.", cited)
        is None
    )


def test_fiscal_claim_needs_a_cited_explicit_period_label() -> None:
    table = "Three Months Ended Jul 26, 2026\nRevenue | $ | 96,221"
    claim = "Actual Q3 FY2027 revenue was $96,221 million."
    assert missing_fiscal_period_citation(claim, {"E1": table}) == (
        "The cited excerpts do not establish Q3 FY2027 for this amount"
    )
    assert (
        missing_fiscal_period_citation(
            "Actual Q3 FY2027 revenue was 96,221 million.", {"E1": table}
        )
        == "The cited excerpts do not establish Q3 FY2027 for this amount"
    )
    assert (
        missing_fiscal_period_citation(
            "Q2 FY2027 revenue was $96,221 million.",
            {
                "E1": table,
                "E2": "Second Quarter of Fiscal Year 2027 Summary\n"
                "Three Months Ended Jul 26, 2026",
            },
        )
        is None
    )
