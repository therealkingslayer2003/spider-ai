"""The chain thesis: facts picked by the model, printed by code, checked links."""

from datetime import date

from app.domain.schemas.economic_chains import (
    Bet,
    BusinessView,
    Chain,
    Claim,
    Step,
)
from app.grounding.generation import GenerationPolicy
from app.workflows.asset_thesis.economic.chain_drafts import (
    ChainDraft,
    ChainReview,
    ChecksDraft,
    StepVerdict,
)
from app.workflows.asset_thesis.economic.chain_graph import topics
from app.workflows.asset_thesis.economic.chains import (
    ChainWriter,
    applied,
    filing_schedule,
    numbers_in,
    sentence_like,
    unprinted_numbers,
)
from app.workflows.asset_thesis.economic.references import ReferenceBook
from app.workflows.asset_thesis.economic.watch import NextReport
from tests.thesis.economic.helpers import passage
from tests.thesis.economic.test_sections import FRAME, ScriptedModel

POLICY = GenerationPolicy(infra_retries=0, infra_backoff_seconds=0)


def test_numbers_left_to_the_references_are_found():
    assert numbers_in("Revenue rose 12% to $4.2 billion.") == ["12%", "$4.2"]
    assert numbers_in("It holds 1,200 stores and 35 plants.") == ["1,200", "35"]
    assert numbers_in("Margins fell 0.5 percent.") == ["0.5 percent"]


def test_years_quarters_ids_dates_and_product_names_are_allowed():
    text = (
        "In Q4 FY2027 and fiscal 2026, after the ruling of March 3, 2027, the "
        "H100 and Llama 4 launch [F12, E3] in H2."
    )
    assert numbers_in(text) == []
    assert numbers_in("Read Note 8 of the 10-Q and Item 2.02 of the 8-K.") == []


def test_dates_and_legal_ages_are_not_numbers_but_amounts_after_over_are():
    text = "Filed 2026-10-21, ruled on 21 October; under-18 and under 13s are barred."
    assert numbers_in(text) == []
    assert numbers_in("It rose over 18% and over 21,000 stores.") == ["18%", "21,000"]


def _chain(**changes) -> dict:
    chain = {
        "title": "Customer financing ties revenue to funding",
        "kind": "risk",
        "start": [{"ref": "E1", "words": "We guarantee leases of customers"}],
        "steps": [
            {
                "text": "A customer who cannot pay leaves it owing.",
                "refs": ["E1"],
                "basis": "shown",
            },
            {
                "text": "Less cash would be left for buybacks.",
                "refs": [],
                "basis": "inferred",
            },
        ],
        "reaches": "the whole business",
        "direction": "hurts",
        "size": "material",
        "size_against": ["F1"],
        "timing": "no date given",
    }
    return chain | changes


def _writer(*answers):
    model, book = ScriptedModel(*answers), ReferenceBook()
    book.figure(
        "Twelve months: revenue $10.0 billion, cash from operations $3.0 billion.", []
    )
    book.passage(
        passage(
            "We guarantee leases of customers that buy our systems. We may have to "
            "pay up to $2.0 billion over ten years if they default."
        )
    )
    return ChainWriter(model, book, POLICY), model


BUSINESS = BusinessView(
    business_model=Claim(text="It sells systems.", refs=["F1"]),
    earns_now=[],
    strength="solid",
    strength_reasons=[],
    bets=[],
)


async def test_a_chain_with_a_number_is_retried_then_kept_when_fixed():
    bad = _chain(title="Guarantees could cost 40% of its cash")
    writer, model = _writer({"chains": [bad]}, {"chains": [_chain()]})
    chains = await writer.chains(
        FRAME,
        topic="money owed",
        business=BUSINESS,
        figures="- F1: Twelve months: revenue $10.0 billion.",
        passages=["E1"],
        today=date(2026, 12, 17),
    )
    assert [c.id for c in chains] == ["C1"]
    assert "40% is not printed in the material" in model.prompts[1]


async def test_a_chain_citing_what_it_was_not_shown_is_dropped_after_the_retry():
    bad = _chain(size_against=["F9"])
    writer, _ = _writer({"chains": [bad]}, {"chains": [bad]})
    chains = await writer.chains(
        FRAME,
        topic="money owed",
        business=BUSINESS,
        figures="- F1: Twelve months: revenue $10.0 billion.",
        passages=["E1"],
        today=date(2026, 12, 17),
    )
    assert chains == []
    assert any("dropped" in n for n in writer.notes)


