"""Validate statement alignment before the pinned Ragas score calculations."""

import logging
from collections import defaultdict, deque
from collections.abc import Sequence
from typing import Protocol

from ragas.metrics.collections import Faithfulness
from ragas.metrics.collections.faithfulness.util import NLIStatementOutput

logger = logging.getLogger(__name__)


class _StatementVerdict(Protocol):
    statement: str
    verdict: int


def align_statement_verdicts[Verdict: _StatementVerdict](
    expected: Sequence[str], actual: Sequence[Verdict]
) -> list[Verdict]:
    """Restore input order; never use an unmatched judge statement in a score."""
    by_text: dict[str, deque[Verdict]] = defaultdict(deque)
    for item in actual:
        if item.verdict not in (0, 1):
            raise ValueError("Ragas judge returned a non-binary statement verdict")
        by_text[" ".join(item.statement.split())].append(item)
    aligned: list[Verdict] = []
    for statement in expected:
        matches = by_text[" ".join(statement.split())]
        if not matches:
            raise ValueError("Ragas judge omitted or rewrote an input statement")
        aligned.append(matches.popleft())
    if len(actual) != len(expected):
        logger.warning(
            "thesis_rag.eval.extra_statement_verdicts expected=%d returned=%d",
            len(expected),
            len(actual),
        )
    return aligned


class AlignedFaithfulness(Faithfulness):
    async def _create_verdicts(
        self, statements: list[str], context: str
    ) -> NLIStatementOutput:
        result = await super()._create_verdicts(statements, context)
        return NLIStatementOutput(
            statements=align_statement_verdicts(statements, result.statements)
        )
