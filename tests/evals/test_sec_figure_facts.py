from app.workflows.sec_analyst.figure_reader import has_figures
from evals.sec_analyst.figures import LabelledFact, load_facts, summary


def test_every_labelled_fact_can_be_checked() -> None:
    facts = load_facts()
    assert len({fact.fact for fact in facts}) == len(facts)
    assert all(has_figures(fact.fact) and fact.passages for fact in facts)
    assert all(fact.origin == "answer" for fact in facts if fact.right)
    assert sum(not fact.right for fact in facts) >= 30


def test_summary_counts_catches_and_false_alarms_apart() -> None:
    def fact(right: bool, origin: str) -> LabelledFact:
        return LabelledFact(
            case_id="a", fact="5%", right=right, origin=origin, passages=["5%"]
        )

    facts = [fact(False, "answer"), fact(False, "changed"), fact(True, "answer")]
    assert summary(facts, [True, False, False]) == {
        "caught, really written": "1 of 1",
        "caught, changed by hand": "0 of 1",
        "false alarms": "0 of 1",
    }
