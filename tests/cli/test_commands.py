import pytest

from app.cli.commands import (
    Ask,
    ChooseCompany,
    Control,
    InputError,
    Snapshot,
    matching,
    parse,
)


@pytest.mark.parametrize(
    ("line", "company", "action"),
    [
        ("/snapshot NVDA", None, Snapshot("NVDA")),
        ("  /SNAPSHOT  visa ", None, Snapshot("visa")),
        ("/sec nvda", None, ChooseCompany("NVDA")),
        ("/sec brk.b Why did it fall?", "NVDA", Ask("Why did it fall?", "BRK.B")),
        ("Why did margins fall?", "NVDA", Ask("Why did margins fall?", "NVDA")),
        ("/help", None, Control("help")),
    ],
)
def test_a_line_becomes_an_action(line, company, action) -> None:
    assert parse(line, company) == action


@pytest.mark.parametrize(
    ("line", "part"),
    [
        ("Why did margins fall?", "Choose a company"),
        ("/snapshot", "/snapshot TICKER"),
        ("/sec", "/sec TICKER"),
        ("/sec $$$ why?", "US ticker"),
        ("/thesis NVDA", "no /thesis"),
    ],
)
def test_a_line_that_cannot_run_says_why(line: str, part: str) -> None:
    with pytest.raises(InputError, match=part.replace("$", r"\$")):
        parse(line, None)


def test_commands_are_offered_only_while_the_name_is_typed() -> None:
    assert [command.name for command in matching("/s")] == ["snapshot", "sec", "setup"]
    assert len(matching("/")) == 6
    assert matching("/sec NVDA") == matching("sec") == []
