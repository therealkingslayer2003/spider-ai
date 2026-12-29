"""The chat screen: logo, conversation, input, and one running request at a time."""

import asyncio
import logging
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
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
    ChooseModel,
    Command,
    Control,
    InputError,
    Snapshot,
    matching,
    parse,
)
from app.cli.logo import BIG, SMALL, Logo
from app.cli.models import FEATURES, Feature, LocalModel, ModelScreen, find_model
from app.cli.research import Research
from app.cli.setup import Setup
from app.cli.theme import GRAY, LIGHT, SPIDER_THEME, WHITE
from app.cli.trust import TrustedFolders, TrustScreen
from app.core.exceptions import ServiceError
from app.core.progress import progress_listener

logger = logging.getLogger(__name__)
_SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"
_EXIT_WINDOW_SECONDS = 2.0


@dataclass(frozen=True)
class Session:
    """Where the chat was started and with which files and models."""

    env_file: Path
    folder: Path
    trusted: TrustedFolders
    snapshot_model: str
    filings_model: str


class Header(Vertical):
    """Stays above the chat: large on an empty chat, small once there is a talk."""

    def __init__(self, session: Session) -> None:
        super().__init__()
        self._session = session
        self.models: dict[Feature, str] = {
            "snapshot": session.snapshot_model,
            "sec": session.filings_model,
        }

    def show_model(self, feature: Feature, name: str) -> None:
        self.models[feature] = name
        for details in self.query(".details").results(Static):
            details.update(self._details())

    def compose(self) -> ComposeResult:
        with Horizontal(classes="big"):
            yield Logo(BIG, classes="big")
            with Vertical(classes="welcome"):
                yield Static("spider-ai", classes="name")
                yield Static("Local stock research")
                yield Static(
                    Content.assemble(
                        ("/snapshot NVDA", WHITE),
                        ("  stock overview\n", GRAY),
                        ("/sec NVDA", WHITE),
                        ("       filing Q&A", GRAY),
                    ),
                    classes="gap",
                )
                yield Static(self._details(), classes="details gap")
            with Vertical(id="about"):
                yield Static("What is spider-ai for?", classes="name")
                yield Static(
                    "Understanding a company before you decide about its stock."
                )
                yield Static(
                    "A snapshot explains the business, its peers, drivers, and risks. "
                    "Filing Q&A answers your questions from SEC reports and cites "
                    "its sources.",
                    classes="gap",
                )
                yield Static(
                    "The models run on your computer. No price predictions "
                    "or buying advice.",
                    classes="quiet gap",
                )
        with Horizontal(classes="small"):
            yield Logo(SMALL, classes="small")
            with Vertical(classes="welcome"):
                yield Static("spider-ai", classes="name")
                yield Static(self._details(), classes="details")

    def _details(self) -> Content:
        parts = []
        for feature, name in FEATURES.items():
            parts.append((name.ljust(11), GRAY))
            parts.append((f"{self.models[feature]}\n", LIGHT))
        return Content.assemble(*parts, (_short(self._session.folder), GRAY))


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


