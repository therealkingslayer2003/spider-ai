from pathlib import Path

import httpx
import pytest
from dotenv import dotenv_values

from app.cli.app import Header
from app.cli.models import LocalModel, ModelScreen, find_model
from app.cli.research import LocalResearch
from app.composition import sec_analyst as sec_analyst_setup
from app.composition import shared as shared_setup
from app.composition import snapshot as snapshot_setup
from app.composition import terminal as terminal_setup
from app.core.config import Settings, get_settings
from app.core.exceptions import ServiceError
from tests.cli.samples import MODELS, FakeResearch
from tests.cli.test_app import _chat, _send, _shown
from tests.cli.test_research import _ollama


async def test_menu_changes_one_feature_and_the_header() -> None:
    research = FakeResearch()
    async with _chat(research) as (app, pilot):
        await _send(app, pilot, "/model")
        assert isinstance(app.screen, ModelScreen)
        # Filings, then the model below the one in use, which is preselected.
        await pilot.press("down", "enter", "down", "enter")
        await pilot.pause(0.1)
        assert research.calls == [("model", "sec", "plain:latest")]
        assert app.query_one(Header).models == {
            "snapshot": "snapshot:14b",
            "sec": "plain:latest",
        }
        details = app.query("Header .details")
        assert all("plain:latest" in str(item.render()) for item in details)
        assert "Filings now use plain:latest" in _shown(app)
        await pilot.press("h", "i")
        assert app.query_one("#input").value == "hi"


async def test_escape_goes_back_and_then_out_without_a_change() -> None:
    research = FakeResearch()
    async with _chat(research) as (app, pilot):
        await _send(app, pilot, "/model")
        await pilot.press("enter", "escape")
        assert isinstance(app.screen, ModelScreen)
        await pilot.press("escape")
        await pilot.pause()
        assert not isinstance(app.screen, ModelScreen)
        await _send(app, pilot, "/model sec")
        await pilot.press("ctrl+c")
        await pilot.pause()
        assert not isinstance(app.screen, ModelScreen) and app.is_running
    assert research.calls == []


async def test_a_typed_model_is_used_at_once_or_the_installed_ones_are_named() -> None:
    research = FakeResearch()
    async with _chat(research) as (app, pilot):
        await _send(app, pilot, "/model snapshot plain")
        await _send(app, pilot, "/model sec missing:7b")
        assert "No local model missing:7b. Installed: filings:20b" in _shown(app)
    assert research.calls == [("model", "snapshot", "plain:latest")]


async def test_stopped_ollama_is_explained_in_the_chat() -> None:
    async with _chat(FakeResearch(error=ServiceError("Start Ollama"))) as (app, pilot):
        await _send(app, pilot, "/model")
        assert "Start Ollama" in _shown(app)


def test_latest_may_be_left_out() -> None:
    assert find_model(MODELS, "Plain") == MODELS[1]
    assert find_model(MODELS, "filings") is None


async def test_only_local_chat_models_are_offered(monkeypatch) -> None:
    def model(name: str, *capabilities: str, **extra: str) -> dict:
        return {"name": name, "size": 2e9, "capabilities": capabilities, **extra}

    tags = [
        model("thinker:8b", "completion", "thinking"),
        model("embedder", "embedding"),
        model("big-cloud", "completion", remote_host="https://ollama.com"),
        model("plain:1b", "completion"),
    ]
    _ollama(monkeypatch, lambda _: httpx.Response(200, json={"models": tags}))
    assert await LocalResearch(Path("unused")).models() == [
        LocalModel("plain:1b", 2.0, thinks=False),
        LocalModel("thinker:8b", 2.0, thinks=True),
    ]


@pytest.fixture
def clean_settings(monkeypatch):
    # setenv first, so that monkeypatch restores what use_model writes.
    for name in (
        "ASSET_SNAPSHOT_MODEL",
        "ASSET_SNAPSHOT_REASONING",
        "SEC_ANALYST_ANSWER_MODEL",
        "SEC_ANALYST_ANSWER_REASONING",
        "SEC_ANALYST_CHECK_FIGURES_REASONING",
    ):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("SEC_ANALYST_ANSWER_MODEL", "old:1b")
    monkeypatch.setenv("OLLAMA_CHAT_MODEL", "shared:14b")
    monkeypatch.setenv("OLLAMA_CHAT_REASONING", "true")
    terminal_setup.reload_models()
    yield
    monkeypatch.undo()
    terminal_setup.reload_models()


async def test_models_are_separate_saved_and_used_without_a_restart(
    tmp_path, clean_settings
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("OLLAMA_CHAT_MODEL=shared:14b\n")
    research = LocalResearch(env_file)
    research._dependencies = terminal_setup
    assert snapshot_setup.get_snapshot_llm_client()._llm.model == "shared:14b"

    await research.use_model("snapshot", LocalModel("plain:1b", 1, thinks=False))
    snapshot = snapshot_setup.get_snapshot_llm_client()._llm
    assert (snapshot.model, snapshot.reasoning) == ("plain:1b", False)
    assert get_settings().sec_analyst_answer_model == "old:1b"

    await research.use_model("sec", LocalModel("thinker:8b", 1, thinks=True))
    answer = sec_analyst_setup.get_sec_answer_writer()._llm._llm
    assert (answer.model, answer.reasoning) == ("thinker:8b", True)
    assert shared_setup.get_ollama_client()._llm.model == "shared:14b"
    # The second reading of figures runs on the same model, which knows no levels.
    reader = sec_analyst_setup.get_sec_answer_writer()._figures._llm._llm
    assert (reader.model, reader.reasoning) == ("thinker:8b", False)
    await research.use_model("sec", LocalModel("gpt-oss:20b", 1, thinks=True))
    reader = sec_analyst_setup.get_sec_answer_writer()._figures._llm._llm
    assert (reader.model, reader.reasoning) == ("gpt-oss:20b", "low")

    saved = dotenv_values(env_file)
    assert saved["OLLAMA_CHAT_MODEL"] == "shared:14b"
    assert saved["ASSET_SNAPSHOT_MODEL"] == "plain:1b"
    assert saved["SEC_ANALYST_ANSWER_MODEL"] == "gpt-oss:20b"


def test_snapshots_follow_the_chat_model_without_their_own() -> None:
    settings = Settings(
        _env_file=None, ollama_chat_model="a:1b", asset_snapshot_model=" "
    )
    assert settings.snapshot_model == "a:1b"
