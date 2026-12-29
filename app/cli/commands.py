"""What the user can type. A new feature starts with a new entry here."""

import re
from dataclasses import dataclass
from typing import Literal

from app.cli.models import FEATURES, Feature

CommandName = Literal["snapshot", "sec", "model", "setup", "help", "clear", "exit"]


@dataclass(frozen=True)
class Command:
    name: CommandName
    arguments: str
    summary: str

    @property
    def usage(self) -> str:
        return f"/{self.name} {self.arguments}".rstrip()


COMMANDS = (
    Command("snapshot", "TICKER", "Business, peers, drivers and risks of a stock"),
    Command("sec", "TICKER [question]", "Ask about a company's SEC filings"),
    Command("model", "", "Choose the models for snapshots and filings"),
    Command("setup", "", "Add your API keys"),
    Command("help", "", "Show what you can do"),
    Command("clear", "", "Clear the chat"),
    Command("exit", "", "Leave"),
)

_BY_NAME = {command.name: command for command in COMMANDS}
_TICKER = re.compile(r"[A-Za-z][A-Za-z0-9.\-]{0,9}")


class InputError(ValueError):
    """What to tell the user about a line that cannot be run."""


@dataclass(frozen=True)
class Snapshot:
    asset: str


@dataclass(frozen=True)
class ChooseCompany:
    ticker: str


@dataclass(frozen=True)
class Ask:
    question: str
    ticker: str


@dataclass(frozen=True)
class ChooseModel:
    """What is None is asked for."""

    feature: Feature | None = None
    model: str | None = None


@dataclass(frozen=True)
class Control:
    name: Literal["setup", "help", "clear", "exit"]


Action = Snapshot | ChooseCompany | ChooseModel | Ask | Control


def parse(line: str, company: str | None) -> Action:
    """The action a line asks for; plain text is a question about ``company``."""
    line = line.strip()
    if not line.startswith("/"):
        if company is None:
            raise InputError(
                "Choose a company first: /sec NVDA to ask about its filings, "
                "or /snapshot NVDA for an overview."
            )
        return Ask(line, company)

    word, _, rest = line[1:].partition(" ")
    rest = rest.strip()
    command = _BY_NAME.get(word.lower())  # type: ignore[call-overload]
    if command is None:
        raise InputError(f"There is no /{word}. Type / to see the commands.")
    if command.name == "snapshot":
        if not rest:
            raise InputError(f"Add a stock: {command.usage}")
        return Snapshot(rest)
    if command.name == "sec":
        ticker, _, question = rest.partition(" ")
        if not _TICKER.fullmatch(ticker):
            raise InputError(f"Add a US ticker: {command.usage}")
        ticker = ticker.upper()
        question = question.strip()
        return Ask(question, ticker) if question else ChooseCompany(ticker)
    if command.name == "model":
        name, _, model = rest.lower().partition(" ")
        feature = next((feature for feature in FEATURES if feature == name), None)
        if name and feature is None:
            raise InputError("Say which one: /model snapshot or /model sec.")
        return ChooseModel(feature, model.strip() or None)
    return Control(command.name)


def matching(text: str) -> list[Command]:
    """Commands to offer while the user is still typing a command name."""
    if not text.startswith("/") or " " in text:
        return []
    return [
        command for command in COMMANDS if command.name.startswith(text[1:].lower())
    ]
