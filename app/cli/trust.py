"""The folders the user trusts, and the question asked in a new one."""

import json
import logging
from pathlib import Path

from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Vertical
from textual.content import Content
from textual.reactive import reactive
from textual.screen import Screen
from textual.widgets import Static

from app.cli.logo import SMALL, Logo
from app.cli.theme import GRAY, LIGHT, WHITE

logger = logging.getLogger(__name__)


class TrustedFolders:
    """Kept in the user's home, so the answer outlives a project folder."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def trusts(self, folder: Path) -> bool:
        """True for a trusted folder and everything inside it."""
        folder = folder.resolve()
        trusted = self._read()
        return any(str(place) in trusted for place in (folder, *folder.parents))

    def add(self, folder: Path) -> None:
        folders = sorted({*self._read(), str(folder.resolve())})
        self._path.parent.mkdir(parents=True, exist_ok=True)
        # Written beside and then moved, so a crash cannot leave half a file.
        draft = self._path.with_suffix(".tmp")
        draft.write_text(json.dumps(folders, indent=2) + "\n", encoding="utf-8")
        draft.replace(self._path)

    def _read(self) -> set[str]:
        try:
            saved = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return set()
        except (OSError, ValueError):
            # Unreadable means not trusted: the user is asked again.
            logger.warning("cli.trust_file_unreadable path=%s", self._path)
            return set()
        return {item for item in saved if isinstance(item, str)}


class TrustScreen(Screen[bool]):
    """Returns whether the user trusts the folder."""

    BINDINGS = [
        Binding("up,down,tab", "move", show=False),
        Binding("enter", "choose", show=False),
        Binding("1,y", "answer(True)", show=False),
        Binding("2,n,escape", "answer(False)", show=False),
    ]
    _CHOICES = ("Yes, I trust this folder", "No, exit")

    chosen: reactive[int] = reactive(0)

    def __init__(self, folder: Path) -> None:
        super().__init__()
        self._folder = folder

    def compose(self) -> ComposeResult:
        yield Logo(SMALL, classes="small")
        with Vertical(id="trust"):
            yield Static("Do you trust this folder?", classes="heading")
            yield Static(str(self._folder), markup=False)
            yield Static(
                "spider-ai does not read files here yet. Later features that do will "
                "rely on this answer. A yes is remembered, for subfolders too.",
                classes="quiet gap",
            )
            yield Static(id="choices", classes="gap")
            yield Static("↑ ↓ choose · enter confirm · esc exit", classes="quiet gap")

    def watch_chosen(self, chosen: int) -> None:
        lines = [
            Content.assemble(
                ("❯ " if number == chosen else "  ", WHITE),
                (f"{number + 1}. ", GRAY),
                (choice, WHITE if number == chosen else LIGHT),
            )
            for number, choice in enumerate(self._CHOICES)
        ]
        self.query_one("#choices", Static).update(Content("\n").join(lines))

    def action_move(self) -> None:
        self.chosen = 1 - self.chosen

    def action_choose(self) -> None:
        self.dismiss(self.chosen == 0)

    def action_answer(self, trusted: bool) -> None:
        self.dismiss(trusted)
