"""The chat screen: logo, conversation, input, and one running request at a time."""

import asyncio
import logging
import shutil
import subprocess
from time import monotonic

from textual import on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.reactive import reactive
from textual.widgets import Input, Static
from textual.worker import Worker

from app.cli import blocks
from app.cli.commands import (
    Ask,
    ChooseCompany,
    Command,
    Control,
    InputError,
    Snapshot,
    matching,
    parse,
)
from app.cli.logo import logo
from app.cli.research import Research
from app.cli.theme import GRAY, LIGHT, SPIDER_THEME, WHITE
from app.core.exceptions import ServiceError
from app.core.progress import progress_listener

logger = logging.getLogger(__name__)
_SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
_EXIT_WINDOW_SECONDS = 2.0


class Header(Horizontal):
    def compose(self) -> ComposeResult:
        yield Static(logo(), id="logo")
        with Vertical(id="welcome"):
            yield Static("spider-ai", classes="title")
            yield Static("Local stock research")
            yield Static(
                Content.assemble(
                    ("/snapshot NVDA", WHITE),
                    ("  stock overview\n", GRAY),
                    ("/sec NVDA", WHITE),
                    ("       filing questions", GRAY),
                ),
                classes="gap",
            )


class Working(Static):
    """The steps of the running request, with the time each one took."""

    def __init__(self) -> None:
        super().__init__(markup=False)
        self._started = monotonic()
        self._steps: list[tuple[str, float]] = []

    def on_mount(self) -> None:
        self.set_interval(0.1, self._draw)
        self._draw()

    def step(self, name: str) -> None:
        self._steps.append((name, monotonic()))
        self._draw()

    def _draw(self) -> None:
        now = monotonic()
        parts: list[tuple[str, str]] = []
        for (name, began), (_, ended) in zip(self._steps, self._steps[1:]):
            parts.append((f"✓ {name}  {_duration(ended - began)}\n", GRAY))
        name = self._steps[-1][0] if self._steps else "Starting"
        frame = _SPINNER[int(now * 10) % len(_SPINNER)]
        parts.append((f"{frame} {name}", WHITE))
        parts.append((f"  {_duration(now - self._started)} · esc to stop", GRAY))
        self.update(Content.assemble(*parts))


class CommandMenu(Static):
    """The commands that match what is typed after a slash."""

    commands: reactive[list[Command]] = reactive([])
    index: reactive[int] = reactive(0)

    def watch_commands(self, commands: list[Command]) -> None:
        self.index = 0
        self.display = bool(commands)

    def move(self, step: int) -> None:
        self.index = (self.index + step) % len(self.commands)

    @property
    def selected(self) -> Command | None:
        return self.commands[self.index] if self.commands else None

    def render(self) -> Content:
        width = max((len(command.usage) for command in self.commands), default=0) + 3
        lines = []
        for position, command in enumerate(self.commands):
            chosen = position == self.index
            lines.append(
                Content.assemble(
                    ("❯ " if chosen else "  ", WHITE),
                    (command.usage.ljust(width), WHITE if chosen else LIGHT),
                    (command.summary, LIGHT if chosen else GRAY),
                )
            )
        return Content("\n").join(lines)


class ChatInput(Input):
    BINDINGS = [
        Binding("up", "app.up", show=False),
        Binding("down", "app.down", show=False),
        Binding("tab", "app.complete", show=False),
        Binding("escape", "app.stop", show=False),
        Binding("pageup", "app.scroll_chat(-1)", show=False),
        Binding("pagedown", "app.scroll_chat(1)", show=False),
    ]


