"""One readable page for an eval: ``python -m evals.sec_questions.report``.

``--run cloud_20b --run cloud_120b --name 2026-12-28_cloud`` puts judged runs of the
three final sets side by side: results, runtime, models and tokens, all counted from the
saved files. What is strong and weak takes a reader: write it in a Markdown file and
pass it as ``--findings``. Pages are saved in ``evals/reports/sec_questions/summaries``.
"""

import argparse
import json
import re
from collections.abc import Sequence
from pathlib import Path
from statistics import mean

from pydantic import BaseModel

from evals.sec_questions.answers import AnswerScore
from evals.sec_questions.cost import Cost, total
from evals.sec_questions.grade import GradedAnswer
from evals.sec_questions.models import REPORTS, SETS, report_folder
from evals.sec_questions.passages import load_search_cost

SUMMARIES = REPORTS / "summaries"
FINAL_SETS = ("v2", "financebench", "secque")
TITLES = {
    "v1": "Tuning set",
    "v2": "Our own questions",
    "financebench": "FinanceBench (selected)",
    "secque": "SECQUE (selected)",
}


class SetRun(BaseModel):
    """One answer model on one question set."""

    set: str
    run_id: str
    model: str
    prompt: str
    judge: str
    settings: dict[str, str | int | bool]
    wall_seconds: int | None
    scores: list[AnswerScore]
    grades: list[GradedAnswer]
    judge_cost: Cost
    # None when some passages were saved before costs were kept.
    search: list[Cost] | None

    def count(self, grade: str | None) -> int:
        return sum(item.grade == grade for item in self.grades)

    @property
    def answerable(self) -> list[AnswerScore]:
        return [s for s in self.scores if s.expected != "insufficient_evidence"]


def load_run(name: str, run_id: str) -> SetRun:
    folder = report_folder(name, run_id)
    saved = json.loads((folder / "answers.json").read_text(encoding="utf-8"))
    judged = json.loads((folder / "judge.json").read_text(encoding="utf-8"))
    scores = [AnswerScore.model_validate(item) for item in saved["answers"]]
    grades = [GradedAnswer.model_validate(item) for item in judged["answers"]]
    if {s.case_id for s in scores} != {g.case_id for g in grades}:
        raise ValueError(f"{name}/{run_id}: grade this run again, the answers changed")
    search = [load_search_cost(name, s.case_id) for s in scores]
    return SetRun(
        set=name,
        run_id=run_id,
        model=saved["model"],
        prompt=saved["prompt"],
        judge=f"{judged['judge']}, {judged['judge_version']}",
        settings=saved.get("settings", {}),
        wall_seconds=saved.get("wall_seconds"),
        scores=scores,
        grades=grades,
        judge_cost=Cost.model_validate(judged.get("cost", {})),
        search=None if None in search else search,
    )


def render(title: str, runs: Sequence[SetRun], findings: str) -> str:
    parts = [
        f"# {title}",
        findings.strip(),
        "## Results",
        _results(runs),
        "## Where facts get lost",
        _facts(runs),
        "## Runtime",
        _runtime(runs),
        "## Models and settings",
        _models(runs),
        "## Tokens",
        _tokens(runs),
        "## Every answer that was not fully right",
        _imperfect(runs),
    ]
    return "\n\n".join(part for part in parts if part) + "\n"


def _table(header: Sequence[str], rows: Sequence[Sequence[object]]) -> str:
    lines = [header, ["---"] * len(header), *rows]
    return "\n".join(f"| {' | '.join(map(str, line))} |" for line in lines)


def _share(part: int, whole: int) -> str:
    return f"{part} of {whole} ({part / whole:.0%})" if whole else "-"


def _results(runs: Sequence[SetRun]) -> str:
    rows = []
    for run in runs:
        ids = {s.case_id for s in run.answerable}
        right = sum(g.grade == "right" for g in run.grades if g.case_id in ids)
        refused = len(run.scores) - len(ids)
        refused_ok = run.count("right") - right
        rows.append(
            [
                TITLES[run.set],
                f"`{run.model}`",
                f"**{_share(right, len(ids))}**",
                run.count("flaw"),
                sum(g.grade == "wrong" for g in run.grades if g.case_id in ids),
                run.count("declined"),
                f"{refused_ok} of {refused}" if refused else "-",
                run.count(None),
            ]
        )
    table = _table(
        [
            "Question set",
            "Answer model",
            "Fully right",
            "Right with a flaw",
            "Wrong",
            "Declined, but answerable",
            "Unanswerable, declined",
            "Not graded",
        ],
        rows,
    )
    return (
        f"{table}\n\nThe first four counts are for questions the filings answer. "
        "*Flaw*: the main point is right, a needed fact is missing or a side detail "
        "is wrong."
    )


