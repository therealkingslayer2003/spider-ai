"""Thesis v1 eval harness: claims, E1 behaviour, E2 judge and calibration."""

from collections import Counter
from datetime import UTC, datetime
from typing import Any

import pytest

from app.domain.schemas.asset_thesis import StockAssetThesis
from evals.common.judge_client import JudgeOutputError
from evals.thesis.behaviour import (
    _ANALYST_REASONS,
    categorize,
    check_run,
    render_markdown,
    summarize,
)
from evals.thesis.calibrate import agreement, read_sheet, render_sheet, sample_claims
from evals.thesis.claims import extract_claims
from evals.thesis.judge import (
    JUDGE_VERSION,
    JudgeResponse,
    judge_claim,
    judge_prompt,
    reusable,
    saved_verdicts,
)
from evals.thesis.judge import summarize as summarize_judged
from evals.thesis.models import Claim, JudgedClaim, RunArtifact
from tests.thesis.test_asset_thesis import thesis_payload  # noqa: F401  (fixture)

AS_OF = datetime(2026, 9, 27, 21, tzinfo=UTC)


def _run(payload: dict[str, Any], **changes: Any) -> RunArtifact:
    values: dict[str, Any] = {
        "ticker": "EXAMPLE",
        "expect": "complete",
        "as_of": AS_OF,
        "research_id": "r1",
        "model": "qwen3:14b",
        "prompt_versions": {"synthesis": "v4"},
        "method_version": "consensus-stances-v1",
        "started_at": AS_OF,
        "seconds": 600.0,
        "status": "completed",
        "inputs_fingerprint": "abc",
        "frozen_fingerprint": "abc",
        "thesis": StockAssetThesis.model_validate(payload),
        "dropped_claims": [
            "risks: dropped risk 'X' with unsupported percentage 55%",
            "synthesis: stance eps_next_year: in_line downgraded to unclear; no",
            "catalysts: retried after citing unsupplied labels E9",
        ],
        "evidence_texts": {
            "filing-2025-business": "Example provides contract services."
        },
    }
    return RunArtifact(**(values | changes))


def test_claims_carry_only_their_own_rendered_sources(thesis_payload):  # noqa: F811
    claims = {c.claim_id: c for c in extract_claims(_run(thesis_payload))}

    business = claims["EXAMPLE:asset_overview.business_description"]
    assert business.section == "overview"
    assert business.evidence == {
        "filing-2025-business": "10-K filed 2026-02-01:\nExample provides contract "
        "services."
    }
    history = claims["EXAMPLE:asset_overview.historical_financial_context[0]"]
    assert (
        "us-gaap:Revenues 2025-01-01 to 2025-12-31: 100.00 USD"
        in (history.evidence["fact-2025-revenue"])
    )
    stance = claims["EXAMPLE:short_thesis_overview.stances[0].reasoning"]
    # A stance is judged with the consensus figure code attached to it.
    assert stance.section == "stances" and stance.evidence_ids == []
    assert stance.evidence == {
        "consensus:revenue_next_year": "Analyst consensus (code-placed) for "
        "revenue_next_year, fiscal year 2027, USD: average=110, low=104, high=115, "
        "analysts=5, growth=0.05"
    }
    # A fact also shows the code figures computed from it.
    assert (
        "Code-computed figures that use this fact:\n- revenue (2025-12-31): "
        in (history.evidence["fact-2025-revenue"])
    )
    risk = claims["EXAMPLE:thesis_risks_and_invalidation.risks[0]"]
    assert risk.text == "Customer renewals may weaken."
    # Market and expectations records render the code figures that cite them.
    summary = claims["EXAMPLE:current_position.business_health.summary"]
    assert summary.evidence_ids == ["fact-2025-revenue"]


def test_code_written_sentences_are_not_judged(thesis_payload):  # noqa: F811
    thesis_payload["current_position"]["price_context"] = {
        "summary": {
            "text": "The computed figures are listed below; the generated summary "
            "was removed because it failed a code check.",
            "evidence_ids": [],
        },
        "metrics": thesis_payload["current_position"]["price_context"]["metrics"],
    }
    ids = {c.claim_id for c in extract_claims(_run(thesis_payload))}
    assert "EXAMPLE:current_position.price_context.summary" not in ids