def test_a_catalyst_must_start_from_a_passage():
    draft = ChainDraft.model_validate(
        _chain(kind="catalyst", start=[{"ref": "F1", "words": ""}])
    )
    writer, _ = _writer()
    found = writer.chain_problems(draft, {"F1", "E1"}, "")
    assert any("passage (E)" in p for p in found)


async def test_code_prints_the_facts_a_chain_starts_from_and_is_sized_against():
    start = [
        {"ref": "F1", "words": "revenue fell"},
        {"ref": "E1", "words": "We have to pay $2.0 billion if they default"},
    ]
    writer, _ = _writer({"chains": [_chain(start=start)]})
    [chain] = await _chains(writer)
    assert "fell" not in chain.start.text
    assert "revenue $10.0 billion" in chain.start.text
    # The whole sentence, with the condition and the period the copy left out.
    assert "“We may have to pay up to $2.0 billion over ten years" in chain.start.text
    assert chain.start.refs == ["F1", "E1"]
    assert chain.size_reason == writer.book.text(["F1"])


async def test_words_that_are_not_in_the_passage_cost_the_chain():
    bad = _chain(start=[{"ref": "E1", "words": "Its rival cut prices last summer"}])
    writer, model = _writer({"chains": [bad]}, {"chains": [bad]})
    assert await _chains(writer) == []
    assert "the words given for E1 are not in it" in model.prompts[1]


async def test_two_chains_from_the_same_fact_and_direction_are_one():
    again = _chain(title="Leases could drain cash")
    other = _chain(title="Leases could win customers", direction="helps")
    writer, _ = _writer({"chains": [_chain(), again, other]})
    assert [c.title for c in await _chains(writer)] == [
        _chain()["title"],
        other["title"],
    ]


def test_a_copied_sentence_is_found_and_a_long_one_is_cut():
    text = "• Revenue rose. • We opened two plants\nin Ohio this year. " + "X " * 400
    assert sentence_like("opened two plants in Ohio", text) == (
        "We opened two plants in Ohio this year."
    )
    assert sentence_like("Ohio", text) == ""
    assert len(sentence_like("a b c d", "A b c d " + "word " * 200)) < 430


async def _chains(writer, **changes):
    options = {
        "topic": "money owed",
        "business": BUSINESS,
        "figures": "- F1: Twelve months: revenue $10.0 billion.",
        "passages": ["E1"],
        "today": date(2026, 12, 17),
    }
    return await writer.chains(FRAME, **(options | changes))


def _built() -> Chain:
    return Chain(
        id="C1",
        topic="money owed",
        start=Claim(text="“We guarantee leases of customers.”", refs=["E1"]),
        steps=[Step(**s) for s in _chain()["steps"]],
        size_reason="Twelve months: revenue $10.0 billion.",
        **{k: v for k, v in _chain().items() if k not in ("start", "steps")},
    )


def test_checker_verdicts_mark_links_and_cut_at_a_contradiction():
    verdicts = ChecksDraft(
        verdicts=[
            StepVerdict(
                chain="C1", step=1, verdict="inference", quote="", reason="Not stated."
            ),
            StepVerdict(
                chain="C1",
                step=2,
                verdict="contradicted",
                quote="The customer pays, not us.",
                reason="Wrong party.",
            ),
        ],
        reviews=[],
    )
    notes: list[str] = []
    [chain] = applied([_built()], verdicts, notes, {"C1": "The customer pays, not us."})
    assert [s.basis for s in chain.steps] == ["inferred"]
    assert chain.steps[0].check == "Not stated."
    assert notes == ["check: cut C1 at step 2: Wrong party."]