def _facts(runs: Sequence[SetRun]) -> str:
    rows = []
    for run in runs:
        needed = sum(len(s.in_passages) for s in run.answerable)
        rows.append(
            [
                TITLES[run.set],
                f"`{run.model}`",
                _share(sum(sum(s.in_passages) for s in run.answerable), needed),
                _share(sum(sum(s.cited) for s in run.answerable), needed),
            ]
        )
    header = ["Question set", "Answer model", "Found by search", "Cited in the answer"]
    return (
        "Needed facts, counted by code. The first number is search, the second is what "
        f"the answer model made of it.\n\n{_table(header, rows)}"
    )


def _runtime(runs: Sequence[SetRun]) -> str:
    rows = []
    for run in runs:
        answers = [s.seconds for s in run.scores]
        search = [c.seconds for c in run.search] if run.search else None
        rows.append(
            [
                TITLES[run.set],
                f"`{run.model}`",
                f"{mean(search):.1f} s" if search else "not kept",
                f"{mean(answers):.1f} s",
                f"{max(answers):.0f} s",
                f"{run.wall_seconds} s" if run.wall_seconds else "not kept",
                f"{run.judge_cost.seconds:.0f} s",
            ]
        )
    header = [
        "Question set",
        "Answer model",
        "Search, mean",
        "Answer, mean",
        "Slowest answer",
        "All answers",
        "Judge",
    ]
    return _table(header, rows)


def _models(runs: Sequence[SetRun]) -> str:
    rows = [["Answers", ", ".join(dict.fromkeys(f"`{r.model}`" for r in runs))]]
    names = {
        "reword_model": "Search phrases",
        "embedding_model": "Embeddings",
        "rerank_model": "Reranker",
        "rerank_candidates": "Passages reranked",
        "check_figures": "Second reading of figures",
    }
    for key, label in names.items():
        used = dict.fromkeys(str(r.settings.get(key, "not kept")) for r in runs)
        shown = [{"True": "on", "False": "off"}.get(value, value) for value in used]
        rows.append([label, ", ".join(shown)])
    rows.append(["Judge", ", ".join(dict.fromkeys(r.judge for r in runs))])
    rows.append(["Answer prompt", ", ".join(dict.fromkeys(r.prompt for r in runs))])
    return _table(["Step", "Used"], rows)


def _tokens(runs: Sequence[SetRun]) -> str:
    rows = []
    counted = Cost()
    seen_search = set()
    for run in runs:
        steps = [("answers", total(s.cost for s in run.scores if s.cost))]
        steps.append(("judge", run.judge_cost))
        if run.search and run.set not in seen_search:
            # Runs of one set share its passages.
            seen_search.add(run.set)
            steps.insert(0, ("search phrases", total(run.search)))
        for step, cost in steps:
            counted = total([counted, cost])
            for model, used in cost.tokens.items():
                rows.append(
                    [
                        TITLES[run.set],
                        f"{step}, {run.run_id}" if step != "search phrases" else step,
                        f"`{model}`",
                        f"{used.input:,}",
                        f"{used.output:,}",
                    ]
                )
    for model, used in counted.tokens.items():
        rows.append(
            ["**All sets**", "", f"`{model}`", f"{used.input:,}", f"{used.output:,}"]
        )
    return _table(["Question set", "Step", "Model", "Input", "Output"], rows)


def _imperfect(runs: Sequence[SetRun]) -> str:
    out = []
    for run in runs:
        questions = {s.case_id: s.question for s in run.scores}
        out.append(f"### {TITLES[run.set]}, `{run.model}`")
        lines = []
        for item in run.grades:
            if item.grade == "right":
                continue
            lines.append(
                f"- **{item.grade or 'not graded'}** `{item.case_id}`: "
                f"{questions[item.case_id]}"
            )
            lines.append(f"  - {' '.join(item.reason.split())}")
            lines += [f"  - Missing: {text}" for text in item.missing]
            lines += [f"  - False: {text}" for text in item.false_statements]
        out.append("\n".join(lines) or "None.")
    return "\n\n".join(out)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", action="append", required=True, help="a judged run")
    parser.add_argument("--set", action="append", choices=SETS, dest="sets")
    parser.add_argument("--name", required=True, help="file name of the page")
    parser.add_argument("--title", default="SEC Analyst evals")
    parser.add_argument("--findings", type=Path, help="Markdown: strong, weak, limits")
    args = parser.parse_args()
    if not re.fullmatch(r"[\w.-]+", args.name):
        parser.error("--name takes letters, digits, dots, dashes and underscores")
    sets = args.sets or FINAL_SETS
    runs = [load_run(name, run_id) for name in sets for run_id in args.run]
    findings = args.findings.read_text(encoding="utf-8") if args.findings else ""
    SUMMARIES.mkdir(parents=True, exist_ok=True)
    path = SUMMARIES / f"{args.name}.md"
    path.write_text(render(args.title, runs, findings), encoding="utf-8")
    print(path)


if __name__ == "__main__":
    main()