def test_behaviour_checks_invariants_and_counts(thesis_payload):  # noqa: F811
    thesis_payload["thesis_risks_and_invalidation"]["risks"][0][
        "invalidation_signals"
    ].append(
        {
            "signal": "A customer switches.",
            "direction_if_seen": "below",
            "where": {"form": "8-K", "item": "9.99"},
        }
    )
    thesis_payload["short_thesis_overview"]["investment_thesis"]["text"] = (
        "The stock looks undervalued because analysts believe renewals will hold."
    )
    result = check_run(_run(thesis_payload, frozen_fingerprint="other"))

    assert result.invariants["contract_valid"]
    assert result.invariants["one_stance_per_figure"]
    assert not result.invariants["inputs_frozen"]
    assert not result.invariants["no_valuation_words"]
    assert not result.invariants["no_analyst_reasons"]
    assert result.counts["signals_8k"] == 2
    assert result.counts["signals_8k_valid_item"] == 1  # 1.02 valid, 9.99 not
    assert result.notes_by_category == {
        "unsupported_percentage": 1,
        "stance_downgraded": 1,
        "unsupplied_label": 1,
    }
    assert result.stances == {"revenue_next_year": "unclear"}
    assert result.path_ok
    assert result.counts["claims_uncited"] >= 1  # the limitation sentences


def test_thin_coverage_stance_and_degraded_foreign_filer(thesis_payload):  # noqa: F811
    stance = thesis_payload["short_thesis_overview"]["stances"][0]
    stance["stance"] = "above"
    stance["reasoning"] = {
        "text": "Renewals beat.",
        "evidence_ids": ["fact-2025-revenue"],
    }
    result = check_run(_run(thesis_payload), min_analysts=99)
    assert not result.invariants["thin_coverage_unclear"]
    assert "stance on thin coverage: revenue_next_year" in result.violations

    # A foreign filer may degrade, but only if it says no 10-K is available.
    run = _run(thesis_payload, expect="unsupported_filer")
    assert not check_run(run).path_ok
    thesis_payload["data_coverage"]["latest_10k"] = {
        "status": "unavailable",
        "explanation": "No 10-K is available by as_of.",
        "evidence_ids": [],
    }
    assert check_run(_run(thesis_payload, expect="unsupported_filer")).path_ok


def test_behaviour_summary_counts_expected_failures_apart(thesis_payload):  # noqa: F811
    failed = _run(
        thesis_payload,
        ticker="TSM",
        expect="unsupported_filer",
        status="failed",
        error="ServiceError: no 10-K",
        thesis=None,
    )
    report = summarize([check_run(_run(thesis_payload)), check_run(failed)])

    assert report.summary["completed"] == 1
    assert report.summary["completion_rate_expected_cases"] == 1.0
    assert report.summary["invariant_contract_valid"] == 1.0
    markdown = render_markdown(report)
    assert "| TSM | unsupported_filer | failed | yes |" in markdown
    assert "TSM** (unsupported_filer) failed: ServiceError: no 10-K" in markdown


def test_note_categories():
    assert categorize("dropped catalyst 'A': no supplied evidence") == "no_evidence"
    assert categorize("guidance: cleared numbers of 'FY' outlook") == (
        "guidance_numbers_cleared"
    )
    assert categorize("synthesis: replaced x; it uses the valuation word 'cheap'") == (
        "valuation_word"
    )
    assert categorize("something new") == "other"


class _Judge:
    def __init__(self, *responses: Any) -> None:
        self.responses = list(responses)
        self.prompts: list[str] = []

    async def generate_with_reasoning(
        self, message: str, *, response_schema: Any
    ) -> tuple[Any, str | None]:
        self.prompts.append(message)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response, "The 10-K states the services; no period is given."


async def test_judge_sees_one_claim_with_its_sources_and_retries_once(
    thesis_payload,  # noqa: F811
):
    claim = extract_claims(_run(thesis_payload))[0]
    judge = _Judge(
        TimeoutError(),
        JudgeResponse(
            verdict="partially_supported",
            reason="The period is missing.",
            unsupported_parts=["2025"],
        ),
    )
    judged = await judge_claim(judge, claim, timeout=5, judge="gpt-oss:20b (high)")

    assert judged.verdict == "partially_supported"
    assert judged.judge_reasoning == "The 10-K states the services; no period is given."
    assert judged.judge == "gpt-oss:20b (high)"
    assert judged.reason == "The period is missing. Unsupported: 2025"
    assert "Example provides contract services." in judge.prompts[0]
    assert "(the claim cites no source)" in judge_prompt(
        claim.model_copy(update={"evidence": {}})
    )

    failed = await judge_claim(
        _Judge(ValueError("bad"), ValueError("bad")),  # type: ignore[arg-type]
        claim,
        timeout=5,
    )
    assert failed.verdict is None and failed.error == "ValueError: bad"
    unparsed = JudgeOutputError("Invalid json", reasoning="Checking.", raw_output="{")
    kept = await judge_claim(
        _Judge(unparsed, unparsed),  # type: ignore[arg-type]
        claim,
        timeout=5,
    )
    assert kept.error.startswith("JudgeOutputError: Invalid json")  # type: ignore[union-attr]
    assert (kept.judge_reasoning, kept.judge_raw_output) == ("Checking.", "{")
    summary = summarize_judged([judged, failed])
    assert summary["overall"]["supported_rate"] == 0.0
    assert summary["overall"]["error"] == 1


