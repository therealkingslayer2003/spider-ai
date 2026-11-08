"""Small task-specific clarifications for the pinned Ragas metric prompts."""

import json

from ragas.metrics.collections.context_precision.util import ContextPrecisionPrompt
from ragas.metrics.collections.context_recall.util import ContextRecallPrompt
from ragas.metrics.collections.factual_correctness.util import (
    ClaimDecompositionInput,
    ClaimDecompositionPrompt,
)
from ragas.metrics.collections.faithfulness.util import (
    StatementGeneratorInput,
    StatementGeneratorPrompt,
)


class ThesisContextPrecisionPrompt(ContextPrecisionPrompt):
    instruction = (
        "Given a question, reference answer, and one retrieved context, decide "
        "whether this context directly supports at least one factual part of "
        "the reference answer. A context need not support every part of a "
        "multi-part answer to be useful. Give verdict 1 when it supports a "
        "part, and 0 when it supports none. Read numeric values under their "
        "table row and column headers. Do not equate a calendar year in a table "
        "date with the issuer's fiscal-year number; compare the reported period "
        "and the requested metric instead. Ignore unrelated surrounding text."
    )


class ThesisContextRecallPrompt(ContextRecallPrompt):
    instruction = (
        "Classify each statement in the reference answer against the retrieved "
        "context. The user input repeats the reference facts for interface "
        "compatibility; it adds no new claim. Judge each statement's own amount, "
        "unit, category, duration, and period date. "
        "Read table values under their column headers. A calendar year in a "
        "table date is not necessarily the issuer's fiscal-year number; do not "
        "reject an otherwise matching dated table cell on that assumption. "
        "Return 1 only when the context supports the statement and 0 otherwise."
    )


class ThesisClaimDecompositionPrompt(ClaimDecompositionPrompt):
    """Keep reported metric, amount, unit, and period in each extracted claim."""

    def to_string(self, input_data: ClaimDecompositionInput) -> str:
        return (
            "Extract independently verifiable factual claims from the answer. "
            "The question provides context only; it is not itself a claim. "
            "Preserve exact metric names, amounts, units, and periods. "
            "Ignore citation IDs and do not add facts. "
            "With low atomicity, keep related facts together; with high atomicity, "
            "split them. With low coverage, keep the main facts; with high "
            "coverage, include all factual details. "
            'Return only JSON of the form {"claims": ["claim"]}.\n'
            f"Input: {json.dumps(input_data.model_dump(), ensure_ascii=False)}"
        )


class ThesisStatementGeneratorPrompt(StatementGeneratorPrompt):
    """Extract short financial statements for faithfulness and noise scoring."""

    def to_string(self, input_data: StatementGeneratorInput) -> str:
        return (
            "Break the answer into independently checkable factual statements. "
            "Use the question only to clarify the requested metric and period. "
            "Preserve each reported metric, category, amount, unit, and period. "
            "Ignore citation IDs; do not add facts. "
            'Return only JSON of the form {"statements": ["statement"]}.\n'
            f"Input: {json.dumps(input_data.model_dump(), ensure_ascii=False)}"
        )