class SpiderApp(App[dict[str, str]]):
    """Returns the settings ``/setup`` saved, for a restart with them."""

    CSS_PATH = "app.tcss"
    TITLE = "spider-ai"
    ENABLE_COMMAND_PALETTE = False
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (80, "-wide"), (140, "-broad")]
    VERTICAL_BREAKPOINTS = [(0, "-short"), (24, "-tall")]
    BINDINGS = [Binding("ctrl+c", "interrupt", show=False, priority=True)]

    company: reactive[str | None] = reactive(None)

    def __init__(
        self, research: Research, session: Session, *, welcome: str | None = None
    ) -> None:
        super().__init__()
        # Before the stylesheet is read, which uses the theme's names.
        self.register_theme(SPIDER_THEME)
        self.theme = SPIDER_THEME.name
        self._research = research
        self._session = session
        self._welcome = welcome
        self._setup: Setup | None = None
        self._startup: asyncio.Task[None] | None = None
        self._request: Worker[None] | None = None
        self._history: list[str] = []
        self._history_position = 0
        self._exit_asked_at = float("-inf")

    def compose(self) -> ComposeResult:
        yield Header(self._session)
        yield VerticalScroll(id="chat", can_focus=False)
        yield CommandMenu(id="menu")
        with Horizontal(id="prompt"):
            yield Static("❯", id="prompt-mark")
            yield ChatInput(id="input", compact=True)
        with Horizontal(id="status"):
            yield Static(id="where", markup=False)
            yield Static("/ commands · esc stop · ctrl+c exit", id="keys")

    async def on_mount(self) -> None:
        self.query_one(CommandMenu).display = False
        self.query_one(ChatInput).focus()
        if self._session.trusted.trusts(self._session.folder):
            await self._open()
        else:
            self.push_screen(TrustScreen(self._session.folder), self._trust_answered)

    async def _trust_answered(self, trusted: bool | None) -> None:
        # Only a yes is saved: a saved no would lock the user out of the folder.
        if not trusted:
            self.exit()
            return
        try:
            self._session.trusted.add(self._session.folder)
        except OSError as exc:
            logger.warning("cli.trust_not_saved reason=%s", exc.strerror)
            self.notify("The answer could not be saved, so it will be asked again.")
        await self._open()

    async def _open(self) -> None:
        # The chat is usable at once; the first request waits for this if it must.
        self._startup = asyncio.create_task(self._research.start())
        if self._welcome:
            await self._add(blocks.note(self._welcome))

    async def on_unmount(self) -> None:
        if self._startup is not None:
            await asyncio.gather(self._startup, return_exceptions=True)
        await self._research.close()

    def watch_company(self) -> None:
        self._show_state()

    def _show_state(self) -> None:
        """Say below and inside the input what a typed line will be used for."""
        company = self.company
        if self._setup is not None and (item := self._setup.current) is not None:
            where = f"Setup {self._setup.progress} · enter keeps · esc cancels"
            placeholder = item.prompt
        elif company:
            where = f"Asking about {company} · SEC filings"
            placeholder = f"Ask about {company}'s filings"
        else:
            where, placeholder = "No company chosen", "Type / for commands"
        self.query_one("#where", Static).update(where)
        self.query_one("#keys").display = self._setup is None
        self.query_one(ChatInput).placeholder = placeholder

    # Input

    @on(Input.Changed, "#input")
    def _offer_commands(self, event: Input.Changed) -> None:
        self.query_one(CommandMenu).commands = (
            [] if self._setup is not None else matching(event.value)
        )

    @on(Input.Submitted, "#input")
    async def _submit(self, event: Input.Submitted) -> None:
        if self._setup is not None:
            await self._answer_setup(self._setup, event.value)
            return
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
        elif isinstance(action, ChooseModel):
            await self._choose_model(action, line)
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
            self.query_one(Header).remove_class("-talking")
        elif action.name == "setup":
            await self._start_setup(line)
        else:
            await self._add(blocks.question(line), blocks.help_block())

    # Models

    async def _choose_model(self, action: ChooseModel, line: str) -> None:
        try:
            models = await self._research.models()
        except ServiceError as exc:
            await self._add(blocks.question(line), blocks.failure(str(exc)))
            return
        if not models:
            await self._add(
                blocks.question(line),
                blocks.failure("Ollama has no local chat model. Install one first."),
            )
        elif action.feature is None or action.model is None:

            async def chosen(choice: tuple[Feature, LocalModel] | None) -> None:
                if choice is not None:
                    await self._use_model(*choice, line)

            current = self.query_one(Header).models
            self.push_screen(ModelScreen(models, current, action.feature), chosen)
        elif (model := find_model(models, action.model)) is not None:
            await self._use_model(action.feature, model, line)
        else:
            names = ", ".join(model.name for model in models)
            await self._add(
                blocks.question(line),
                blocks.failure(f"No local model {action.model}. Installed: {names}."),
            )

    async def _use_model(self, feature: Feature, model: LocalModel, line: str) -> None:
        assert self._startup is not None
        await asyncio.shield(self._startup)
        try:
            await self._research.use_model(feature, model)
        except OSError as exc:
            message = f"The .env file could not be written: {exc.strerror}."
            await self._add(blocks.question(line), blocks.failure(message))
            return
        self.query_one(Header).show_model(feature, model.name)
        message = f"{FEATURES[feature]} now use {model.name}, also after a restart."
        await self._add(blocks.question(line), blocks.note(message))

    # Setup

    async def _start_setup(self, line: str) -> None:
        self._setup = Setup(self._session.env_file)
        await self._add(
            blocks.question(line),
            blocks.note(
                "Your keys are saved only in the .env file on this computer. They are "
                "not shown in the chat or sent to the language model."
            ),
        )
        await self._ask_setup(self._setup)

    async def _ask_setup(self, setup: Setup) -> None:
        item = setup.current
        assert item is not None
        self.query_one(ChatInput).password = item.secret
        self._show_state()
        await self._add(
            blocks.setup_block(item, setup.progress, is_set=setup.is_set(item))
        )

    async def _answer_setup(self, setup: Setup, value: str) -> None:
        # Not _remember: a key must not come back with the arrow keys.
        self.query_one(ChatInput).value = ""
        if problem := setup.answer(value):
            await self._add(blocks.failure(problem), scroll=False)
        elif setup.current is not None:
            await self._ask_setup(setup)
        else:
            await self._finish_setup(setup)

    async def _finish_setup(self, setup: Setup) -> None:
        self._leave_setup()
        try:
            saved = setup.save()
        except OSError as exc:
            # Only the reason: the message must never carry a value.
            logger.error("cli.setup_save_failed reason=%s", exc.strerror)
            await self._add(
                blocks.failure(f"The .env file could not be written: {exc.strerror}."),
                scroll=False,
            )
            return
        if saved:
            self.exit(saved)
        else:
            await self._add(blocks.note("Nothing changed."), scroll=False)

    def _leave_setup(self) -> None:
        self._setup = None
        field = self.query_one(ChatInput)
        field.value = ""
        field.password = False
        self._show_state()

    async def _cancel_setup(self) -> None:
        self._leave_setup()
        await self._add(blocks.note("Setup cancelled. Nothing changed."), scroll=False)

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
        self.query_one(Header).add_class("-talking")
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
        if self._setup is not None:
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

    async def action_stop(self) -> None:
        if self._setup is not None:
            await self._cancel_setup()
        elif self._request is not None:
            self._request.cancel()
        else:
            self.query_one(ChatInput).value = ""

    def action_scroll_chat(self, direction: int) -> None:
        chat = self.query_one("#chat", VerticalScroll)
        if direction < 0:
            chat.scroll_page_up(animate=False)
        else:
            chat.scroll_page_down(animate=False)

    async def action_interrupt(self) -> None:
        """Copy a selection, else stop, else clear the line, else exit on the second."""
        if isinstance(self.screen, TrustScreen):
            self.exit()
            return
        if isinstance(self.screen, ModelScreen):
            self.screen.dismiss(None)
            return
        field = self.query_one(ChatInput)
        if selected := self.screen.get_selected_text():
            self.copy_to_clipboard(selected)
            self.screen.clear_selection()
            self.notify("Copied.")
        elif self._request is not None:
            self._request.cancel()
        elif field.value:
            field.value = ""
        elif self._setup is not None:
            await self._cancel_setup()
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


def _short(folder: Path) -> str:
    home = Path.home()
    if folder == home:
        return "~"
    return f"~/{folder.relative_to(home)}" if home in folder.parents else str(folder)


def _duration(seconds: float) -> str:
    minutes, rest = divmod(int(seconds), 60)
    return f"{minutes}m {rest:02d}s" if minutes else f"{rest}s"
