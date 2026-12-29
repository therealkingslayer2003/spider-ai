"""Compare local models on rewording a question into filing-style phrases.

``python -m evals.sec_questions.rewording --run-id a --models qwen3:14b lfm3:1.7b``

Runs tuning questions only: the v1 development split, plus ten questions whose
everyday words are far from the filing's. The model ``none`` searches without phrases.
"""

import argparse
import asyncio
import json
import re
import statistics
import time
from collections.abc import Sequence
from pathlib import Path

import httpx

from app.agents.sec_analyst.search import PassageReranker
from app.api.dependencies import (
    build_sec_analyst_search,
    build_sec_reword_client,
    get_sec_passage_reranker,
)
from app.core.config import get_settings
from app.domain.schemas.thesis_rag import FilingRetrievalRequest
from evals.sec_questions.models import (
    DATASETS,
    REPORTS,
    SecQuestion,
    approved_questions,
    corpora_path,
    load_corpora,
    load_questions,
)
from evals.sec_questions.scoring import score_question

QUESTIONS = DATASETS / "sec_questions_rewording.jsonl"
NO_MODEL = "none"


class RememberingReranker:
    """A score depends only on question and passage, so models can share them."""

    def __init__(self, reranker: PassageReranker, path: Path) -> None:
        self._reranker = reranker
        self._path = path
        self._scores: dict[str, float] = (
            json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        )

    @property
    def version(self) -> str:
        return self._reranker.version

    async def score(self, question: str, passages: Sequence[str]) -> list[float]:
        keys = [f"{self.version}\n{question}\n{passage}" for passage in passages]
        new = [i for i, key in enumerate(keys) if key not in self._scores]
        if new:
            scores = await self._reranker.score(question, [passages[i] for i in new])
            for i, score in zip(new, scores, strict=True):
                self._scores[keys[i]] = float(score)
        return [self._scores[key] for key in keys]

    def save(self) -> None:
        """Keep what another run saved meanwhile."""
        if self._path.exists():
            saved = json.loads(self._path.read_text(encoding="utf-8"))
            self._scores = {**saved, **self._scores}
        self._path.write_text(json.dumps(self._scores), encoding="utf-8")


def tuning_questions() -> dict[str, list[SecQuestion]]:
    return {
        "v1": [
            q for q in approved_questions("v1", "development") if q.required_evidence
        ],
        "plain words": load_questions(QUESTIONS),
    }


async def model_facts(model: str) -> dict:
    """Whether the model thinks, its size on disk, and its size in memory."""
    async with httpx.AsyncClient(base_url=get_settings().ollama_base_url) as http:
        shown = (await http.post("/api/show", json={"model": model})).json()
        tags = (await http.get("/api/tags")).json()["models"]
        loaded = (await http.get("/api/ps")).json()["models"]
    size = {m["name"]: m["size"] for m in tags}.get(model, 0)
    memory = {m["name"]: m["size"] for m in loaded}.get(model, 0)
    return {
        "thinks": "thinking" in shown.get("capabilities", []),
        "disk_gb": round(size / 1e9, 1),
        "memory_gb": round(memory / 1e9, 1),
    }


async def write_phrases(model: str, rounds: int, folder: Path) -> dict:
    """Every round's phrases; an existing file is reused, so a run can resume."""
    path = folder / f"phrases_{re.sub(r'[^\w.-]', '_', model)}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    corpora = load_corpora(corpora_path("v1"))
    questions = [q for group in tuning_questions().values() for q in group]
    if model == NO_MODEL:
        result = {"model": model, "rounds": [{q.case_id: [] for q in questions}]}
    else:
        thinks = (await model_facts(model))["thinks"]
        client = build_sec_reword_client(model, can_think=thinks)
        search = build_sec_analyst_search(client, None)
        await search.reword(_request(questions[0], corpora))  # loads the model
        seconds, done = [], []
        for _ in range(rounds):
            phrases = {}
            for question in questions:
                started = time.perf_counter()
                phrases[question.case_id] = await search.reword(
                    _request(question, corpora)
                )
                seconds.append(time.perf_counter() - started)
            done.append(phrases)
        result = {
            "model": model,
            **await model_facts(model),
            "mean_seconds": round(statistics.mean(seconds), 2),
            "slowest_seconds": round(max(seconds), 1),
            "rounds": done,
        }
    path.write_text(json.dumps(result, indent=1, ensure_ascii=False), encoding="utf-8")
    return result


def _request(question: SecQuestion, corpora: dict) -> FilingRetrievalRequest:
    return FilingRetrievalRequest(
        research_id=f"sec-rewording-{question.case_id}",
        question=question.question,
        asset=question.asset,
        issuer_cik=question.issuer_cik,
        as_of=question.as_of,
        corpus=corpora[question.filing_set],
        top_k=get_settings().sec_analyst_top_k,
    )


async def score_phrases(
    written: dict, reranker: RememberingReranker | None, *, screen: bool
) -> dict:
    """Per group and round: questions with every fact in the final passages.

    ``screen`` looks at the candidates handed to the reranker instead: quick, and
    a fact missing there cannot come back.
    """
    corpora = load_corpora(corpora_path("v1"))
    search = build_sec_analyst_search(
        build_sec_reword_client(NO_MODEL, can_think=True), None if screen else reranker
    )
    top_k = (
        get_settings().sec_analyst_rerank_candidates
        if screen
        else get_settings().sec_analyst_top_k
    )
    complete: dict[str, list[int]] = {}
    missed: dict[str, int] = {}
    for phrases in written["rounds"]:
        for group, questions in tuning_questions().items():
            scores = []
            for question in questions:
                request = _request(question, corpora)
                bundle = await search.search_wordings(
                    request.model_copy(update={"top_k": top_k}),
                    phrases[question.case_id],
                )
                scores.append(score_question(question, bundle.excerpts, []))
            complete.setdefault(group, []).append(sum(s.complete for s in scores))
            for s in scores:
                if not s.complete:
                    missed[s.case_id] = missed.get(s.case_id, 0) + 1
    wanted = get_settings().sec_analyst_phrases
    return {
        **{k: v for k, v in written.items() if k != "rounds"},
        "complete": complete,
        "short_replies": sum(
            len(p) < wanted for r in written["rounds"] for p in r.values()
        ),
        "missed": dict(sorted(missed.items())),
    }


async def compare(
    models: Sequence[str], rounds: int, folder: Path, *, screen: bool
) -> list[dict]:
    reranker = get_sec_passage_reranker()
    shared = (
        RememberingReranker(reranker, REPORTS / "rerank_scores.json")
        if reranker
        else None
    )
    results = []
    for model in models:
        result = await score_phrases(
            await write_phrases(model, rounds, folder), shared, screen=screen
        )
        if shared and not screen:
            shared.save()
        results.append(result)
        print(json.dumps(result), flush=True)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument(
        "--screen",
        action="store_true",
        help="only check the candidates handed to the reranker (much quicker)",
    )
    args = parser.parse_args()
    if not re.fullmatch(r"[\w.-]+", args.run_id):
        parser.error("--run-id takes letters, digits, dots, dashes and underscores")
    folder = REPORTS / args.run_id
    folder.mkdir(parents=True, exist_ok=True)
    results = asyncio.run(compare(args.models, args.rounds, folder, screen=args.screen))
    name = "screen.json" if args.screen else "comparison.json"
    (folder / name).write_text(json.dumps(results, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
