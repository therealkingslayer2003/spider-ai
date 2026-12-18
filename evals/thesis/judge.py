"""E2 faithfulness: does each claim say what its cited sources say?

One judge call per claim, with only that claim's own sources: evidence cited by
another claim cannot rescue it. The judge model is configured separately from
the generator (``EVAL_THESIS_JUDGE_MODEL``) and should be the stronger one.
Its agreement with human labels is measured by ``evals.thesis.calibrate``;
until that agreement is known, the scores below are indicative only.

    uv run python -m evals.thesis.judge --run evals/reports/thesis_v1/<run-id>
"""

import argparse
import asyncio
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.logging import configure_logging
from evals.asset_snapshot.config import get_eval_settings
from evals.asset_snapshot.eval_llm import EvalOllamaClient
from evals.thesis.claims import extract_claims
from evals.thesis.models import Claim, JudgedClaim, RunArtifact, Verdict

JUDGE_VERSION = "thesis-v1-faithfulness-judge-v2"
# Stop when the first calls all fail (model missing, out of memory, ...).
_FAIL_FAST = 3

_RUBRIC = """\
You check one claim from an investment research report against the sources it
cites. Use only these sources, never general knowledge.

Verdicts:
- supported: every fact the claim states (numbers, periods, names, events,
  directions) is stated in the cited sources or follows directly from them.
- partially_supported: the main point is in the sources, but at least one
  detail (a number, period, name or direction) is missing from them or differs.
- unsupported: the main point is not in the sources, a source contradicts it,
  or the claim states facts without citing any source.
- not_checkable: the claim asserts no checkable fact: only a plan, an opinion,
  a statement of uncertainty, or that something is not disclosed or not
  available (absence cannot be proven from cited passages).

Rules:
1. Numbers must match in value, unit and period. Rounding to the precision
   shown is fine (16.4% matches 0.1642); a different period is not.
2. "Code-computed figures" and "Analyst consensus (code-placed)" are sources:
   values a program calculated or placed from data. Ratios are fractions
   (0.139 = 13.9%).
3. Clearly hedged analysis ("could", "may", "might", "potentially") is the
   report's own inference, not a fact. Judge only the facts it rests on: if
   those are in the sources, the claim is supported even though the sources do
   not state the inference. Example: "The $5B note issuance could raise interest
   expense" is supported when a source states the $5B issuance.
   But a cause or driver stated as fact ("grew 20%, driven by demand for X") is
   a fact and needs support.
4. A claim that calls something undisclosed or unknown is unsupported if a
   cited source states it.
5. List each claim part the sources do not support in unsupported_parts."""


class JudgeResponse(BaseModel):
    verdict: Verdict
    reason: str = Field(description="One sentence explaining the verdict.")
    unsupported_parts: list[str] = Field(default_factory=list)


def judge_prompt(claim: Claim) -> str:
    if claim.evidence:
        sources = "\n\n".join(
            f"[{evidence_id}]\n{text}" for evidence_id, text in claim.evidence.items()
        )
    else:
        sources = "(the claim cites no source)"
    return (
        f"{_RUBRIC}\n\n## Claim ({claim.section})\n{claim.text}\n\n"
        f"## Cited sources\n{sources}\n\n"
        "Answer with the verdict, a one-sentence reason, and the unsupported parts."
    )


def judge_client() -> EvalOllamaClient:
    settings = get_eval_settings()
    if not settings.eval_thesis_judge_model:
        raise SystemExit("Set EVAL_THESIS_JUDGE_MODEL in .env")
    if settings.eval_thesis_judge_model == get_settings().ollama_chat_model:
        raise SystemExit("The judge must differ from the generator model")
    return EvalOllamaClient(
        model=settings.eval_thesis_judge_model,
        base_url=settings.eval_thesis_judge_base_url or get_settings().ollama_base_url,
        num_ctx=settings.eval_thesis_judge_num_ctx,
        reasoning=settings.eval_thesis_judge_reasoning,
    )


