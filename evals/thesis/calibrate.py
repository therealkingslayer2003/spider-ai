"""Calibrate the E2 judge against human labels.

1. ``sample`` draws claims from a run, spread across sections and companies,
   into a Markdown sheet. Each claim shows its own cited sources and a blank
   ``label:`` line. The judge's verdict is not shown, so labels stay blind.
2. A person fills in each ``label:`` with supported, partially_supported,
   unsupported or not_checkable (and optionally ``note:``).
3. ``score`` runs the judge on the labelled claims and reports agreement:
   accuracy, Cohen's kappa, a confusion matrix, and how well the judge finds
   claims that are not fully supported (precision and recall).

    uv run python -m evals.thesis.calibrate sample --run evals/reports/thesis_v1/<id>
    uv run python -m evals.thesis.calibrate score
"""

import argparse
import asyncio
import json
import random
import re
from collections import Counter, defaultdict
from pathlib import Path

from app.core.logging import configure_logging
from evals.asset_snapshot.config import get_eval_settings
from evals.thesis.claims import extract_claims
from evals.thesis.judge import (
    JUDGE_VERSION,
    code_verdict,
    judge_claim,
    judge_client,
    judge_label,
    load_runs,
    reusable,
    saved_verdicts,
)
from evals.thesis.models import Claim

SHEET = Path("evals/datasets/thesis_v1_judge_calibration.md")
VERDICTS = ("supported", "partially_supported", "unsupported", "not_checkable")
_BLOCK = re.compile(r"<!-- claim (?P<json>\{.*?\}) -->", re.DOTALL)
_LABEL = re.compile(r"^label:[ \t]*(?P<label>[a-z_]*)[ \t]*$", re.MULTILINE)
_NOTE = re.compile(r"^note:[ \t]*(?P<note>.*)$", re.MULTILINE)


def sample_claims(claims: list[Claim], n: int, seed: int) -> list[Claim]:
    """Round-robin over sections; within one, the least-sampled company.

    Every section and every company is represented before any repeats, so a
    50-claim sheet covers the 7 sections and the 15 companies.
    """
    rng = random.Random(seed)
    groups: dict[str, dict[str, list[Claim]]] = defaultdict(lambda: defaultdict(list))
    for claim in claims:
        groups[claim.section][claim.ticker].append(claim)
    for by_ticker in groups.values():
        for items in by_ticker.values():
            rng.shuffle(items)
    picked: list[Claim] = []
    per_ticker: Counter[str] = Counter()
    sections = sorted(groups)
    while len(picked) < n and any(groups[s] for s in sections):
        for section in sections:
            tickers = [t for t, items in groups[section].items() if items]
            if not tickers or len(picked) >= n:
                continue
            least = min(per_ticker[t] for t in tickers)
            ticker = rng.choice(sorted(t for t in tickers if per_ticker[t] == least))
            per_ticker[ticker] += 1
            picked.append(groups[section][ticker].pop())
            if not groups[section][ticker]:
                del groups[section][ticker]
    return picked


def render_sheet(claims: list[Claim], source: str) -> str:
    lines = [
        "# Thesis v1 judge calibration sheet",
        "",
        f"Claims sampled from `{source}`. For each claim, read only its own cited "
        "sources and set `label:` to one of: supported, partially_supported, "
        "unsupported, not_checkable. The rules are the judge's rubric in "
        "`evals/thesis/judge.py`: every number must match its value, unit and "
        "period (rounding to the shown precision is fine); a clearly hedged "
        "inference ('could', 'may') is judged by the facts it rests on, but a "
        "cause stated as fact ('driven by X') needs support; a claim without "
        "sources that states facts is unsupported; a claim with no factual "
        "content is not_checkable. Add `note:` when useful.",
        "",
    ]
    for index, claim in enumerate(claims, 1):
        # "-->" inside a source would end the HTML comment early.
        meta = json.dumps(claim.model_dump(), ensure_ascii=False).replace(
            "-->", "--\\u003e"
        )
        lines += [
            "---",
            "",
            f"## {index}. {claim.claim_id}",
            "",
            f"<!-- claim {meta} -->",
            "",
            f"**Claim ({claim.section}):** {claim.text}",
            "",
        ]
        for evidence_id, text in claim.evidence.items() or [("-", "(no source cited)")]:
            quoted = "\n".join(f"> {row}" for row in text.splitlines())
            lines += [f"Source `{evidence_id}`:", "", quoted, ""]
        lines += ["label:", "note:", ""]
    return "\n".join(lines)


def sheet_source(path: Path) -> Path | None:
    """The run folder a sheet was sampled from, as its header records it."""
    match = re.search(r"Claims sampled from `([^`]+)`", path.read_text())
    return Path(match[1]) if match else None


