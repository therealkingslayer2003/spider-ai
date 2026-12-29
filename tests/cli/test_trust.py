from pathlib import Path

import pytest

from app.cli.app import SpiderApp
from app.cli.trust import TrustedFolders, TrustScreen
from tests.cli.samples import FakeResearch, session


def _app(tmp_path: Path, folder: Path, research: FakeResearch) -> SpiderApp:
    trusted = TrustedFolders(tmp_path / "home" / "trusted.json")
    return SpiderApp(research, session(folder=folder, trusted=trusted))


async def test_a_yes_opens_the_chat_and_is_not_asked_again(tmp_path) -> None:
    folder = tmp_path / "work"
    research = FakeResearch()
    app = _app(tmp_path, folder, research)
    async with app.run_test() as pilot:
        assert isinstance(app.screen, TrustScreen)
        assert not research.started
        await pilot.press("enter")
        await pilot.pause()
        assert not isinstance(app.screen, TrustScreen)
        assert research.started
        await pilot.press("h", "i")
        assert app.query_one("#input").value == "hi"

    for again in (folder, folder / "inside"):
        app = _app(tmp_path, again, FakeResearch())
        async with app.run_test():
            assert not isinstance(app.screen, TrustScreen)


@pytest.mark.parametrize("keys", [("down", "enter"), ("2",), ("escape",), ("ctrl+c",)])
async def test_a_no_exits_before_anything_starts_and_is_asked_again(
    tmp_path, keys
) -> None:
    research = FakeResearch()
    app = _app(tmp_path, tmp_path, research)
    async with app.run_test() as pilot:
        await pilot.press(*keys)
        await pilot.pause()
        assert app._exit
    assert not research.started
    assert not TrustedFolders(tmp_path / "home" / "trusted.json").trusts(tmp_path)


async def test_the_whole_question_fits_a_small_window(tmp_path) -> None:
    app = _app(tmp_path, tmp_path, FakeResearch())
    async with app.run_test(size=(60, 20)):
        for part in app.screen.query("#trust Static"):
            assert app.screen.region.contains_region(part.region)


def test_neighbours_and_parents_of_a_trusted_folder_are_not_trusted(tmp_path) -> None:
    trusted = TrustedFolders(tmp_path / "trusted.json")
    trusted.add(tmp_path / "work")
    trusted.add(tmp_path / "other")
    assert trusted.trusts(tmp_path / "work") and trusted.trusts(tmp_path / "other")
    assert not trusted.trusts(tmp_path / "work-2")
    assert not trusted.trusts(tmp_path)


def test_a_damaged_file_means_asking_again(tmp_path) -> None:
    path = tmp_path / "trusted.json"
    path.write_text("[broken")
    trusted = TrustedFolders(path)
    assert not trusted.trusts(tmp_path)
    trusted.add(tmp_path)
    assert trusted.trusts(tmp_path)
