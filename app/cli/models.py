"""Choosing the local model of each feature."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from textual import on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.content import Content
from textual.screen import Screen
from textual.widgets import OptionList, Static
from textual.widgets.option_list import Option

from app.cli.logo import SMALL, Logo
from app.cli.theme import GRAY, LIGHT

Feature = Literal["snapshot", "sec"]
FEATURES: dict[Feature, str] = {"snapshot": "Snapshots", "sec": "Filings"}


@dataclass(frozen=True)
class LocalModel:
    name: str
    size_gb: float
    thinks: bool


def find_model(models: Sequence[LocalModel], name: str) -> LocalModel | None:
    """By name as Ollama accepts it, where ``:latest`` may be left out."""
    names = (name.lower(), f"{name.lower()}:latest")
    return next((model for model in models if model.name.lower() in names), None)


class ModelScreen(Screen[tuple[Feature, LocalModel] | None]):
    """First the feature, then its model; escape goes one step back."""

    BINDINGS = [Binding("escape", "back", show=False)]

    def __init__(
        self,
        models: Sequence[LocalModel],
        current: Mapping[Feature, str],
        feature: Feature | None = None,
    ) -> None:
        super().__init__()
        self._models = models
        self._current = current
        self._feature = feature
        self._can_go_back = feature is None

    def compose(self) -> ComposeResult:
        yield Logo(SMALL, classes="small")
        yield Static(id="model-title", classes="heading")
        yield OptionList(id="models", markup=False)
        yield Static(
            "↑ ↓ choose · enter confirm · esc back", id="model-keys", classes="quiet"
        )

    def on_mount(self) -> None:
        self._show()

    def _show(self) -> None:
        title = self.query_one("#model-title", Static)
        options = self.query_one("#models", OptionList)
        options.clear_options()
        if self._feature is None:
            title.update("Which model do you want to change?")
            options.add_options(
                Option(_line(name, 12, self._current[feature]), id=feature)
                for feature, name in FEATURES.items()
            )
            options.highlighted = 0
        else:
            title.update(f"Model for {FEATURES[self._feature].lower()}")
            current = self._current[self._feature]
            width = max(len(model.name) for model in self._models) + 3
            for model in self._models:
                chosen = " · in use" if model.name == current else ""
                detail = f"{model.size_gb:.1f} GB{chosen}"
                options.add_option(
                    Option(_line(model.name, width, detail), id=model.name)
                )
            names = [model.name for model in self._models]
            options.highlighted = names.index(current) if current in names else 0
        options.focus()

    @on(OptionList.OptionSelected)
    def _selected(self, event: OptionList.OptionSelected) -> None:
        if self._feature is None:
            self._feature = "snapshot" if event.option_id == "snapshot" else "sec"
            self._show()
        else:
            self.dismiss((self._feature, self._models[event.option_index]))

    def action_back(self) -> None:
        if self._feature is not None and self._can_go_back:
            self._feature = None
            self._show()
        else:
            self.dismiss(None)


def _line(name: str, width: int, detail: str) -> Content:
    return Content.assemble((name.ljust(width), LIGHT), (detail, GRAY))
