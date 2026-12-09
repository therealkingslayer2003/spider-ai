"""T3 Current Catalysts prompt: dated events that could change a valuation input."""

from datetime import datetime

from app.llm.prompts.thesis_analysis_prompt import AnalysisPrompt

CATALYST_QUESTIONS: tuple[str, ...] = (
    "Recent events announced in current reports and press releases: "
    "acquisitions, divestitures, agreements, product launches, leadership "
    "changes, or financing.",
    "What guidance or outlook did management give for revenue, margins, or "
    "expenses in coming periods?",
    "What changed in the latest quarter according to MD&A, and what does "
    "management expect next?",
    "Announced restructuring, impairment, settlement, or other charges and "
    "their amounts.",
    "Share repurchase, dividend, debt issuance, or other capital allocation "
    "announcements.",
)

_TASK = """\
List the current catalysts for a retail investor research thesis.
A catalyst is a dated event, positive or negative, that the filings disclose
and that could change or reveal one of the valuation inputs.
- Count an event only if it happened or was announced in the 12 months before
  as_of, or is still pending. A charge, deal, or ruling from an earlier year
  is history: skip it unless an excerpt says it continues.
- Return at most six catalysts, the most relevant to the baseline first.
- Return an empty list when the excerpts disclose no such event.
- Do not list the next scheduled earnings report; code adds it."""

_FIELDS = """\
Fields per catalyst:
- title: a short name for the event.
- disclosed_event: what the filing says happened or was announced.
- event_date: the date the event happens or happened, if disclosed; else null.
- status: realized (already happened), guided (management expects it), or
  conditional (depends on approvals, negotiations, or other conditions).
- direction: positive, negative, mixed, or unclear for the business.
- potential_business_impact: the effect on revenue, margins, cash flow, or
  capital; say "could" when it is uncertain.
- linked_assumptions: the input IDs the event changes or reveals; an empty
  list when it changes none (always empty for financing events).
- horizon: when the effect would show, for example "next two quarters".
- evidence_ids: the labels of the excerpts that disclose the event."""

_EXAMPLE = """\
{"catalysts": [{"title": "Plant consolidation", "disclosed_event": "The company
announced it will close one plant and move its production to another site.",
"event_date": null, "status": "guided", "direction": "mixed",
"potential_business_impact": "Could lower manufacturing costs after one-time
closure charges.", "exposure": {"affected_business_line": "Industrial products",
"materiality": "undetermined", "basis": "The filing names closure charges but
gives no amount.", "undisclosed": ["total closure cost", "expected savings"],
"evidence_ids": ["E4"]}, "linked_assumptions": ["operating_margin"], "horizon":
"Next four quarters.", "evidence_ids": ["E4"]}]}"""

_CHECKLIST = """\
1. Every catalyst cites at least one E label that discloses it.
2. Every catalyst is recent or still pending; older history is left out.
3. Financing events link no input; discount_rate and terminal_growth_rate are
   never linked.
4. affected_business_line is copied exactly from the exposure map, or null.
5. Every percentage is copied from the inputs, not calculated."""


class ThesisCatalystsPromptBuilder:
    """Versioned with its retrieval questions, so a question change is a new version."""

    version = "thesis-catalysts-v2"
    questions = CATALYST_QUESTIONS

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
        )
