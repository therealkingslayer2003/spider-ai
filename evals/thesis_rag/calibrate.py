"""Check the separate judge model against manually labelled SEC claim examples."""

import argparse
import asyncio
import json
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from pydantic import BaseModel

from app.composition.thesis import get_filing_context_builder
from app.core.config import get_settings
from app.filings.schemas import FilingCorpusVersion, FilingRetrievalRequest
from app.workflows.asset_thesis.rag.schemas import (
    FilingGenerationResult,
    FilingResearchAnswer,
)
from evals.common.config import get_eval_settings
from evals.common.judge_client import EvalOllamaClient
from evals.thesis_rag.dataset import DatasetLoader
from evals.thesis_rag.judges import SemanticJudges
from evals.thesis_rag.models import (
    JUDGE_RUBRIC_VERSION,
    RagEvalRunArtifact,
    RagEvalRunConfig,
)
from evals.thesis_rag.runner import EvalRunner


class CalibrationExample(BaseModel):
    example_id: str
    case_id: str
    answer: FilingResearchAnswer
    expected: dict[str, dict[str, str]]


async def calibrate(
    dataset_path: Path,
    examples_path: Path,
    *,
    model: str,
    base_url: str,
    output: Path,
    example_ids: set[str] | None = None,
) -> bool:
    dataset = DatasetLoader().load(dataset_path)
    cases = {case.case_id: case for case in dataset.cases}
    examples = [
        CalibrationExample.model_validate_json(line)
        for line in examples_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if example_ids is not None:
        examples = [item for item in examples if item.example_id in example_ids]
        if {item.example_id for item in examples} != example_ids:
            raise ValueError("Unknown calibration example ID")
    settings = get_eval_settings()
    judges = SemanticJudges(
        model=model,
        base_url=base_url,
        client=EvalOllamaClient(
            model=model,
            base_url=base_url,
            num_ctx=settings.eval_thesis_rag_num_ctx,
            num_predict=settings.eval_thesis_rag_num_predict,
            reasoning=settings.eval_thesis_rag_reasoning,
        ),
        timeout_seconds=settings.eval_rag_timeout_seconds,
        retries=settings.eval_rag_retries,
    )
    results = []
    for example in examples:
        case = cases[example.case_id]
        corpus = FilingCorpusVersion(
            corpus_id="calibration-gold", index_version="original-source-v1"
        )
        request = FilingRetrievalRequest(
            research_id=f"calibration:{example.example_id}",
            question=case.question,
            asset=case.asset,
            issuer_cik=case.issuer_cik,
            as_of=case.as_of,
            corpus=corpus,
            top_k=len(case.gold_evidence),
        )
        bundle = EvalRunner._fixed_bundle(case, request)
        context = get_filing_context_builder().build(bundle, task=case.task)
        generation = FilingGenerationResult(
            request=request,
            answer=example.answer,
            references={key: item.source for key, item in context.citations.items()},
            model_version="calibration-fixture-v1",
            prompt_version=context.prompt_version,
            estimated_prompt_tokens=context.budget.prompt_tokens_estimated,
            estimated_output_tokens=0,
        )
        artifact = RagEvalRunArtifact(
            run_id="calibration",
            case_id=case.case_id,
            mode="fixed_context",
            task=case.task,
            request=request,
            configuration=RagEvalRunConfig(
                dataset_version=dataset.manifest.dataset_version,
                dataset_sha256=dataset.manifest.content_sha256,
                corpus=corpus,
                top_k=request.top_k,
                generation_model="calibration-fixture-v1",
                judge_model=model,
                judge_base_url=base_url,
                ragas_version=version("ragas"),
            ),
            fixed_context_bundle=bundle,
            packed_context=context,
            generation_result=generation,
        )
        started = perf_counter()
        judged = await judges.evaluate(artifact)
        observed = {
            item.judge: {
                finding.field_path: finding.verdict for finding in item.findings
            }
            for item in judged
            if item.status == "scored"
        }
        passed = observed == example.expected
        results.append(
            {
                "example_id": example.example_id,
                "passed": passed,
                "expected": example.expected,
                "observed": observed,
                "duration_ms": (perf_counter() - started) * 1000,
                "judges": [item.model_dump(mode="json") for item in judged],
            }
        )
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        json.dumps(
            {
                "dataset_sha256": dataset.manifest.content_sha256,
                "judge_model": model,
                "judge_base_url": base_url,
                "judge_num_ctx": settings.eval_thesis_rag_num_ctx,
                "judge_num_predict": settings.eval_thesis_rag_num_predict,
                "judge_reasoning": settings.eval_thesis_rag_reasoning,
                "rubric_version": JUDGE_RUBRIC_VERSION,
                "examples": results,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return all(item["passed"] for item in results)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--dataset", type=Path, default=Path("evals/datasets/thesis_rag_gold.jsonl")
    )
    parser.add_argument(
        "--examples",
        type=Path,
        default=Path("evals/datasets/thesis_rag_judge_calibration.jsonl"),
    )
    parser.add_argument("--judge-model")
    parser.add_argument("--judge-base-url")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--example", action="append", help="run only this labelled example"
    )
    args = parser.parse_args()
    settings = get_eval_settings()
    model = args.judge_model or settings.eval_thesis_rag_model
    if model is None:
        parser.error("Set EVAL_THESIS_RAG_MODEL or pass --judge-model")
    base_url = (
        args.judge_base_url
        or settings.eval_thesis_rag_base_url
        or get_settings().ollama_base_url
    )
    passed = asyncio.run(
        calibrate(
            args.dataset,
            args.examples,
            model=model,
            base_url=base_url,
            output=args.output,
            example_ids=set(args.example) if args.example else None,
        )
    )
    print(f"Calibration {'passed' if passed else 'failed'}: {args.output}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
