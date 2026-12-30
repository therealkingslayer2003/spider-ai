"""Can the model tell a misread figure from a right one?

``python -m evals.sec_analyst.figures [--model NAME] [--reasoning low] [--every N]``

Facts the answer model wrote, each with the passages it cited, labelled by hand: right,
or its figures belong to something else. ``origin`` says whether a wrong one was really
written (``answer``) or made by changing one thing in a right one (``changed``).
Run it before another model is trusted with this check.
"""

import argparse
import asyncio
from collections.abc import Sequence
from pathlib import Path
from time import perf_counter
from typing import Literal

from pydantic import BaseModel

from app.core.config import get_settings
from app.llm.ollama_client import OllamaChatClient
from app.workflows.sec_analyst.figure_reader import FigureReader

DATASET = Path("evals/datasets/sec_figure_facts.jsonl")


class LabelledFact(BaseModel):
    case_id: str
    fact: str
    right: bool
    origin: Literal["answer", "changed"]
    passages: list[str]


def load_facts(path: Path = DATASET) -> list[LabelledFact]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return [LabelledFact.model_validate_json(line) for line in lines if line.strip()]


def summary(facts: Sequence[LabelledFact], flagged: Sequence[bool]) -> dict[str, str]:
    def share(wanted: Sequence[bool]) -> str:
        hits = sum(flag for flag, want in zip(flagged, wanted, strict=True) if want)
        return f"{hits} of {sum(wanted)}"

    return {
        "caught, really written": share(
            [not f.right and f.origin == "answer" for f in facts]
        ),
        "caught, changed by hand": share(
            [not f.right and f.origin == "changed" for f in facts]
        ),
        "false alarms": share([f.right for f in facts]),
    }


async def _run(reader: FigureReader, facts: Sequence[LabelledFact]) -> list[str | None]:
    return [await reader.problem(fact.fact, fact.passages) for fact in facts]


def main() -> None:
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=settings.sec_analyst_answer_model)
    parser.add_argument("--reasoning", choices=["low", "medium", "high", "on", "off"])
    parser.add_argument("--every", type=int, default=1, help="only each Nth fact")
    args = parser.parse_args()
    reasoning = {"on": True, "off": False, None: "low"}.get(
        args.reasoning, args.reasoning
    )
    facts = load_facts()[:: args.every]
    reader = FigureReader(OllamaChatClient(model=args.model, reasoning=reasoning))
    started = perf_counter()
    problems = asyncio.run(_run(reader, facts))
    flagged = [problem is not None for problem in problems]
    for fact, problem in zip(facts, problems, strict=True):
        if fact.right is (problem is not None):
            print("MISSED" if not fact.right else "FALSE ALARM", "|", fact.fact)
            print("   ", problem or "no difference seen")
    print({"model": args.model, "reasoning": reasoning, **summary(facts, flagged)})
    print(f"{(perf_counter() - started) / len(facts):.1f} s a fact")


if __name__ == "__main__":
    main()
