"""Deterministic retrieval checks and isolated Ragas metric adapter."""

import asyncio
import logging
import math
from time import perf_counter
from typing import Any

from pydantic import BaseModel

from app.workflows.asset_thesis.rag.schemas import FilingResearchAnswer
from evals.thesis_rag.judges import SemanticJudges as SemanticJudges
from evals.thesis_rag.models import (
    CheckResult,
    MetricResult,
    RagEvalCase,
    RagEvalChunkMapping,
    RagEvalRunArtifact,
)
from evals.thesis_rag.ragas_metrics import AlignedFaithfulness
from evals.thesis_rag.ragas_prompts import (
    ThesisClaimDecompositionPrompt,
    ThesisContextPrecisionPrompt,
    ThesisContextRecallPrompt,
    ThesisStatementGeneratorPrompt,
)

RAGAS_METRICS = (
    "ragas_context_precision",
    "ragas_context_recall",
    "ragas_faithfulness",
    "ragas_factual_correctness",
)
FACTUAL_CORRECTNESS_INPUT_VERSION = "question-answer-v1"
CONTEXT_RECALL_REFERENCE_VERSION = "required-facts-question-free-v2"
CONTEXT_PRECISION_REFERENCE_VERSION = "required-facts-v1"
CONTEXT_PRECISION_PROMPT_VERSION = "thesis-context-precision-v2"
CONTEXT_RECALL_PROMPT_VERSION = "thesis-context-recall-v2-literal-fact"
FACTUAL_DECOMPOSITION_PROMPT_VERSION = "thesis-factual-decomposition-v1"
STATEMENT_GENERATOR_PROMPT_VERSION = "thesis-statement-generator-v1"
NLI_ALIGNMENT_VERSION = "statement-alignment-v1"
logger = logging.getLogger(__name__)


class RagasInputs(BaseModel):
    """Project our saved artifact to the v0.4 metric adapter's input shape."""

    user_input: str
    retrieved_contexts: list[str]
    packed_contexts: list[str]
    response: str | None
    reference: str | None
    required_fact_reference: str | None = None


def render_answer(answer: FilingResearchAnswer) -> str:
    """Score the complete narrative, including claims outside the lead answer."""
    lines: list[str] = []
    if answer.answer is not None:
        lines.append(f"Answer: {answer.answer.text}")
    for field in (
        "supported_claims",
        "interpretations",
        "assumptions",
        "uncertainties",
        "missing_data",
    ):
        lines.extend(f"{field}: {claim.text}" for claim in getattr(answer, field))
    return "\n".join(lines)


class DeterministicRetrievalMetrics:
    """ID-based Hit@k/MRR against reviewed question-specific relevance labels."""

    @staticmethod
    def evaluate(
        artifact: RagEvalRunArtifact,
        case: RagEvalCase,
        mapping: RagEvalChunkMapping | None,
    ) -> list[MetricResult]:
        names = ("candidate_hit_at_k", "candidate_mrr", "final_hit_at_k", "final_mrr")
        if artifact.mode == "fixed_context":
            return [
                MetricResult(metric=n, status="not_applicable", reason="No retrieval")
                for n in names
            ]
        if case.expected_status == "insufficient_evidence":
            return [
                MetricResult(
                    metric=n,
                    status="not_applicable",
                    reason="No expected positive evidence",
                )
                for n in names
            ]
        if mapping is None:
            return [
                MetricResult(
                    metric=n, status="error", reason="Verified chunk mapping missing"
                )
                for n in names
            ]
        if (
            mapping.dataset_sha256 != artifact.configuration.dataset_sha256
            or mapping.corpus != artifact.configuration.corpus
        ):
            return [
                MetricResult(
                    metric=n,
                    status="error",
                    reason="Mapping belongs to another dataset/index",
                )
                for n in names
            ]
        relevant = set(mapping.case_relevant_chunk_ids.get(case.case_id, []))
        if not relevant:
            return [
                MetricResult(
                    metric=n, status="error", reason="Case relevance mapping incomplete"
                )
                for n in names
            ]
        candidate = artifact.candidate_results
        final = (
            artifact.retrieval_result.excerpts if artifact.retrieval_result else None
        )
        output: list[MetricResult] = []
        for label, ranked in (("candidate", candidate), ("final", final)):
            if not ranked:
                output.extend(
                    MetricResult(
                        metric=f"{label}_{suffix}",
                        status="error",
                        reason="Ranking trace missing",
                    )
                    for suffix in ("hit_at_k", "mrr")
                )
                continue
            limit = (
                int(artifact.configuration.settings.get("candidate_k", len(ranked)))
                if label == "candidate"
                else artifact.configuration.top_k
            )
            limit = min(limit, len(ranked))
            first = next(
                (
                    position
                    for position, item in enumerate(ranked[:limit], 1)
                    if item.chunk_id in relevant
                ),
                None,
            )
            output.extend(
                (
                    MetricResult(
                        metric=f"{label}_hit_at_k",
                        status="scored",
                        score=float(first is not None),
                        mode=f"k={limit}",
                    ),
                    MetricResult(
                        metric=f"{label}_mrr",
                        status="scored",
                        score=1.0 / first if first else 0.0,
                        mode=f"k={limit}",
                    ),
                )
            )
        return output