def test_calibration_sheet_roundtrips_labels_and_stays_blind(
    thesis_payload,  # noqa: F811
    tmp_path,
):
    claims = extract_claims(_run(thesis_payload))
    picked = sample_claims(claims, 6, seed=1)
    sections = [c.section for c in picked]
    assert len(set(sections[:5])) == 5  # one per section before any repeats
    sheet = render_sheet(picked, "runs/x")
    assert "judge:" not in sheet  # labellers never see the judge's verdict
    path = tmp_path / "sheet.md"
    path.write_text(sheet.replace("label:\n", "label: supported\n", 2))

    labelled = read_sheet(path)
    assert [claim for claim, _, _ in labelled] == picked[:2]
    assert {label for _, label, _ in labelled} == {"supported"}

    path.write_text(sheet.replace("label:\n", "label: wrong\n", 1))
    with pytest.raises(SystemExit):
        read_sheet(path)


def test_sampling_spreads_claims_over_companies():
    claims = [
        Claim(
            claim_id=f"{t}:{section}[{i}]",
            ticker=t,
            section=section,
            text="x",
            evidence_ids=[],
            evidence={},
        )
        for t in ("A", "B", "C")
        for section in ("overview", "risks")
        for i in range(5)
    ]
    picked = sample_claims(claims, 6, seed=3)
    assert Counter(c.ticker for c in picked) == {"A": 2, "B": 2, "C": 2}
    assert Counter(c.section for c in picked) == {"overview": 3, "risks": 3}


def test_agreement_reports_kappa_and_problem_detection():
    pairs = [
        ("supported", "supported"),
        ("supported", "unsupported"),
        ("unsupported", "unsupported"),
        ("partially_supported", "supported"),
        ("not_checkable", "not_checkable"),
    ]
    result = agreement(pairs)
    assert result["accuracy"] == 0.6
    # Judge flagged 2 checkable claims, 1 really a problem; 2 real problems.
    assert result["problem_precision"] == 0.5
    assert result["problem_recall"] == 0.5
    assert result["confusion"]["supported"]["unsupported"] == 1
    assert 0 < result["cohens_kappa"] < result["accuracy"]
    assert agreement([]) == {"labelled": 0}


async def test_uncited_absence_statements_are_decided_by_code(
    thesis_payload,  # noqa: F811
):
    claims = {c.claim_id: c for c in extract_claims(_run(thesis_payload))}
    gap = claims["EXAMPLE:thesis_risks_and_invalidation.thesis_gaps[0]"]
    judge = _Judge()  # no responses: any model call would fail
    judged = await judge_claim(judge, gap, timeout=5)  # type: ignore[arg-type]
    assert (judged.verdict, judged.decided_by) == ("not_checkable", "code")
    assert judge.prompts == []


def test_saved_verdicts_are_reused_only_for_the_same_judge_and_claim(
    thesis_payload,  # noqa: F811
    tmp_path,
):
    claim = extract_claims(_run(thesis_payload))[0]
    verdict = JudgedClaim(
        **claim.model_dump(),
        verdict="supported",
        judge="gpt-oss:20b (reasoning high)",
        judge_version=JUDGE_VERSION,
    )
    path = tmp_path / "judged.jsonl"
    path.write_text(verdict.model_dump_json() + "\n")

    saved = saved_verdicts(path, "gpt-oss:20b (reasoning high)")
    assert reusable(saved, claim) == verdict
    # Another judge or effort, or a changed claim, means judging again.
    assert saved_verdicts(path, "gemma4:26b (reasoning default)") == {}
    changed = claim.model_copy(update={"text": "Something else."})
    assert reusable(saved, changed) is None


@pytest.mark.parametrize(
    ("text", "flagged"),
    [
        ("Analysts believe renewals will hold.", True),
        ("Analysts cut estimates because demand slowed.", True),
        # The model's own reasoning compared with the consensus is allowed.
        ("Could lower EPS compared to analyst consensus due to restructuring.", False),
        ("Revenue beat analysts' estimates because of pricing.", False),
    ],
)
def test_analyst_reasons_need_analysts_as_the_subject(text: str, flagged: bool):
    assert bool(_ANALYST_REASONS.search(text)) is flagged
