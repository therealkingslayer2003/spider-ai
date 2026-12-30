"""T1 Asset Overview: facts block, exposure shares in code, and the subgraph."""

from datetime import date, timedelta
from typing import Any

import pytest

from app.domain.schemas.sec_entity import SecEntity
from app.domain.schemas.thesis_data import PreparedFilingCorpus
from app.filings.schemas import (
    FilingChunk,
    FilingDocumentVersion,
    FilingEvidenceBundle,
    FilingEvidenceExcerpt,
    FilingEvidenceSource,
    FilingRetrievalRequest,
)
from app.grounding.generation import GenerationPolicy
from app.workflows.asset_snapshot.schemas import StockAssetSnapshot
from app.workflows.asset_thesis.evidence import filing_evidence_id
from app.workflows.asset_thesis.overview import ThesisAssetOverviewGraph
from app.workflows.asset_thesis.overview.draft import BusinessLineDraft
from app.workflows.asset_thesis.overview.exposure import build_exposure_map
from app.workflows.asset_thesis.overview.facts import build_facts_block
from app.workflows.asset_thesis.prompts.overview import ThesisOverviewPromptBuilder
from app.workflows.asset_thesis.section_retrieval import (
    SectionRetriever,
    complete_lead_ins,
    merge_bundles,
)
from app.workflows.asset_thesis.state import PreparedThesisData
from tests.thesis.test_thesis_data_preparation import CIK, CLOSED_AS_OF, _normalize
from tests.thesis.test_thesis_plumbing import _Counter, _packer

POLICY = GenerationPolicy(infra_retries=0, infra_backoff_seconds=0)
FY25 = date(2025, 12, 31)


def _line(**changes: Any) -> BusinessLineDraft:
    values: dict[str, Any] = {
        "business_line": "Payment network",
        "breakdown": "category",
        "reported_amount": 90.0,
        "scale": "units",
        "period_end": FY25,
        "period_months": 12,
        "evidence_ids": [filing_evidence_id("chunk-1")],
    }
    values.update(changes)
    return BusinessLineDraft(**values)


def test_facts_block_labels_inputs_and_computes_ratios_in_code():
    block = build_facts_block(_normalize())
    assert "[F1] revenue, FY2025 (ended 2025-12-31): 120" in block.text
    assert "revenue growth, FY2025 vs FY2024: 8.1%" in block.text
    assert "operating margin, FY2025: 33.3%" in block.text
    assert "three months ended 2026-03-31" in block.text
    assert "income_tax_expense" not in block.text
    assert {8.1, 33.3} <= block.computed_percentages
    labels = [f"F{i}" for i in range(1, len(block.facts) + 1)]
    assert all(f"[{label}]" in block.text for label in labels)
    assert build_facts_block(None).facts == []


def test_exposure_shares_use_matching_period_totals_and_explain_gaps():
    financials = _normalize()
    lines = [
        _line(),
        _line(
            business_line="Services",
            reported_amount=0.031,
            scale="thousands",
            period_end=date(2026, 3, 31),
            period_months=3,
        ),
        _line(business_line="Nine months", period_months=9),
        _line(business_line="Too big", reported_amount=500.0),
        _line(
            business_line="Undisclosed",
            reported_amount=None,
            scale=None,
            note="Not separately disclosed.",
        ),
    ]
    exposures, totals = build_exposure_map(lines, financials)
    shares = {item.business_line: item for item in exposures}

    assert shares["Payment network"].revenue_share == pytest.approx(0.75)
    assert shares["Services"].revenue_share == pytest.approx(1.0)
    revenue_fy25 = next(
        i for i in financials.annual if i.metric == "revenue" and i.period_end == FY25
    )
    assert set(revenue_fy25.evidence_ids) <= set(shares["Payment network"].evidence_ids)
    assert set(revenue_fy25.evidence_ids) <= totals
    assert "9-month" in shares["Nine months"].share_unavailable_reason
    assert "does not fit" in shares["Too big"].share_unavailable_reason
    assert shares["Undisclosed"].share_unavailable_reason == "Not separately disclosed."
    assert shares["Too big"].evidence_ids == [filing_evidence_id("chunk-1")]