class RagasEvaluator:
    def __init__(
        self,
        llm: Any | None,
        *,
        timeout_seconds: float,
        context_precision_per_chunk_timeout_seconds: float,
        factual_timeout_seconds: float,
        retries: int,
        concurrency: int,
    ) -> None:
        if (
            timeout_seconds <= 0
            or context_precision_per_chunk_timeout_seconds <= 0
            or factual_timeout_seconds <= 0
            or retries < 0
            or concurrency <= 0
        ):
            raise ValueError("Invalid Ragas execution limits")
        self._llm = llm
        self._timeout = timeout_seconds
        self._context_precision_per_chunk_timeout = (
            context_precision_per_chunk_timeout_seconds
        )
        self._factual_timeout = factual_timeout_seconds
        self._retries = retries
        self._semaphore = asyncio.Semaphore(concurrency)
        self._cache: dict[tuple[str, str], float] = {}

    @staticmethod
    def metric_types() -> dict[str, type]:
        """Import only the pinned v0.4 collections API inside the adapter."""
        from ragas.metrics.collections import (
            ContextPrecisionWithReference,
            ContextRecall,
            FactualCorrectness,
        )

        return {
            "ragas_context_precision": ContextPrecisionWithReference,
            "ragas_context_recall": ContextRecall,
            "ragas_faithfulness": AlignedFaithfulness,
            "ragas_factual_correctness": FactualCorrectness,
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
                [artifact.packed_context.formatted_context]
                if artifact.packed_context and artifact.packed_context.formatted_context
                else []
            ),
            response=(render_answer(response.answer) if response else None),
            reference=case.reference_answer,
            required_fact_reference=(
                "\n".join(f"- {fact}" for fact in case.required_facts)
                if case.required_facts
                else case.reference_answer
            ),
        )

    async def evaluate(
        self, artifact: RagEvalRunArtifact, case: RagEvalCase
    ) -> list[MetricResult]:
        import hashlib
        import json

        inputs = self.inputs(artifact, case)
        results: list[MetricResult] = []
        metric_types = self.metric_types()
        for name in RAGAS_METRICS:
            mode = (
                artifact.configuration.factual_correctness_mode
                if name == "ragas_factual_correctness"
                else None
            )
            reason = self._inapplicable(name, artifact, case, inputs)
            if reason:
                results.append(
                    MetricResult(
                        metric=name, status="not_applicable", reason=reason, mode=mode
                    )
                )
                continue
            if self._llm is None:
                results.append(
                    MetricResult(
                        metric=name,
                        status="error",
                        reason="Judge model not configured",
                        mode=mode,
                    )
                )
                continue
            kwargs: dict[str, Any]
            if name == "ragas_context_precision":
                kwargs = dict(
                    user_input=inputs.user_input,
                    reference=inputs.required_fact_reference,
                    retrieved_contexts=inputs.retrieved_contexts,
                )
            elif name == "ragas_context_recall":
                kwargs = dict(
                    user_input=inputs.required_fact_reference,
                    reference=inputs.required_fact_reference,
                    retrieved_contexts=inputs.retrieved_contexts,
                )
            elif name == "ragas_faithfulness":
                kwargs = dict(
                    user_input=inputs.user_input,
                    response=inputs.response,
                    retrieved_contexts=inputs.packed_contexts,
                )
            elif name == "ragas_factual_correctness":
                kwargs = dict(
                    response=(f"Question: {inputs.user_input}\n{inputs.response}"),
                    reference=(
                        f"Question: {inputs.user_input}\nAnswer: {inputs.reference}"
                    ),
                )
            key = (
                name,
                hashlib.sha256(
                    json.dumps(
                        {
                            "kwargs": kwargs,
                            "mode": mode,
                            "judge": artifact.configuration.judge_model,
                            "rubric": artifact.configuration.rubric_version,
                            "ragas": artifact.configuration.ragas_version,
                            "context_precision_prompt": (
                                CONTEXT_PRECISION_PROMPT_VERSION
                                if name == "ragas_context_precision"
                                else None
                            ),
                            "factual_decomposition_prompt": (
                                FACTUAL_DECOMPOSITION_PROMPT_VERSION
                                if name == "ragas_factual_correctness"
                                else None
                            ),
                            "statement_generator_prompt": (
                                STATEMENT_GENERATOR_PROMPT_VERSION
                                if name == "ragas_faithfulness"
                                else None
                            ),
                            "nli_alignment": (
                                NLI_ALIGNMENT_VERSION
                                if name == "ragas_faithfulness"
                                else None
                            ),
                            "context_recall_prompt": (
                                CONTEXT_RECALL_PROMPT_VERSION
                                if name == "ragas_context_recall"
                                else None
                            ),
                        },
                        sort_keys=True,
                    ).encode()
                ).hexdigest(),
            )
            if key in self._cache:
                results.append(
                    MetricResult(
                        metric=name, status="scored", score=self._cache[key], mode=mode
                    )
                )
                continue
            try:
                metric_started = perf_counter()
                metric = metric_types[name](
                    self._llm, **({"mode": mode} if mode else {})
                )
                if name == "ragas_context_precision":
                    metric.prompt = ThesisContextPrecisionPrompt()
                elif name == "ragas_context_recall":
                    metric.prompt = ThesisContextRecallPrompt()
                elif name == "ragas_factual_correctness":
                    metric.prompt = ThesisClaimDecompositionPrompt()
                elif name == "ragas_faithfulness":
                    metric.statement_generator_prompt = ThesisStatementGeneratorPrompt()
                timeout = (
                    max(
                        self._timeout,
                        len(inputs.retrieved_contexts)
                        * self._context_precision_per_chunk_timeout,
                    )
                    if name == "ragas_context_precision"
                    else self._factual_timeout
                    if name == "ragas_factual_correctness"
                    else self._timeout
                )
                logger.info(
                    "thesis_rag.eval.metric.start case_id=%s metric=%s "
                    "timeout_seconds=%s",
                    case.case_id,
                    name,
                    timeout,
                )
                async with self._semaphore:
                    for attempt in range(self._retries + 1):
                        try:
                            raw = await asyncio.wait_for(
                                metric.ascore(**kwargs), timeout=timeout
                            )
                            score = float(raw.value)
                            if not math.isfinite(score):
                                raise ValueError("Ragas returned a non-finite score")
                            self._cache[key] = score
                            duration_ms = (perf_counter() - metric_started) * 1000
                            results.append(
                                MetricResult(
                                    metric=name,
                                    status="scored",
                                    score=score,
                                    mode=mode,
                                    duration_ms=duration_ms,
                                )
                            )
                            logger.info(
                                "thesis_rag.eval.metric.done case_id=%s metric=%s "
                                "score=%.4f duration_ms=%.1f",
                                case.case_id,
                                name,
                                score,
                                duration_ms,
                            )
                            break
                        except Exception:
                            if attempt == self._retries:
                                raise
            except Exception as exc:
                logger.error(
                    "thesis_rag.eval.metric.failed case_id=%s metric=%s reason=%s: %s",
                    case.case_id,
                    name,
                    type(exc).__name__,
                    exc,
                )
                results.append(
                    MetricResult(
                        metric=name,
                        status="error",
                        reason=f"{type(exc).__name__}: {exc}",
                        mode=mode,
                        duration_ms=(perf_counter() - metric_started) * 1000,
                    )
                )
        return results

    @staticmethod
    def _inapplicable(
        name: str, artifact: RagEvalRunArtifact, case: RagEvalCase, inputs: RagasInputs
    ) -> str | None:
        if name in case.metric_exclusions:
            return case.metric_exclusions[name]
        if artifact.mode == "fixed_context" and name in RAGAS_METRICS[:2]:
            return "Fixed context has no retrieval ranking"
        if artifact.mode == "retrieval" and name in RAGAS_METRICS[2:]:
            return "No generated response"
        if case.expected_status == "insufficient_evidence":
            return "Reference is an abstention case"
        if name in RAGAS_METRICS[:2] and not inputs.retrieved_contexts:
            return "No retrieved contexts"
        if name in RAGAS_METRICS[2:] and not inputs.response:
            return "No generated response"
        if name == "ragas_faithfulness" and not inputs.packed_contexts:
            return "No packed contexts"
        if name == "ragas_context_recall" and not inputs.required_fact_reference:
            return "No reviewed required facts"
        if (
            name not in ("ragas_faithfulness", "ragas_context_recall")
            and not inputs.reference
        ):
            return "No verified reference answer"
        return None


class DeterministicChecks:
    """Check observable contract invariants without calling an LLM."""

    @staticmethod
    def run(artifact: RagEvalRunArtifact, case: RagEvalCase) -> list[CheckResult]:
        request = artifact.request
        evidence = artifact.retrieval_result or artifact.fixed_context_bundle
        context = artifact.packed_context
        generation = artifact.generation_result
        results = [CheckResult(check="schema", status="passed")]
        results.append(
            CheckResult(
                check="expected_status",
                status=(
                    "not_applicable"
                    if artifact.mode == "retrieval" or generation is None
                    else "passed"
                    if generation.answer.status == case.expected_status
                    else "failed"
                ),
                reason=(
                    "No generated answer"
                    if artifact.mode == "retrieval" or generation is None
                    else None
                    if generation.answer.status == case.expected_status
                    else (
                        f"Expected {case.expected_status}, got "
                        f"{generation.answer.status}"
                    )
                ),
            )
        )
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
