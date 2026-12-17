"""T4 Thesis Risks & Invalidation prompt, with one optional evidence request."""

from dataclasses import replace
from datetime import datetime

from app.llm.prompts.thesis_analysis_prompt import AnalysisPrompt

RISK_QUESTIONS: tuple[str, ...] = (
    "Risk factors that could materially affect revenue, margins, or the "
    "business model.",
    "Headwinds, uncertainties, and adverse trends management discusses in MD&A.",
    "Customer, supplier, or geographic concentration, and dependence on key partners.",
    "Pending litigation, regulatory investigations, or legal proceedings and "
    "potential losses.",
    "Segments or products with declining revenue, losses, or impairments.",
)

_TASK = """\
List the thesis risks for a retail investor research thesis.
A thesis risk is an observable condition, disclosed in the filings, that could
push results below the analyst consensus or prove the working hypothesis
wrong.
- Prefer risks specific to this company over generic boilerplate that any
  company could write.
- One risk per underlying cause: combine lawsuits, investigations, or rules
  about the same matter into one risk.
- Return at most six risks, the most threatening to the baseline first.
- Also return up to four thesis gaps."""

_FIELDS = """\
Fields per risk (code drops a risk that has no E label, no affected item, or
no invalidation signal):
- observable_risk: the condition, as the filing describes it.
- open_question: what is unknown about how it plays out (timing, likelihood,
  terms). Missing amounts go in exposure.undisclosed instead.
- affected_items: at least one consensus item ID the risk threatens.
- invalidation_signals: one to four observable developments that would show
  the risk is happening. Each has:
  - signal: the development; a numeric threshold only when the evidence
    supports it.
  - direction_if_seen: below or above, the way the affected items would move.
  - form: where it would first show up: 8-K (current report), 10-Q
    (quarterly report), or 10-K (annual report).
  - item: for an 8-K, the item number if known (2.02 results, 1.05
    cybersecurity incident, 8.01 other events, 1.01 material agreement,
    2.06 impairment); otherwise null.
- evidence_ids: the labels of the excerpts that disclose the risk.
thesis_gaps: missing evidence that limits testing the thesis as a whole, not
tied to one risk. Each gap has text and evidence_ids; a gap that comes from
your own analysis may have empty evidence_ids."""

_EXAMPLE = """\
{"risks": [{"observable_risk": "A regulator opened an investigation into the
company's pricing practices.", "open_question": "Whether the investigation
leads to fines or required pricing changes, and when.", "affected_items":
["revenue_next_year", "eps_next_year"], "exposure": {"affected_business_line":
"Consumer services", "materiality": "undetermined", "basis": "The filing does
not estimate a possible loss.", "undisclosed": ["possible fine",
"timeline"], "evidence_ids": ["E2"]}, "invalidation_signals": [{"signal": "The
regulator issues formal charges.", "direction_if_seen": "below", "form":
"8-K", "item": "8.01"}, {"signal": "The company records a legal accrual for
the matter.", "direction_if_seen": "below", "form": "10-Q", "item": null}],
"evidence_ids": ["E2"]}], "thesis_gaps": [{"text": "The filings do
not break out revenue by customer, so concentration cannot be tested.",
"evidence_ids": []}]}"""

_CHECKLIST = """\
1. Every risk cites at least one E label, at least one affected item, and at
   least one invalidation signal with its form.
2. Risks about the same matter are combined into one.
3. Company-specific risks come before generic ones.
4. affected_business_line is copied exactly from the exposure map, or null.
5. Every percentage is copied from the inputs, not calculated."""

_REQUEST = """\
evidence_request: if one missing excerpt would settle an important open
question, write one short search question for it (for example, about a
specific contract, customer, or charge). Otherwise null. The filings are then
searched once more and you answer again with the added excerpts."""


class ThesisRisksPromptBuilder:
    """Versioned with its retrieval questions, so a question change is a new version."""

    version = "thesis-risks-v3"
    questions = RISK_QUESTIONS

    def prompt(
        self,
        *,
        asset: str,
        company_name: str,
        as_of: datetime,
        baseline_block: str,
        facts_block: str,
    ) -> AnalysisPrompt:
        return AnalysisPrompt(
            version=self.version,
            task=_TASK,
            field_guide=_FIELDS,
            example=_EXAMPLE,
            checklist=_CHECKLIST,
            asset=asset,
            company_name=company_name,
            as_of=as_of,
            baseline_block=baseline_block,
            facts_block=facts_block,
            follow_up=_REQUEST,
        )

    def follow_up_prompt(self, first: AnalysisPrompt, request: str) -> AnalysisPrompt:
        """The same prompt after the requested search; no further request."""
        return replace(
            first,
            follow_up=(
                f"You asked for more evidence: '{request}'. The excerpts below "
                "now include the results of that search. Answer with the final "
                "risks; do not ask again."
            ),
        )