def _request(question: str = "q") -> FilingRetrievalRequest:
    return FilingRetrievalRequest(
        research_id="r1",
        question=question,
        asset="EXM",
        issuer_cik=CIK,
        as_of=CLOSED_AS_OF,
        corpus={"corpus_id": "corpus-1", "index_version": "index-1"},
        top_k=2,
    )


def _excerpt(rank: int, chunk: str, text: str) -> FilingEvidenceExcerpt:
    return FilingEvidenceExcerpt(
        rank=rank,
        chunk_id=chunk,
        text=text,
        source=FilingEvidenceSource(
            document=FilingDocumentVersion(
                document_id="doc-1", content_sha256="a" * 64
            ),
            accession_number="a-26",
            filename="k.htm",
            form="10-K",
            source_url="https://www.sec.gov/Archives/edgar/data/123/a26/k.htm",
            published_at=CLOSED_AS_OF - timedelta(days=100),
            report_period_end=FY25,
            section_path=["Item 7"],
            source_locator=f"body > p:nth-of-type({rank})",
        ),
    )


def _bundle(
    question: str, excerpts: list[FilingEvidenceExcerpt]
) -> FilingEvidenceBundle:
    return FilingEvidenceBundle(
        request=_request(question),
        parser_version="p1",
        splitter_version="s1",
        embedding_version="e1",
        excerpts=excerpts,
    )


def test_merge_interleaves_questions_and_removes_duplicates():
    merged = merge_bundles(
        [
            _bundle("a", [_excerpt(1, "c1", "A1"), _excerpt(2, "c2", "A2")]),
            _bundle("b", [_excerpt(1, "c3", "B1"), _excerpt(2, "c1", "dup")]),
        ]
    )
    assert [e.chunk_id for e in merged.excerpts] == ["c1", "c3", "c2"]
    assert [e.rank for e in merged.excerpts] == [1, 2, 3]
    assert merged.request.question == "a | b"


class _Retrieval:
    def __init__(self) -> None:
        self.questions: list[str] = []

    async def retrieve(self, request: FilingRetrievalRequest) -> FilingEvidenceBundle:
        self.questions.append(request.question)
        index = len(self.questions)
        return _bundle(
            request.question,
            [_excerpt(1, f"chunk-{index}", f"Excerpt for question {index}.")],
        )


class _Model:
    def __init__(self, *payloads: dict[str, Any]) -> None:
        self.payloads = list(payloads)
        self.prompts: list[str] = []

    async def generate(self, message: str, *, response_schema: Any) -> Any:
        self.prompts.append(message)
        return response_schema.model_validate(self.payloads.pop(0))


def _draft(*, extra_label: str | None = None) -> dict[str, Any]:
    drivers = [{"text": "Transaction volume drives revenue.", "evidence_ids": ["E1"]}]
    if extra_label:
        drivers.append({"text": "Invented support.", "evidence_ids": [extra_label]})
    return {
        "business_description": {
            "text": "Example runs a payment network.",
            "evidence_ids": ["E2"],
        },
        "main_economic_drivers": drivers,
        "historical_financial_context": [
            {"text": "Revenue grew 8.1% in FY2025.", "evidence_ids": ["F1", "F6"]}
        ],
        "business_lines": [
            {
                "business_line": "Payment network",
                "breakdown": "category",
                "reported_amount": 90,
                "scale": "units",
                "period_end": "2025-12-31",
                "period_months": 12,
                "evidence_ids": ["E1"],
            }
        ],
        "working_hypothesis": {
            "observed_facts": [
                {"text": "Cross-border volume rose.", "evidence_ids": ["E3"]},
                {"text": "Uncited.", "evidence_ids": []},
            ],
            "statement": {
                "text": "Cross-border volume lifts growth.",
                "evidence_ids": ["E3"],
            },
            "affected_items": ["revenue_next_year"],
            "strongest_alternative_explanation": {
                "text": "Pricing, not volume, drove the change.",
                "evidence_ids": [],
            },
            "status": "untested",
        },
    }