async def test_the_checker_sees_only_the_cited_references_and_answers_each_step():
    full = [
        {
            "chain": "C1",
            "step": i,
            "verdict": "supported",
            "quote": "",
            "reason": "Stated.",
        }
        for i in (1, 2)
    ]
    same = [{"chain": "C1", "size": "material"}]
    writer, model = _writer(
        {"verdicts": full[:1], "reviews": same}, {"verdicts": full, "reviews": same}
    )
    writer.book.passage(passage("An unrelated passage about stores."))
    [chain] = await writer.check([_built()], "money owed")
    assert "no verdict for C1 step 2" in model.prompts[1]
    assert "unrelated passage" not in model.prompts[0]
    assert all(s.basis == "shown" for s in chain.steps)


async def test_watch_items_take_the_chain_size_and_a_code_written_date():
    report = NextReport(
        period="Q4 FY2026",
        end=date(2026, 12, 31),
        when="With the Q4 FY2026 results, expected around Feb 10, 2027.",
        where="The results letter (8-K, item 2.02), then the 10-K.",
    )
    answer = {
        "in_short": ["It sells systems to customers it also backs."],
        "questions": [
            {
                "question": "Do the guarantees keep customers buying?",
                "chain": "C1",
                "step": 1,
                "why_open": {"text": "It guarantees leases.", "refs": ["E1"]},
            }
        ],
        "watch": [
            {
                "chain": "C1",
                "signal": "A payment made under a customer lease guarantee",
                "where": "annual_report",
                "where_detail": "Commitments and contingencies note",
                "if_confirms": "Cash meant for buybacks goes to customers' debts.",
                "if_breaks": "The guarantees stay a promise that costs nothing.",
            }
        ],
    }
    chain = _built()
    chain.steps[0] = chain.steps[0].model_copy(update={"basis": "inferred"})
    writer, _ = _writer(answer)
    _, questions, watch = await writer.conclusions(FRAME, BUSINESS, [chain], report)
    assert len(questions) == 1
    assert watch[0].when == filing_schedule(report)["annual_report"]
    assert watch[0].size == "material" and watch[0].size_against == ["F1"]


async def test_a_question_on_a_shown_link_is_sent_back():
    chain = _built()
    answer = {
        "in_short": ["It sells systems."],
        "questions": [
            {
                "question": "Do the guarantees matter?",
                "chain": "C1",
                "step": 1,
                "why_open": {"text": "It guarantees leases.", "refs": ["E1"]},
            }
        ],
        "watch": [],
    }
    fixed = {**answer, "questions": [{**answer["questions"][0], "step": 2}]}
    writer, model = _writer(answer, fixed)
    _, questions, _ = await writer.conclusions(FRAME, BUSINESS, [chain], None)
    assert "test an inferred step (2)" in model.prompts[1]
    assert questions[0].step == 2


def test_the_checker_corrects_a_size():
    review = ChainReview(chain="C1", size="limited")
    notes: list[str] = []
    [chain] = applied([_built()], ChecksDraft(verdicts=[], reviews=[review]), notes, {})
    assert chain.size == "limited" and chain.title == _built().title
    assert notes == ["check: C1 was material, now limited"]


async def test_a_bet_the_references_contradict_is_dropped():
    right = Claim(text="It rents out systems.", refs=["E1"])
    wrong = Claim(text="It sells leases to customers.", refs=["E1"])
    bet = Bet(
        name="Cloud",
        what=right,
        stake=right,
        expects=None,
        today="new",
        line_refs=[],
        payoff="Fees.",
    )
    bets = [bet, bet.model_copy(update={"what": wrong}), bet]
    quotes = ["", "We guarantee leases of customers", ""]
    verdicts = [
        {
            "claim": f"B{i}",
            "verdict": "supported" if i == 1 else "contradicted",
            "quote": quote,
            "reason": "E1 says it guarantees them.",
        }
        for i, quote in enumerate(quotes, 1)
    ]
    writer, model = _writer({"verdicts": verdicts})
    checked = await writer.check_business(BUSINESS.model_copy(update={"bets": bets}))
    assert "B2: It sells leases to customers. [E1]" in model.prompts[0]
    # The third contradiction comes without the words that contradict.
    assert checked.bets == [bet, bet]


async def test_a_business_without_bets_needs_no_check():
    writer, model = _writer()
    assert await writer.check_business(BUSINESS) == BUSINESS
    assert model.prompts == []


