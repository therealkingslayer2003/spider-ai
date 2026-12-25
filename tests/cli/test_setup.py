import logging
import os
import stat
import sys
from pathlib import Path

import pytest
from dotenv import dotenv_values
from textual.widgets import Input

from app.cli import __main__ as start
from app.cli.blocks import Block
from app.cli.setup import Setup
from tests.cli.samples import FakeResearch
from tests.cli.test_app import _chat, _send, _shown

CONTACT = "Jane Doe jane@mail.com"
KEY = "not-a-real-key-123"


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / ".env"
    path.write_text("# Mine\nOLLAMA_CHAT_MODEL=qwen3:14b\nFMP_API_KEY=old-key-value\n")
    path.chmod(0o644)
    return path


async def test_setup_saves_the_keys_and_leaves_to_restart(env_file, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    async with _chat(FakeResearch(), env_file=env_file) as (app, pilot):
        field = app.query_one(Input)
        await _send(app, pilot, "/setup")
        assert "SEC contact  1 of 3 · not set" in _shown(app)
        assert not field.password
        await _send(app, pilot, CONTACT)
        assert "already set, enter keeps it" in _shown(app)
        assert field.password

        field.value = KEY
        await pilot.pause()
        assert KEY not in app.export_screenshot()
        await pilot.press("enter")
        await pilot.pause(0.1)
        await pilot.press("up")
        assert field.value == ""
        assert KEY not in _shown(app)
        assert KEY not in app._history
        await _send(app, pilot, "")

    assert app.return_value == {
        "SEC_USER_AGENT": CONTACT,
        "FMP_API_KEY": KEY,
        "FMP_ENABLED": "true",
    }
    text = env_file.read_text()
    assert text.startswith("# Mine\nOLLAMA_CHAT_MODEL=qwen3:14b\n")
    saved = dotenv_values(env_file)
    assert (saved["FMP_API_KEY"], saved["SEC_USER_AGENT"]) == (KEY, CONTACT)
    assert "LANGSMITH_API_KEY" not in saved
    assert stat.S_IMODE(env_file.stat().st_mode) == 0o600
    assert KEY not in caplog.text


@pytest.mark.parametrize("key", ["escape", "ctrl+c"])
async def test_cancelled_setup_changes_nothing(env_file, key) -> None:
    before = env_file.read_text()
    async with _chat(FakeResearch(), env_file=env_file) as (app, pilot):
        await _send(app, pilot, "/setup")
        await _send(app, pilot, CONTACT)
        await pilot.press(key)
        await pilot.pause()
        assert "Setup cancelled" in _shown(app)
        assert not app.query_one(Input).password
        await _send(app, pilot, "/help")
        assert "/sec TICKER" in _shown(app)
    assert env_file.read_text() == before


async def test_keeping_everything_does_not_restart(env_file) -> None:
    before = env_file.read_text()
    async with _chat(FakeResearch(), env_file=env_file) as (app, pilot):
        await _send(app, pilot, "/setup")
        for _ in range(3):
            await pilot.press("enter")
            await pilot.pause(0.05)
        assert "Nothing changed." in _shown(app)
        assert app.is_running and app.return_value is None
    assert env_file.read_text() == before


def test_wrong_values_are_refused_without_repeating_them(env_file) -> None:
    setup = Setup(env_file)
    for value in ("jane", "jane@mail.com", "/help"):
        assert value not in (setup.answer(value) or value).split()
    assert setup.answer(CONTACT) is None
    for value in ("abc12", "two words here"):
        problem = setup.answer(value)
        assert problem and value not in problem
    assert setup.progress == "2 of 3"


def test_missing_env_file_starts_from_the_example(tmp_path) -> None:
    (tmp_path / ".env.example").write_text("APP_ENV=local\nSEC_USER_AGENT=\n")
    setup = Setup(tmp_path / ".env")
    setup.answer(CONTACT)
    setup.save()
    saved = dotenv_values(tmp_path / ".env")
    assert saved == {"APP_ENV": "local", "SEC_USER_AGENT": CONTACT}
    assert stat.S_IMODE((tmp_path / ".env").stat().st_mode) == 0o600


def test_linked_env_file_stays_a_link(env_file, tmp_path) -> None:
    link = tmp_path / "link"
    link.symlink_to(env_file)
    setup = Setup(link)
    setup.answer(CONTACT)
    setup.save()
    assert link.is_symlink()
    assert dotenv_values(env_file)["SEC_USER_AGENT"] == CONTACT


def test_restart_uses_the_new_values_and_keeps_them_off_the_command_line(
    monkeypatch,
) -> None:
    calls = []
    monkeypatch.setenv("FMP_API_KEY", "old-key-value")
    monkeypatch.setattr(start.os, "execv", lambda *call: calls.append(call))
    start.restart({"FMP_API_KEY": KEY})
    assert os.environ["FMP_API_KEY"] == KEY
    assert calls == [
        (sys.executable, [sys.executable, "-m", "app.cli", "--after-setup"])
    ]


async def test_every_question_is_in_view_in_a_small_window(env_file) -> None:
    async with _chat(FakeResearch(), (80, 24), env_file) as (app, pilot):
        await _send(app, pilot, "/setup")
        for _ in range(3):
            await pilot.pause(0.1)
            chat = app.query_one("#chat").region
            assert chat.contains_region(app.query(Block).last().region)
            await pilot.press("enter")