def _prepared(*, corpus: bool = True) -> PreparedThesisData:
    return PreparedThesisData(
        entity=SecEntity(cik=CIK, name="Example Corp"),
        filings_index=PreparedFilingCorpus(
            corpus_id="corpus-1",
            index_version="index-1",
            issuer_cik=CIK,
            accession_numbers=["a-26"],
        )
        if corpus
        else None,
        financials=_normalize(),
        market_data=None,
        coverage={
            key: {"status": "complete", "explanation": "ok", "evidence_ids": []}
            for key in [
                "latest_10k",
                "subsequent_10q",
                "recent_8k_and_html_exhibits",
                "company_facts",
                "market_price",
            ]
        }
        | {"complete_financial_years": [2025], "limitations": []},
        valuation_eligibility="eligible",
    )


class _Metadata:
    def __init__(self, chunks: list[FilingChunk] | None = None) -> None:
        self.chunks = chunks or []

    async def get_corpus_chunks(self, corpus_id: str) -> list[FilingChunk]:
        return self.chunks


def _graph(model: _Model, retrieval: _Retrieval) -> ThesisAssetOverviewGraph:
    return ThesisAssetOverviewGraph(
        SectionRetriever(retrieval, _Metadata(), top_k=2),  # type: ignore[arg-type]
        _packer(window=20000),
        ThesisOverviewPromptBuilder(),
        model,  # type: ignore[arg-type]
        policy=POLICY,
    )


async def test_overview_graph_cites_stable_ids_and_computes_exposure():
    retrieval = _Retrieval()
    model = _Model(_draft(extra_label="E99"), _draft(extra_label="E99"))
    snapshot = StockAssetSnapshot(
        asset="EXM",
        asset_type="stock",
        summary="Earlier snapshot summary.",
        business_or_asset_profile="Payments.",
        market_context="Payments.",
        peer_landscape=[],
        structural_drivers=[],
        structural_risks=[],
        data_scope="profile_only",
    )
    output = await _graph(model, retrieval).ainvoke(
        {
            "asset": "EXM",
            "research_id": "r1",
            "as_of": CLOSED_AS_OF,
            "prepared_data": _prepared(),
            "snapshot_context": snapshot,
        }
    )

    assert retrieval.questions == list(ThesisOverviewPromptBuilder.questions)
    prompt = model.prompts[0]
    assert "[E1]" in prompt and "[F1] revenue" in prompt
    assert "Earlier snapshot summary." in prompt and "never cite it" in prompt
    assert "Cite only these labels" in model.prompts[1]

    overview = output["result"]
    assert overview.business_description.evidence_ids == [filing_evidence_id("chunk-2")]
    assert overview.main_economic_drivers[1].evidence_ids == []
    line = overview.exposure_map[0]
    assert line.revenue_share == pytest.approx(0.75)
    assert overview.working_hypothesis.affected_items == ["revenue_next_year"]
    assert [f.text for f in overview.working_hypothesis.observed_facts] == [
        "Cross-border volume rose."
    ]

    evidence_ids = {record.evidence_id for record in output["evidence"]}
    cited = {
        ref for claim in [overview.business_description] for ref in claim.evidence_ids
    }
    assert cited | set(line.evidence_ids) <= evidence_ids
    assert filing_evidence_id("chunk-4") not in evidence_ids
    assert any("E99" in note for note in output["dropped_claims"])
    assert any("retried" in note for note in output["dropped_claims"])


