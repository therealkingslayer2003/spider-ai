from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest

from app.cli import research
from app.composition import snapshot as snapshot_setup
from app.core.exceptions import ServiceError
from app.core.progress import progress_listener, report_step
from app.workflows.asset_snapshot.service import AssetSnapshotService


def _ollama(monkeypatch: pytest.MonkeyPatch, handler) -> None:
    client = httpx.AsyncClient
    monkeypatch.setattr(
        research.httpx,
        "AsyncClient",
        lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs),
    )


async def test_missing_model_is_named_before_any_work(monkeypatch) -> None:
    tags = {"models": [{"name": "one:14b"}, {"name": "two:latest"}]}
    _ollama(monkeypatch, lambda _: httpx.Response(200, json=tags))
    await research._check_ollama("one:14b", "two")
    with pytest.raises(ServiceError, match="three:20b installed"):
        await research._check_ollama("one:14b", "three:20b")


async def test_stopped_ollama_is_explained(monkeypatch) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    _ollama(monkeypatch, refuse)
    with pytest.raises(ServiceError, match="Start it"):
        await research._check_ollama("one:14b")


async def test_too_long_name_is_refused_without_a_model_call() -> None:
    with pytest.raises(ServiceError, match="32 characters"):
        await research.LocalResearch(Path("/nonexistent/.env")).snapshot("X" * 33)


async def test_question_without_a_sec_contact_points_to_setup(monkeypatch) -> None:
    monkeypatch.setattr(research, "get_settings", lambda: MagicMock(sec_user_agent=" "))
    with pytest.raises(ServiceError, match="/setup"):
        await research.LocalResearch(Path("/nonexistent/.env")).ask("Why?", "TEST")


async def test_question_goes_to_the_sec_analyst(monkeypatch) -> None:
    settings = MagicMock(
        sec_user_agent="Jane Doe jane@mail.com", sec_analyst_reword_model="small:3b"
    )
    monkeypatch.setattr(research, "get_settings", lambda: settings)
    check = AsyncMock()
    monkeypatch.setattr(research, "_check_ollama", check)
    local, analyst = research.LocalResearch(Path("/nonexistent/.env")), AsyncMock()
    local._dependencies = MagicMock(get_sec_analyst=lambda: analyst)
    assert await local.ask("Why?", "TEST") is analyst.answer.return_value
    analyst.answer.assert_awaited_once_with("Why?", "TEST")
    assert "small:3b" in check.await_args.args


def test_snapshot_service_is_built_without_a_request() -> None:
    assert isinstance(
        snapshot_setup.build_asset_snapshot_service(), AssetSnapshotService
    )


def test_steps_are_reported_only_inside_a_listener() -> None:
    seen: list[str] = []
    report_step("before")
    with progress_listener(seen.append):
        report_step("inside")
    report_step("after")
    assert seen == ["inside"]