class SpiderApp(App[None]):
    CSS_PATH = "app.tcss"
    TITLE = "spider-ai"
    ENABLE_COMMAND_PALETTE = False
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (80, "-wide")]
    BINDINGS = [Binding("ctrl+c", "interrupt", show=False, priority=True)]

    company: reactive[str | None] = reactive(None)

    def __init__(self, research: Research) -> None:
        super().__init__()
        # Before the stylesheet is read, which uses the theme's names.
        self.register_theme(SPIDER_THEME)
        self.theme = SPIDER_THEME.name
        self._research = research
        self._startup: asyncio.Task[None] | None = None
        self._request: Worker[None] | None = None
        self._history: list[str] = []
        self._history_position = 0
        self._exit_asked_at = float("-inf")

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="chat", can_focus=False):
            yield Header()
        yield CommandMenu(id="menu")
        with Horizontal(id="prompt"):
            yield Static("❯", id="prompt-mark")
            yield ChatInput(id="input", compact=True)
        with Horizontal(id="status"):
            yield Static(id="where", markup=False)
            yield Static("/ commands · esc stop · ctrl+c exit", id="keys")

    def on_mount(self) -> None:
        self.query_one(CommandMenu).display = False
        self.query_one(ChatInput).focus()
        # The chat is usable at once; the first request waits for this if it must.
        self._startup = asyncio.create_task(self._research.start())

    async def on_unmount(self) -> None:
        if self._startup is not None:
            await asyncio.gather(self._startup, return_exceptions=True)
        await self._research.close()

    def watch_company(self, company: str | None) -> None:
        if company:
            where = f"Asking about {company} · SEC filings"
            placeholder = f"Ask about {company}'s filings"
        else:
            where, placeholder = "No company chosen", "Type / for commands"
        self.query_one("#where", Static).update(where)
        self.query_one(ChatInput).placeholder = placeholder

    # Input

    @on(Input.Changed, "#input")
    def _offer_commands(self, event: Input.Changed) -> None:
        self.query_one(CommandMenu).commands = matching(event.value)

    @on(Input.Submitted, "#input")
    async def _submit(self, event: Input.Submitted) -> None:
        line = event.value.strip()
        if not line:
            return
        command = self.query_one(CommandMenu).selected
        if command is not None:
            if command.arguments:
                self.action_complete()
                return
            line = f"/{command.name}"
        try:
            action = parse(line, self.company)
        except InputError as exc:
            self._remember(line)
            await self._add(blocks.question(line), blocks.note(str(exc)))
            return
        if isinstance(action, Control) and action.name == "exit":
            self.exit()
            return
        if self._request is not None:
            # The typed line stays, ready to send when the answer is there.
            self.notify("Wait for the running answer, or press esc to stop it.")
            return

        self._remember(line)
        if isinstance(action, Control):
            await self._control(action, line)
        elif isinstance(action, ChooseCompany):
            self.company = action.ticker
            await self._add(
                blocks.question(line),
                blocks.note(
                    f"Ask anything about {action.ticker}'s SEC filings. The first "
                    "question downloads and indexes them, which can take minutes."
                ),
            )
        else:
            if isinstance(action, Ask):
                self.company = action.ticker
            self._request = self.run_worker(
                self._run(action, line), exit_on_error=False
            )

    def _remember(self, line: str) -> None:
        if not self._history or self._history[-1] != line:
            self._history.append(line)
        self._history_position = len(self._history)
        self.query_one(ChatInput).value = ""

    async def _control(self, action: Control, line: str) -> None:
        if action.name == "clear":
            await self.query_one("#chat").query(blocks.Block).remove()
        else:
            await self._add(blocks.question(line), blocks.help_block())

    # One request

    async def _run(self, action: Snapshot | Ask, line: str) -> None:
        working = Working()
        await self._add(blocks.question(line), working)
        try:
            with progress_listener(working.step):
                result = await self._result(action)
        except asyncio.CancelledError:
            result = blocks.note("Stopped.")
        except ServiceError as exc:
            result = blocks.failure(str(exc))
        except Exception:
            logger.exception("cli.request_failed")
            result = blocks.failure(
                "Something went wrong. The details are in the log file."
            )
        finally:
            self._request = None
        await working.remove()
        await self._add(result, scroll=False)

    async def _result(self, action: Snapshot | Ask) -> blocks.Block:
        assert self._startup is not None
        # Shielded: stopping one request must not stop the start of the app.
        await asyncio.shield(self._startup)
        if isinstance(action, Snapshot):
            snapshot = await self._research.snapshot(action.asset)
            self.company = snapshot.asset
            return blocks.snapshot_block(snapshot)
        answer = await self._research.ask(action.question, action.ticker)
        if answer is None:
            self.company = None
            return blocks.failure(
                f"The SEC lists no company under {action.ticker}. "
                "Only companies that file with the SEC can be asked about."
            )
        return blocks.answer_block(answer)

    async def _add(self, *entries: Static | blocks.Block, scroll: bool = True) -> None:
        """Add to the chat; a new question goes to the top, its answer below it."""
        chat = self.query_one("#chat", VerticalScroll)
        await chat.mount(*entries)
        if scroll:
            self._latest = entries[0]
        self.call_after_refresh(
            chat.scroll_to_widget, self._latest, top=True, animate=False
        )

    # Keys

    def action_up(self) -> None:
        self._move(-1)

    def action_down(self) -> None:
        self._move(1)

    def _move(self, step: int) -> None:
        menu = self.query_one(CommandMenu)
        if menu.commands:
            menu.move(step)
            return
        position = self._history_position + step
        if not 0 <= position <= len(self._history):
            return
        self._history_position = position
        field = self.query_one(ChatInput)
        field.value = self._history[position] if position < len(self._history) else ""
        field.cursor_position = len(field.value)

    def action_complete(self) -> None:
        command = self.query_one(CommandMenu).selected
        if command is not None:
            field = self.query_one(ChatInput)
            field.value = f"/{command.name}{' ' if command.arguments else ''}"
            field.cursor_position = len(field.value)

    def action_stop(self) -> None:
        if self._request is not None:
            self._request.cancel()
        else:
            self.query_one(ChatInput).value = ""

    def action_scroll_chat(self, direction: int) -> None:
        chat = self.query_one("#chat", VerticalScroll)
        if direction < 0:
            chat.scroll_page_up(animate=False)
        else:
            chat.scroll_page_down(animate=False)

    def action_interrupt(self) -> None:
        """Copy a selection, else stop, else clear the line, else exit on the second."""
        field = self.query_one(ChatInput)
        if selected := self.screen.get_selected_text():
            self.copy_to_clipboard(selected)
            self.screen.clear_selection()
            self.notify("Copied.")
        elif self._request is not None:
            self._request.cancel()
        elif field.value:
            field.value = ""
        elif monotonic() - self._exit_asked_at < _EXIT_WINDOW_SECONDS:
            self.exit()
        else:
            self._exit_asked_at = monotonic()
            self.notify("Press ctrl+c again to exit.", timeout=_EXIT_WINDOW_SECONDS)

    def copy_to_clipboard(self, text: str) -> None:
        super().copy_to_clipboard(text)
        # The macOS Terminal ignores the escape code that other terminals copy with.
        if pbcopy := shutil.which("pbcopy"):
            subprocess.run([pbcopy], input=text.encode(), check=False)


def _duration(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes}m {rest:02d}s" if minutes else f"{rest}s"