async def test_overview_without_a_corpus_uses_facts_only():
    retrieval = _Retrieval()
    draft = _draft()
    for claim in [
        draft["business_description"],
        draft["main_economic_drivers"][0],
        draft["working_hypothesis"]["statement"],
        draft["working_hypothesis"]["observed_facts"][0],
    ]:
        claim["evidence_ids"] = []
    draft["business_lines"] = []
    model = _Model(draft)
    output = await _graph(model, retrieval).ainvoke(
        {
            "asset": "EXM",
            "research_id": "r1",
            "as_of": CLOSED_AS_OF,
            "prepared_data": _prepared(corpus=False),
        }
    )
    assert retrieval.questions == []
    assert "SEC filing excerpts\n(none)" in model.prompts[0]
    assert output["result"].exposure_map == []
    assert all(record.kind == "company_fact" for record in output["evidence"])
    assert _Counter.version


def test_facts_block_computes_every_quoted_ratio_for_every_period():
    block = build_facts_block(_normalize())
    assert (
        "revenue growth, quarter ended 2026-03-31 vs quarter ended 2025-03-31: 10.7%"
        in block.text
    )
    assert "operating margin, quarter ended 2025-03-31" not in block.text
    assert "operating_income growth, FY2025 vs FY2024" in block.text
    # Revenue from a zero or negative base never yields a growth line.
    assert "growth" not in build_facts_block(_normalize(payload={"facts": {}})).text


def _chunk(position: int, text: str) -> FilingChunk:
    return FilingChunk(
        chunk_id=f"chunk-{position}",
        document=FilingDocumentVersion(document_id="doc-1", content_sha256="a" * 64),
        text=text,
        section_path=["Note 3. Revenue"],
        position=position,
        source_locator=f"body > table:nth-of-type({position})",
        token_count=5,
        parser_version="p1",
        splitter_version="s1",
    )


def test_lead_in_excerpts_bring_the_table_that_follows():
    chunks = [
        _chunk(43, "Note 3. Revenue\nDisaggregated net revenue were as follows:"),
        _chunk(44, "Payment network | 6,000 | Value-added services | 3,807"),
        _chunk(45, "Unrelated paragraph."),
    ]
    bundle = _bundle(
        "q",
        [
            _excerpt(1, "chunk-43", chunks[0].text),
            _excerpt(2, "chunk-45", chunks[2].text),
        ],
    )
    completed = complete_lead_ins(bundle, chunks)
    assert [e.chunk_id for e in completed.excerpts] == [
        "chunk-43",
        "chunk-44",
        "chunk-45",
    ]
    table = completed.excerpts[1]
    assert table.text.startswith("Payment network")
    assert table.source.source_locator == "body > table:nth-of-type(44)"
    assert [e.rank for e in completed.excerpts] == [1, 2, 3]
    # A chunk already retrieved is not added twice.
    again = complete_lead_ins(completed, chunks)
    assert len(again.excerpts) == 3


def test_breakdown_shares_over_total_revenue_are_all_rejected():
    lines = [
        _line(business_line="A", reported_amount=100.0),
        _line(business_line="B", reported_amount=40.0),
        _line(business_line="North", breakdown="region", reported_amount=60.0),
    ]
    exposures, totals = build_exposure_map(lines, _normalize())
    shares = {item.business_line: item for item in exposures}
    assert shares["A"].revenue_share is None and shares["B"].revenue_share is None
    assert "sum to more than total revenue" in shares["A"].share_unavailable_reason
    assert shares["North"].revenue_share == pytest.approx(0.5)
    assert totals


def test_numeric_guard_flags_only_unsupported_percentages():
    from app.grounding.numeric_check import (
        allowed_percentages,
        unsupported_percentages,
    )

    allowed = allowed_percentages({16.4, 58.8}, ["Net revenue increased 14% in Q3."])
    assert unsupported_percentages("Revenue grew 16.4%, margin 58.8%.", allowed) == []
    assert unsupported_percentages("Revenue grew about 16%.", allowed) == []
    assert unsupported_percentages("Q3 revenue rose 14%.", allowed) == []
    assert unsupported_percentages("Net income rose 18.5%.", allowed) == [18.5]