def read_sheet(path: Path) -> list[tuple[Claim, str, str]]:
    labelled = []
    for part in path.read_text().split("\n---\n")[1:]:
        block, label = _BLOCK.search(part), _LABEL.search(part)
        if not block or not label or not label["label"]:
            continue
        if label["label"] not in VERDICTS:
            raise SystemExit(f"Unknown label {label['label']!r} in {path}")
        note = _NOTE.search(part)
        labelled.append(
            (
                Claim.model_validate_json(block["json"]),
                label["label"],
                note["note"].strip() if note else "",
            )
        )
    return labelled


def agreement(pairs: list[tuple[str, str]]) -> dict:
    """``pairs`` = (human, judge). Kappa corrects accuracy for chance."""
    total = len(pairs)
    if not total:
        return {"labelled": 0}
    observed = sum(h == j for h, j in pairs) / total
    humans, judges = Counter(h for h, _ in pairs), Counter(j for _, j in pairs)
    expected = sum(humans[v] * judges[v] for v in VERDICTS) / total**2
    kappa = (observed - expected) / (1 - expected) if expected < 1 else 1.0
    # Finding problems: "not fully supported" among checkable claims.
    problem = {"partially_supported", "unsupported"}
    checkable = [(h, j) for h, j in pairs if h != "not_checkable"]
    flagged = [(h, j) for h, j in checkable if j in problem]
    actual = [(h, j) for h, j in checkable if h in problem]
    hits = sum(h in problem and j in problem for h, j in checkable)
    return {
        "labelled": total,
        "accuracy": round(observed, 3),
        "cohens_kappa": round(kappa, 3),
        "problem_precision": round(hits / len(flagged), 3) if flagged else None,
        "problem_recall": round(hits / len(actual), 3) if actual else None,
        "confusion": {
            h: {j: sum(p == (h, j) for p in pairs) for j in VERDICTS} for h in VERDICTS
        },
    }


async def _score(args: argparse.Namespace) -> None:
    sheet = Path(args.sheet)
    labelled = read_sheet(sheet)
    client = judge_client()
    label = judge_label(client)
    timeout = get_eval_settings().eval_thesis_judge_timeout_seconds
    # The judge already labelled these claims in the full run; reuse those
    # verdicts when the same judge and rubric produced them, else ask it now.
    source = sheet_source(sheet)
    saved = saved_verdicts(source / "judged.jsonl", label) if source else {}
    rows = []
    for claim, human, note in labelled:
        reused = reusable(saved, claim)
        judged = reused or await judge_claim(
            client, claim, timeout=timeout, judge=label
        )
        rows.append(
            {
                "claim_id": claim.claim_id,
                "human": human,
                "judge": judged.verdict or "error",
                "judge_reason": judged.reason or judged.error,
                "judge_reasoning": judged.judge_reasoning,
                "reused_from_run": reused is not None,
                "note": note,
            }
        )
        print(f"{claim.claim_id}: human={human} judge={rows[-1]['judge']}", flush=True)
    result = {
        "judge_model": label,
        "verdicts_reused": sum(r["reused_from_run"] for r in rows),
        "judge_version": JUDGE_VERSION,
        **agreement([(r["human"], r["judge"]) for r in rows if r["judge"] != "error"]),
        "disagreements": [r for r in rows if r["human"] != r["judge"]],
    }
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "disagreements"}))


def _sample(args: argparse.Namespace) -> None:
    # Only claims the model judges; code-decided verdicts need no calibration.
    claims = [
        c
        for run in load_runs(Path(args.run))
        for c in extract_claims(run)
        if code_verdict(c) is None
    ]
    picked = sample_claims(claims, args.n, args.seed)
    sheet = Path(args.sheet)
    if sheet.exists() and not args.force:
        raise SystemExit(f"{sheet} exists; labels would be lost (use --force)")
    sheet.write_text(render_sheet(picked, args.run))
    print(f"wrote {len(picked)} claims to {sheet}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    sample = commands.add_parser("sample")
    sample.add_argument("--run", required=True)
    sample.add_argument("--n", type=int, default=50)
    sample.add_argument("--seed", type=int, default=7)
    sample.add_argument("--sheet", default=str(SHEET))
    sample.add_argument("--force", action="store_true")
    score = commands.add_parser("score")
    score.add_argument("--sheet", default=str(SHEET))
    score.add_argument(
        "--output", default="evals/reports/thesis_v1/judge_calibration.json"
    )
    args = parser.parse_args()
    configure_logging()
    if args.command == "sample":
        _sample(args)
    else:
        asyncio.run(_score(args))


if __name__ == "__main__":
    main()
