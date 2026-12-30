"""Packs excerpts for the filing question-and-answer prompt."""

from dataclasses import dataclass

from app.filings.context_builder import SecFilingContextBuilder
from app.filings.schemas import (
    FilingEvidenceBundle,
    FilingPackedContext,
    FilingRetrievalRequest,
)
from app.llm.tokenization import ChatTokenCounter
from app.workflows.asset_thesis.prompts.filing import (
    AnalysisTask,
    ThesisFilingPromptBuilder,
)


@dataclass(frozen=True)
class _FilingAnswerPrompt:
    prompts: ThesisFilingPromptBuilder
    task: AnalysisTask
    request: FilingRetrievalRequest

    @property
    def version(self) -> str:
        return self.prompts.version

    def render(self, formatted_context: str) -> str:
        return self.prompts.build(
            task=self.task, request=self.request, formatted_context=formatted_context
        )


class FilingAnswerContextBuilder(SecFilingContextBuilder):
    def __init__(
        self,
        counter: ChatTokenCounter,
        prompts: ThesisFilingPromptBuilder,
        *,
        context_window_tokens: int,
        reserved_output_tokens: int,
        safety_margin_tokens: int,
    ) -> None:
        super().__init__(
            counter,
            context_window_tokens=context_window_tokens,
            reserved_output_tokens=reserved_output_tokens,
            safety_margin_tokens=safety_margin_tokens,
        )
        self._prompts = prompts

    def build(
        self, retrieved: FilingEvidenceBundle, *, task: AnalysisTask
    ) -> FilingPackedContext:
        """Pack for the filing question-answer prompt."""
        return self.pack(
            retrieved,
            prompt=_FilingAnswerPrompt(self._prompts, task, retrieved.request),
        )