async def test_repeats_are_left_out_but_never_both_of_a_pair():
    chains = [_built().model_copy(update={"id": i}) for i in ("C1", "C2", "C3")]
    pairs = [("C1", "C2"), ("C2", "C1")]
    writer, _ = _writer(
        {"repeats": [{"keep": k, "drop": d, "same_cause": "x"} for k, d in pairs]}
    )
    assert [c.id for c in await writer.distinct(chains)] == ["C1", "C3"]


def test_every_new_bet_gets_a_topic_on_how_it_could_fail():
    claim = Claim(text="It builds data centres.", refs=["E1"])
    bet = Bet(
        name="Frontier AI",
        what=claim,
        stake=claim,
        expects=None,
        today="new",
        line_refs=[],
        payoff="Subscriptions.",
    )
    core = bet.model_copy(update={"name": "Ads", "today": "core"})
    found = topics(BUSINESS.model_copy(update={"bets": [core, bet]}))
    [failure] = [t for t in found if "could fail" in t.name]
    assert "Frontier AI" in failure.detail and "Ads" not in failure.detail
    assert "Who competes with the company in Frontier AI?" in failure.questions
    assert not any("could fail" in t.name for t in topics(BUSINESS))


def test_a_number_copied_from_a_reference_may_stay_and_an_own_one_may_not():
    source = "Data Center was 89.7% of revenue; capital spending $135 to $145 billion."
    copied = "Over 89% of revenue, with spending of $135-$145 billion, 90% rounded."
    assert unprinted_numbers(copied, source) == []
    assert unprinted_numbers("Spending could reach $160 billion.", source) == ["$160"]
    assert unprinted_numbers("$34.9 billion", "$34.91 billion") == []
    assert unprinted_numbers("$18.5 billion", "leases 18,476 in millions") == []


async def test_the_answer_with_more_usable_chains_wins_not_the_shorter_one():
    first = {"chains": [_chain(size_against=["F9"])]}
    second = {
        "chains": [_chain(), _chain(size_against=["F8"]), _chain(size_against=["F7"])]
    }
    writer, _ = _writer(first, second)
    chains = await writer.chains(
        FRAME,
        topic="money owed",
        business=BUSINESS,
        figures="- F1: Twelve months: revenue $10.0 billion.",
        passages=["E1"],
        today=date(2026, 12, 17),
    )
    assert [c.id for c in chains] == ["C1"]


def test_an_id_with_its_text_around_it_is_read_as_the_id():
    claim = Claim(text="It earns.", refs=["F8 (cash $133 billion), F12", "F8", "E3"])
    assert claim.refs == ["F8", "F12", "E3"]


async def test_code_prints_the_business_and_a_bet_without_a_passage_is_dropped():
    bet = {
        "name": "Cloud",
        "what": {"text": "It rents out systems.", "refs": ["E1"]},
        "stake": [{"ref": "E1", "words": "We guarantee leases of customers"}],
        "expects": [],
        "today": "new",
        "line_refs": [],
        "payoff": "Customers pay rent on the systems.",
    }
    unbacked = {**bet, "name": "Robots", "stake": [{"ref": "F1", "words": ""}]}
    answer = {
        "business_model": {"text": "It sells systems.", "refs": ["F1"]},
        "earns_now": ["F1", "F9"],
        "strength": "solid",
        "strength_for": ["F1"],
        "strength_against": [],
        "bets": [bet, unbacked],
    }
    writer, model = _writer(answer, answer)
    view = await writer.business(FRAME, "- F1: Twelve months.", ["E1"])
    assert "F9 is not a figure shown here" in model.prompts[1]
    assert [b.name for b in view.bets] == ["Cloud"]
    assert view.bets[0].expects is None
    assert "customers that buy our systems.”" in view.bets[0].stake.text
    assert [c.text for c in view.earns_now] == [writer.book.text(["F1"])]
    assert view.strength_reasons[0].text.startswith("For: Twelve months")


def test_a_contradiction_without_the_words_that_contradict_is_an_inference():
    verdicts = ChecksDraft(
        verdicts=[
            StepVerdict(
                chain="C1",
                step=1,
                verdict="contradicted",
                quote="",
                reason="E1 does not say so.",
            )
        ],
        reviews=[],
    )
    [chain] = applied([_built()], verdicts, [], {"C1": "We guarantee leases."})
    assert len(chain.steps) == 2 and chain.steps[0].basis == "inferred"