def judge_label(client: EvalOllamaClient) -> str:
    """Model and reasoning effort: both change verdicts, so reports name both."""
    return f"{client.model_name} (reasoning {client.reasoning or 'default'})"


# Fields that state what is missing; with no citation there is nothing to check.
_ABSENCE_FIELDS = (".thesis_gaps[", ".principal_limitations[")


def code_verdict(claim: Claim) -> JudgedClaim | None:
    """Verdicts code can give without a model, so the judge cannot vary on them."""
    if not claim.evidence_ids and any(f in claim.claim_id for f in _ABSENCE_FIELDS):
        return JudgedClaim(
            **claim.model_dump(),
            verdict="not_checkable",
            decided_by="code",
            reason="An uncited statement of what is missing; coverage, not "
            "faithfulness, measures it.",
        )
    return None


class ReasoningJudge(Protocol):
    async def generate_with_reasoning[T: BaseModel](
        self, message: str, *, response_schema: type[T]
    ) -> tuple[T, str | None]: ...


async def judge_claim(
    client: ReasoningJudge,
    claim: Claim,
    *,
    timeout: float,
    retries: int = 1,
    judge: str | None = None,
) -> JudgedClaim:
    decided = code_verdict(claim)
    if decided is not None:
        return decided
    error = None
    failed_reasoning = failed_output = None
    for _ in range(retries + 1):
        try:
            parsed, reasoning = await asyncio.wait_for(
                client.generate_with_reasoning(
                    judge_prompt(claim), response_schema=JudgeResponse
                ),
                timeout=timeout,
            )
            reason = parsed.reason
            if parsed.unsupported_parts:
                reason += " Unsupported: " + "; ".join(parsed.unsupported_parts)
            return JudgedClaim(
                **claim.model_dump(),
                verdict=parsed.verdict,
                reason=reason,
                judge=judge,
                judge_version=JUDGE_VERSION,
                judge_reasoning=reasoning,
            )
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            # The last attempt's reasoning and reply show why it failed.
            failed_reasoning = getattr(exc, "reasoning", None)
            failed_output = getattr(exc, "raw_output", None)
    return JudgedClaim(
        **claim.model_dump(),
        error=error,
        judge=judge,
        judge_version=JUDGE_VERSION,
        judge_reasoning=failed_reasoning,
        judge_raw_output=failed_output,
    )


def saved_verdicts(path: Path, judge: str) -> dict[str, JudgedClaim]:
    """Verdicts already saved by this judge (model, effort) and rubric version."""
    if not path.exists():
        return {}
    items = (JudgedClaim.model_validate_json(line) for line in path.open())
    return {
        item.claim_id: item
        for item in items
        if item.verdict is not None
        and (item.decided_by == "code" or item.judge == judge)
        and (item.decided_by == "code" or item.judge_version == JUDGE_VERSION)
    }


def reusable(saved: dict[str, JudgedClaim], claim: Claim) -> JudgedClaim | None:
    """A saved verdict counts only for the identical claim and sources."""
    item = saved.get(claim.claim_id)
    if item is None or item.text != claim.text or item.evidence != claim.evidence:
        return None
    return item


def summarize(judged: list[JudgedClaim]) -> dict:
    def scores(items: list[JudgedClaim]) -> dict:
        verdicts = Counter(c.verdict or "error" for c in items)
        checkable = sum(
            verdicts[v] for v in ("supported", "partially_supported", "unsupported")
        )
        return {
            "claims": len(items),
            "decided_by_code": sum(c.decided_by == "code" for c in items),
            **dict(verdicts),
            "supported_rate": round(verdicts["supported"] / checkable, 3)
            if checkable
            else None,
            "unsupported_rate": round(verdicts["unsupported"] / checkable, 3)
            if checkable
            else None,
        }

    by_section, by_ticker = defaultdict(list), defaultdict(list)
    for claim in judged:
        by_section[claim.section].append(claim)
        by_ticker[claim.ticker].append(claim)
    return {
        "judge_version": JUDGE_VERSION,
        "overall": scores(judged),
        "by_section": {k: scores(v) for k, v in sorted(by_section.items())},
        "by_ticker": {k: scores(v) for k, v in by_ticker.items()},
    }


