"""Stage-one checks and explicit, score-free Ragas/judge boundaries."""

from typing import Literal

from pydantic import BaseModel

from app.domain.schemas.thesis_rag import FilingResearchAnswer
from evals.thesis_rag.models import (
    CheckResult,
    EvalMode,
    MetricResult,
    MetricStatus,
    RagEvalCase,
    RagEvalRunArtifact,
    SemanticJudgeResult,
)

RAGAS_METRICS = (
    "ragas_context_precision",
    "ragas_context_recall",
    "ragas_faithfulness",
    "ragas_factual_correctness",
    "ragas_noise_sensitivity",
)
RETRIEVAL_METRICS = ("hit_at_k", "mrr")


class RagasInputs(BaseModel):
    """Project our saved artifact to the v0.4 metric adapter's input shape."""

    user_input: str
    retrieved_contexts: list[str]
    packed_contexts: list[str]
    response: str | None
    reference: str | None


class RagasEvaluator:
    @staticmethod
    def metric_types() -> dict[str, type]:
        """Import only the pinned v0.4 collections API inside the adapter."""
        from ragas.metrics.collections import (
            ContextPrecisionWithReference,
            ContextRecall,
            FactualCorrectness,
            Faithfulness,
            NoiseSensitivity,
        )

        return {
            "ragas_context_precision": ContextPrecisionWithReference,
            "ragas_context_recall": ContextRecall,
            "ragas_faithfulness": Faithfulness,
            "ragas_factual_correctness": FactualCorrectness,
            "ragas_noise_sensitivity": NoiseSensitivity,
        }

    @staticmethod
    def inputs(artifact: RagEvalRunArtifact, case: RagEvalCase) -> RagasInputs:
        evidence = artifact.retrieval_result or artifact.fixed_context_bundle
        response = artifact.generation_result
        return RagasInputs(
            user_input=artifact.request.question,
            retrieved_contexts=[item.text for item in evidence.excerpts]
            if evidence
            else [],
            packed_contexts=(
                [item.text for item in artifact.packed_context.citations.values()]
                if artifact.packed_context
                else []
            ),
            response=(
                response.answer.answer.text
                if response and response.answer.answer
                else None
            ),
            reference=case.reference_answer,
        )

    async def evaluate(
        self, artifact: RagEvalRunArtifact, case: RagEvalCase
    ) -> list[MetricResult]:
        raise NotImplementedError("Ragas scoring is stage 3 work")

    @staticmethod
    def pending(case: RagEvalCase, mode: EvalMode) -> list[MetricResult]:
        return pending_metrics(case, mode)


class SemanticJudges:
    def __init__(self, *, model: str | None, base_url: str | None) -> None:
        self.model = model
        self.base_url = base_url

    async def evaluate(self, artifact: RagEvalRunArtifact) -> list[SemanticJudgeResult]:
        raise NotImplementedError("Citation and interpretation judges are stage 3 work")

    @staticmethod
    def pending(mode: EvalMode) -> list[SemanticJudgeResult]:
        return pending_judges(mode)


class DeterministicChecks:
    """Check observable contract invariants without calling an LLM."""

    @staticmethod
    def run(artifact: RagEvalRunArtifact) -> list[CheckResult]:
        request = artifact.request
        evidence = artifact.retrieval_result or artifact.fixed_context_bundle
        context = artifact.packed_context
        generation = artifact.generation_result
        results = [CheckResult(check="schema", status="passed")]
        if evidence is None:
            return results + [
                CheckResult(
                    check=name,
                    status="not_applicable",
                    reason="No evidence in this mode",
                )
                for name in (
                    "scope",
                    "versions",
                    "publication_date",
                    "token_budget",
                    "citations",
                )
            ]

        same_request = evidence.request == request
        results.append(
            CheckResult(
                check="scope",
                status="passed" if same_request else "failed",
                reason=None
                if same_request
                else "Evidence request differs from eval request",
            )
        )
        versions_match = (
            context is None
            or (
                context.request == request
                and context.embedding_version == evidence.embedding_version
            )
        ) and (
            generation is None
            or (
                context is not None
                and generation.request == request
                and generation.prompt_version == context.prompt_version
            )
        )
        results.append(
            CheckResult(
                check="versions",
                status="passed" if versions_match else "failed",
                reason=None if versions_match else "Stage request or version mismatch",
            )
        )
        publication_ok = all(
            item.source.published_at <= request.as_of for item in evidence.excerpts
        )
        results.append(
            CheckResult(
                check="publication_date",
                status="passed" if publication_ok else "failed",
                reason=None if publication_ok else "Future-published evidence",
            )
        )
        if context is None:
            results.extend(
                CheckResult(
                    check=name,
                    status="not_applicable",
                    reason="Retrieval-only mode has no packed context",
                )
                for name in ("token_budget", "citations")
            )
            return results
        within_budget = (
            context.budget.prompt_tokens_estimated <= context.budget.input_limit_tokens
        )
        results.append(
            CheckResult(
                check="token_budget",
                status="passed" if within_budget else "failed",
                reason=None if within_budget else "Packed prompt exceeds input budget",
            )
        )
        if generation is None:
            results.append(
                CheckResult(
                    check="citations", status="not_applicable", reason="No generation"
                )
            )
            return results
        cited = _cited_ids(generation.answer)
        valid = cited.issubset(context.citations) and set(generation.references) == set(
            context.citations
        )
        results.append(
            CheckResult(
                check="citations",
                status="passed" if valid else "failed",
                reason=None
                if valid
                else "Unknown citation or incomplete reference map",
            )
        )
        return results


def _cited_ids(answer: FilingResearchAnswer) -> set[str]:
    claims = [
        *answer.supported_claims,
        *answer.interpretations,
        *answer.assumptions,
        *answer.uncertainties,
        *answer.missing_data,
    ]
    if answer.answer is not None:
        claims.append(answer.answer)
    return {evidence_id for claim in claims for evidence_id in claim.evidence_ids}


def pending_metrics(case: RagEvalCase, mode: EvalMode) -> list[MetricResult]:
    """Make unavailable stage-three scores explicit; never substitute zero."""
    results = []
    for metric in (*RETRIEVAL_METRICS, *RAGAS_METRICS):
        status: MetricStatus
        if metric in case.metric_exclusions:
            status, reason = "not_applicable", case.metric_exclusions[metric]
        elif mode == "fixed_context" and metric in (
            *RETRIEVAL_METRICS,
            *RAGAS_METRICS[:2],
        ):
            status, reason = "not_applicable", "Fixed gold context has no retrieval"
        elif mode == "retrieval" and metric in RAGAS_METRICS[2:]:
            status, reason = "not_applicable", "No generated answer in retrieval mode"
        else:
            status, reason = "unimplemented", "Metric implementation follows in stage 3"
        results.append(MetricResult(metric=metric, status=status, reason=reason))
    return results


def pending_judges(mode: EvalMode) -> list[SemanticJudgeResult]:
    status: MetricStatus = "not_applicable" if mode == "retrieval" else "unimplemented"
    reason = (
        "No generated answer in retrieval mode"
        if mode == "retrieval"
        else "Judge implementation follows in stage 3"
    )
    judges: tuple[Literal["citation_support", "facts_vs_interpretations"], ...] = (
        "citation_support",
        "facts_vs_interpretations",
    )
    return [
        SemanticJudgeResult(judge=judge, status=status, reason=reason)
        for judge in judges
    ]
