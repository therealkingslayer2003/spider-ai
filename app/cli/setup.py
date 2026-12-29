"""The keys ``/setup`` asks for, and how they get into ``.env``.

Values are kept in memory until the last question and then written together, so a
cancelled setup changes nothing. They are never logged or shown in the chat.
"""

import re
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values, set_key

_OWNER_ONLY = 0o600
_EMAIL = re.compile(r"\S+@\S+\.\S+")


def _check_contact(value: str) -> str | None:
    if _EMAIL.search(value) and len(value.split()) >= 2:
        return None
    return "The SEC wants a name and an email address, such as Jane Doe jane@mail.com."


def _check_key(value: str) -> str | None:
    if len(value) >= 8 and value.isascii() and not re.search(r"\s", value):
        return None
    return "That does not look like a key: it is too short or has spaces in it."


@dataclass(frozen=True)
class SetupField:
    variable: str
    title: str
    purpose: str
    prompt: str
    check: Callable[[str], str | None]
    secret: bool = True
    # Switches without which the key would have no effect.
    also_set: Mapping[str, str] = field(default_factory=dict)


FIELDS = (
    SetupField(
        "SEC_USER_AGENT",
        "SEC contact",
        "Needed for /sec. Not a key: the SEC asks every program to say who is calling. "
        "Your name and email go to the SEC with each request.",
        "Your name and email",
        _check_contact,
        secret=False,
    ),
    SetupField(
        "FMP_API_KEY",
        "Financial Modeling Prep key",
        "Optional. Adds peers to snapshots and a backup source for company profiles. "
        "Get one at financialmodelingprep.com.",
        "Paste the key (hidden)",
        _check_key,
        also_set={"FMP_ENABLED": "true"},
    ),
    SetupField(
        "LANGSMITH_API_KEY",
        "LangSmith key",
        "Optional, for developers. It turns tracing on, which sends your questions, "
        "the prompts and the answers to LangSmith. Get one at smith.langchain.com.",
        "Paste the key (hidden)",
        _check_key,
        also_set={"LANGSMITH_TRACING": "true"},
    ),
)


class Setup:
    """One run through the fields; ``None`` as current field means it is finished."""

    def __init__(self, env_file: Path) -> None:
        self._env_file = env_file
        self._saved = dotenv_values(self._env_file) if self._env_file.exists() else {}
        self._position = 0
        self._answers: dict[str, str] = {}
        self.changed: list[str] = []

    @property
    def current(self) -> SetupField | None:
        return FIELDS[self._position] if self._position < len(FIELDS) else None

    @property
    def progress(self) -> str:
        return f"{self._position + 1} of {len(FIELDS)}"

    def is_set(self, item: SetupField) -> bool:
        value = (self._saved.get(item.variable) or "").strip()
        return bool(value) and not value.startswith("your_")

    def answer(self, value: str) -> str | None:
        """Take a value, or keep the saved one when empty. Returns what is wrong."""
        item = self.current
        assert item is not None
        value = value.strip()
        if value:
            if value.startswith("/"):
                return "Finish the setup first, or press esc to cancel it."
            if problem := item.check(value):
                return problem
            self._answers |= {item.variable: value, **item.also_set}
            self.changed.append(item.title)
        self._position += 1
        return None

    def save(self) -> dict[str, str]:
        """Write the new values, keep every other line, and return what was written."""
        if not self._answers:
            return {}
        save_env(self._env_file, self._answers)
        return dict(self._answers)


def save_env(path: Path, values: Mapping[str, str]) -> None:
    """Set these variables and keep every other line; only the user can read it."""
    # Through a link, so that writing does not replace the link with a file.
    path = path.resolve()
    if not path.exists():
        path.touch(mode=_OWNER_ONLY)
        example = path.with_name(".env.example")
        if example.exists():
            shutil.copyfile(example, path)
    path.chmod(_OWNER_ONLY)
    for variable, value in values.items():
        set_key(path, variable, value, quote_mode="auto")
    path.chmod(_OWNER_ONLY)