def render_markdown(summary: dict, judged: list[JudgedClaim], judge_model: str) -> str:
    def table(rows: dict) -> list[str]:
        out = [
            "| Group | Claims | Supported | Partial | Unsupported | Not checkable | "
            "Errors | Supported rate |",
            "| --- | --- | --- | --- | --- | --- | --- | --- |",
        ]
        for name, s in rows.items():
            out.append(
                f"| {name} | {s['claims']} | {s.get('supported', 0)} | "
                f"{s.get('partially_supported', 0)} | {s.get('unsupported', 0)} | "
                f"{s.get('not_checkable', 0)} | {s.get('error', 0)} | "
                f"{s['supported_rate']} |"
            )
        return out

    lines = [
        "# E2 faithfulness",
        "",
        f"Judge: `{judge_model}` ({JUDGE_VERSION}). Indicative until calibrated "
        "against human labels (`evals.thesis.calibrate`). "
        f"{summary['overall']['decided_by_code']} uncited gap and limitation "
        "statements were set to not_checkable by code.",
        "",
        "## Overall",
        "",
        *table({"all": summary["overall"]}),
        "",
        "## By section",
        "",
        *table(summary["by_section"]),
        "",
        "## By company",
        "",
        *table(summary["by_ticker"]),
        "",
        "## Unsupported and partially supported claims",
        "",
    ]
    for claim in judged:
        if claim.verdict in ("unsupported", "partially_supported"):
            lines.append(
                f"- **{claim.claim_id}** ({claim.verdict}): {claim.text[:240]}  \n"
                f"  Judge: {claim.reason}"
            )
    return "\n".join(lines) + "\n"


def load_runs(run_dir: Path, tickers: list[str] | None = None) -> list[RunArtifact]:
    runs = [
        RunArtifact.model_validate_json(path.read_text())
        for path in sorted((run_dir / "runs").glob("*.json"))
    ]
    wanted = {t.upper() for t in tickers or []}
    return [r for r in runs if not wanted or r.ticker in wanted]


async def _main(args: argparse.Namespace) -> None:
    configure_logging()
    run_dir = Path(args.run)
    out = run_dir / "judged.jsonl"
    client = judge_client()
    label = judge_label(client)
    done = {} if args.rerun else saved_verdicts(out, label)
    timeout = get_eval_settings().eval_thesis_judge_timeout_seconds
    saved = dict(done)  # other companies' verdicts survive a --ticker run
    judged: list[JudgedClaim] = []
    for run in load_runs(run_dir, args.ticker):
        for claim in extract_claims(run):
            item = reusable(done, claim) or await judge_claim(
                client, claim, timeout=timeout, judge=label
            )
            judged.append(item)
            saved[item.claim_id] = item
            if len(judged) == _FAIL_FAST and all(c.error for c in judged):
                raise SystemExit(f"First {_FAIL_FAST} judge calls failed: {item.error}")
            with out.open("w") as handle:
                handle.writelines(c.model_dump_json() + "\n" for c in saved.values())
        print(f"{run.ticker}: {sum(c.ticker == run.ticker for c in judged)} claims")
    summary = {"judge": judge_label(client), **summarize(judged)}
    (run_dir / "faithfulness.json").write_text(json.dumps(summary, indent=2) + "\n")
    (run_dir / "faithfulness.md").write_text(
        render_markdown(summary, judged, judge_label(client))
    )
    print(json.dumps(summary["overall"]))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--run", required=True, help="Run folder from evals.thesis.run."
    )
    parser.add_argument("--ticker", action="append")
    parser.add_argument("--rerun", action="store_true", help="Re-judge saved claims.")
    asyncio.run(_main(parser.parse_args()))


if __name__ == "__main__":
    main()