def test_a_dollar_figure_the_inputs_do_not_print_is_found():
    from app.grounding.numeric_check import unsupported_dollars

    inputs = "Repurchases of $2.5-$3.0 billion; revenue $37.37B; price $645.77."
    assert unsupported_dollars("between $2.0-$3.0 billion", inputs) == ["$2.0"]
    assert unsupported_dollars("$2.5-$3.0 billion, $37.4 billion", inputs) == []
    assert unsupported_dollars("$37,370 million at $646 a share", inputs) == []
    assert unsupported_dollars("$645.77 billion", inputs) == ["$645.77 billion"]


def test_a_move_stated_the_wrong_way_round_is_found():
    from app.grounding.numeric_check import reversed_moves

    assert reversed_moves("Operating margin increased to 60.4% in FY2026 from 62.4%.")
    assert reversed_moves("Operating margin fell to 59.8% (from 58.8%).")
    assert reversed_moves("Margin increased to 59.8% (from 58.8%).") == []
    assert reversed_moves("Margin fell to 60.4% from 62.4%.") == []


def test_prose_loses_labels_and_internal_names():
    from app.workflows.asset_thesis.claim_text import clean_text, is_speculation

    assert clean_text("Tariffs slow demand, as noted in E3 and E17.") == (
        "Tariffs slow demand.",
        ["E3", "E17"],
    )
    assert clean_text("eps_next_year rises [F1, F2].") == (
        "Next year's EPS rises.",
        ["F1", "F2"],
    )
    assert clean_text("From $17.7 billion (FY2024, F6) to $12.3 billion ().") == (
        "From $17.7 billion (FY2024) to $12.3 billion.",
        ["F6"],
    )
    assert is_speculation("The growth could be temporary.")
    assert not is_speculation("The board approved it in May 2026.")


def test_a_quarters_amount_is_not_a_fiscal_years():
    from app.grounding.numeric_check import quarters_called_years

    quarters = [9_807_000_000.0]
    wrong = "FY2026 revenue grew 14% to $9.807 billion."
    assert quarters_called_years(wrong, quarters) == ["$9.807 billion"]
    for fine in (
        "Q3 2026 revenue grew 14% to $9.807 billion.",
        "FY2025 revenue was $32.791 billion.",
        "FY2025 revenue was $32.791 billion. Last quarter it was $9.807 billion.",
    ):
        assert quarters_called_years(fine, quarters) == []


def test_numeric_guard_keeps_declines_and_rejects_a_reversed_sign():
    from app.grounding.numeric_check import (
        allowed_percentages,
        unsupported_percentages,
    )

    allowed = allowed_percentages({-6.8, 1030.4}, ["Footwear | 120 | 129 | (7 | )%"])
    assert unsupported_percentages("Revenue fell 6.8% in FY2025.", allowed) == []
    assert unsupported_percentages("Revenue growth was -6.8%.", allowed) == []
    assert unsupported_percentages("Revenue rose 6.8% in FY2025.", allowed) == [6.8]
    assert unsupported_percentages("Footwear declined 7%.", allowed) == []
    assert unsupported_percentages("Net income grew 1030.4%.", allowed) == []


async def test_overview_drops_list_claims_with_invented_percentages():
    draft = _draft()
    draft["historical_financial_context"].append(
        {"text": "Net income rose 18.5% in FY2025.", "evidence_ids": ["F3"]}
    )
    model = _Model(draft)
    output = await _graph(model, _Retrieval()).ainvoke(
        {
            "asset": "EXM",
            "research_id": "r1",
            "as_of": CLOSED_AS_OF,
            "prepared_data": _prepared(),
        }
    )
    texts = [c.text for c in output["result"].historical_financial_context]
    assert "Net income rose 18.5% in FY2025." not in texts
    assert "Revenue grew 8.1% in FY2025." in texts
    assert any("18.5%" in note for note in output["dropped_claims"])
