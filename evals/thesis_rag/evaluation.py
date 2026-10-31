"""Deterministic retrieval checks and isolated Ragas metric adapter."""

import asyncio
import math
from typing import Any

from pydantic import BaseModel

from app.domain.schemas.thesis_rag import FilingResearchAnswer
from evals.thesis_rag.judges import SemanticJudges as SemanticJudges
from evals.thesis_rag.models import (
    CheckResult,
    MetricResult,
    RagEvalCase,
    RagEvalChunkMapping,
    RagEvalRunArtifact,
)

RAGAS_METRICS = (
    "ragas_context_precision",
    "ragas_context_recall",
    "ragas_faithfulness",
    "ragas_factual_correctness",
    "ragas_noise_sensitivity",
)


class RagasInputs(BaseModel):
    """Project our saved artifact to the v0.4 metric adapter's input shape."""

    user_input: str
    retrieved_contexts: list[str]
    packed_contexts: list[str]
    response: str | None
    reference: str | None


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
    """ID-based Hit@k/MRR; alternatives are a union of verified chunk IDs."""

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
        anchors = [passage.anchor_id for passage in case.gold_evidence]
        if not anchors or any(
            anchor not in mapping.anchor_chunk_ids for anchor in anchors
        ):
            return [
                MetricResult(
                    metric=n, status="error", reason="Gold anchor mapping incomplete"
                )
                for n in names
            ]
        relevant = {
            chunk_id
            for anchor in anchors
            for chunk_id in mapping.anchor_chunk_ids[anchor]
        }
        if not relevant:
            return [
                MetricResult(
                    metric=n, status="error", reason="Gold anchor mapping has no chunks"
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
        retries: int,
        concurrency: int,
    ) -> None:
        if timeout_seconds <= 0 or retries < 0 or concurrency <= 0:
            raise ValueError("Invalid Ragas execution limits")
        self._llm = llm
        self._timeout = timeout_seconds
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
                [artifact.packed_context.formatted_context]
                if artifact.packed_context and artifact.packed_context.formatted_context
                else []
            ),
            response=(render_answer(response.answer) if response else None),
            reference=case.reference_answer,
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
                else artifact.configuration.noise_sensitivity_mode
                if name == "ragas_noise_sensitivity"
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
            if name in RAGAS_METRICS[:2]:
                kwargs = dict(
                    user_input=inputs.user_input,
                    reference=inputs.reference,
                    retrieved_contexts=inputs.retrieved_contexts,
                )
            elif name == "ragas_faithfulness":
                kwargs = dict(
                    user_input=inputs.user_input,
                    response=inputs.response,
                    retrieved_contexts=inputs.packed_contexts,
                )
            elif name == "ragas_factual_correctness":
                kwargs = dict(response=inputs.response, reference=inputs.reference)
            else:
                kwargs = dict(
                    user_input=inputs.user_input,
                    response=inputs.response,
                    reference=inputs.reference,
                    retrieved_contexts=inputs.packed_contexts,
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
                metric = metric_types[name](
                    self._llm, **({"mode": mode} if mode else {})
                )
                async with self._semaphore:
                    for attempt in range(self._retries + 1):
                        try:
                            raw = await asyncio.wait_for(
                                metric.ascore(**kwargs), timeout=self._timeout
                            )
                            score = float(raw.value)
                            if not math.isfinite(score):
                                raise ValueError("Ragas returned a non-finite score")
                            self._cache[key] = score
                            results.append(
                                MetricResult(
                                    metric=name, status="scored", score=score, mode=mode
                                )
                            )
                            break
                        except Exception:
                            if attempt == self._retries:
                                raise
            except Exception as exc:
                results.append(
                    MetricResult(
                        metric=name,
                        status="error",
                        reason=f"{type(exc).__name__}: {exc}",
                        mode=mode,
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
        if (
            name in ("ragas_faithfulness", "ragas_noise_sensitivity")
            and not inputs.packed_contexts
        ):
            return "No packed contexts"
        if name != "ragas_faithfulness" and not inputs.reference:
            return "No verified reference answer"
        return None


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
