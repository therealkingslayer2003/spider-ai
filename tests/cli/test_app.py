from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path

import pytest
from textual.widgets import Input, Static

from app.cli.app import CommandMenu, Header, SpiderApp, Working
from app.cli.blocks import Block, SourceLink, answer_block
from app.cli.logo import BIG, SMALL, Logo, logo, pixels
from app.core.exceptions import ServiceError
from tests.cli.samples import ANSWER, SNAPSHOT, FakeResearch, session


@asynccontextmanager
async def _chat(
    research: FakeResearch,
    size: tuple[int, int] = (100, 40),
    env_file: Path = Path("/nonexistent/.env"),
):
    app = SpiderApp(research, session(env_file))
    async with app.run_test(size=size) as pilot:
        yield app, pilot


async def _send(app: SpiderApp, pilot, line: str) -> None:
    app.query_one(Input).value = line
    await pilot.pause()
    await pilot.press("enter")
    await pilot.pause(0.1)


def _shown(app: SpiderApp) -> str:
    return "\n".join(str(item.render()) for item in app.query("Block Static"))


async def test_snapshot_shows_every_part_and_sets_the_company() -> None:
    research = FakeResearch()
    async with _chat(research) as (app, pilot):
        await _send(app, pilot, "/snapshot TEST")
        shown = _shown(app)
        for part in (
            "sells [test] equipment",
            "service contracts",
            "five to seven years",
            "Installed base  high impact",
            "Public funding  medium impact",
            "Related: PEER",
            "Peer Corp (PEER)  direct competitor",
            "Based on the company profile and its peers",
        ):
            assert part in shown
        assert app.company == "TEST"
        await _send(app, pilot, "And growth?")
    assert research.calls == [("snapshot", "TEST"), ("ask", "And growth?", "TEST")]
    assert research.started and research.closed


async def test_snapshot_without_company_data_warns_first() -> None:
    from_memory = SNAPSHOT.model_copy(
        update={"data_scope": "model_static_knowledge_fallback"}
    )
    async with _chat(FakeResearch(snapshot=from_memory)) as (app, pilot):
        await _send(app, pilot, "/snapshot TEST")
        shown = _shown(app)
    assert shown.index("wrote this from memory") < shown.index("sells [test]")
    assert "model_static" not in shown


async def test_a_click_in_the_chat_leaves_the_keyboard_with_the_input() -> None:
    async with _chat(FakeResearch()) as (app, pilot):
        await _send(app, pilot, "/snapshot TEST")
        await pilot.click("#chat", offset=(20, 10))
        await pilot.press("h", "i")
        assert app.query_one(Input).value == "hi"


async def test_answer_shows_facts_reading_gap_and_links() -> None:
    async with _chat(FakeResearch()) as (app, pilot):
        await _send(app, pilot, "/sec test How did revenue develop?")
        shown = _shown(app)
        for part in (
            "partly answered from SEC filings",
            "Revenue grew 12% to $4.1 billion. [1][2]",
            "Our reading",
            "Not in the filings",
            "10-Q, filed Nov 5, 2026 · Item 2. Results",
            "8-K EX-99.1, filed Nov 4, 2026",
        ):
            assert part in shown
        urls = [link.url for link in app.query(SourceLink)]
        assert urls[0] == "https://www.sec.gov/test-10q.htm"


async def test_an_opinion_answer_shows_its_judgement_and_candidates() -> None:
    fact = ANSWER.answer.facts[0].model_copy(update={"candidate": "Growth"})
    opinion = ANSWER.answer.model_copy(
        update={"judgement": "The filings do not rank these.", "facts": [fact]}
    )
    async with _chat(FakeResearch()) as (app, pilot):
        await app.mount(answer_block(replace(ANSWER, answer=opinion)))
        await pilot.pause()
        shown = _shown(app)
        assert "The filings do not rank these." in shown
        assert "Growth: Revenue grew 12% to $4.1 billion. [1][2]" in shown


async def test_unknown_ticker_is_refused_and_not_kept() -> None:
    async with _chat(FakeResearch()) as (app, pilot):
        await _send(app, pilot, "/sec NOPE Why?")
        assert "The SEC lists no company under NOPE" in _shown(app)
        assert app.company is None


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (ServiceError("Ollama does not answer"), "Ollama does not answer"),
        (RuntimeError("secret detail"), "The details are in the log file"),
    ],
)
async def test_a_failed_request_leaves_the_chat_usable(error, message) -> None:
    async with _chat(FakeResearch(error=error)) as (app, pilot):
        await _send(app, pilot, "/snapshot TEST")
        shown = _shown(app)
        assert message in shown and "secret detail" not in shown
        await _send(app, pilot, "/help")
        assert "/sec TICKER [question]" in _shown(app)


async def test_running_request_shows_steps_blocks_a_second_and_stops() -> None:
    research = FakeResearch(hold=True)
    async with _chat(research) as (app, pilot):
        await _send(app, pilot, "/sec TEST Why?")
        steps = str(app.query_one(Working).render())
        assert "✓ Checking the latest SEC filings" in steps
        assert "Writing the answer" in steps and "esc to stop" in steps

        await _send(app, pilot, "Another question")
        assert app.query_one(Input).value == "Another question"
        assert len(research.calls) == 1

        await pilot.press("escape")
        await pilot.pause(0.1)
        assert not app.query(Working)
        assert "Stopped." in _shown(app)
        await _send(app, pilot, "Another question")
        assert len(research.calls) == 2


async def test_leaving_during_a_request_closes_the_services() -> None:
    research = FakeResearch(hold=True)
    async with _chat(research) as (app, pilot):
        await _send(app, pilot, "/sec TEST Why?")
        await _send(app, pilot, "/exit")
    assert research.closed


async def test_menu_completes_a_command_and_history_brings_it_back() -> None:
    async with _chat(FakeResearch()) as (app, pilot):
        field, menu = app.query_one(Input), app.query_one(CommandMenu)
        assert not menu.display
        await pilot.press("slash")
        assert menu.display and menu.selected is not None
        await pilot.press("down", "enter")
        assert field.value == "/sec "
        await pilot.press("T", "E", "S", "T", "enter")
        await pilot.pause()
        assert (app.company, field.value) == ("TEST", "")
        await pilot.press("up")
        assert field.value == "/sec TEST"
        await pilot.press("down")
        assert field.value == ""


async def test_clear_keeps_the_logo_and_ctrl_c_exits_on_the_second() -> None:
    async with _chat(FakeResearch()) as (app, pilot):
        await _send(app, pilot, "/help")
        await _send(app, pilot, "/clear")
        assert not app.query(Block)
        assert app.query_one(".logo.big").region.height == 13
        await pilot.press("ctrl+c")
        assert app.is_running and app._exit is False
        await pilot.press("ctrl+c")
        await pilot.pause()
        assert app._exit is True


async def test_only_grays_are_drawn() -> None:
    async with _chat(FakeResearch()) as (app, pilot):
        await _send(app, pilot, "/sec TEST How did revenue develop?")
        await pilot.press("slash")
        strips = app.screen._compositor.render_strips()
    colours = {
        colour.get_truecolor()
        for strip in strips
        for segment in strip
        if segment.style is not None
        for colour in (segment.style.color, segment.style.bgcolor)
        if colour is not None
    }
    assert len(colours) > 3
    assert all(c.red == c.green == c.blue for c in colours), colours


async def test_the_spider_moves_unless_animations_are_off() -> None:
    for level, moves in (("full", True), ("none", False)):
        app = SpiderApp(FakeResearch(), session())
        app.animation_level = level
        async with app.run_test(size=(100, 40)) as pilot:
            spider = app.query(Logo).first()
            seen = set()
            for _ in range(20):
                seen.add(str(spider.render()))
                await pilot.pause(0.06)
        assert (len(seen) > 1) is moves


@pytest.mark.parametrize("pose", BIG.poses)
@pytest.mark.parametrize(("art", "width", "height"), [(BIG, 40, 13), (SMALL, 14, 5)])
def test_every_pose_fits_its_box_with_two_shades_in_a_character(
    art, width, height, pose
) -> None:
    lines = logo(art, pose).plain.split("\n")
    assert len(lines) == height and {len(line) for line in lines} == {width}
    rows = pixels(art, pose)
    for top, bottom in zip(rows[::2], rows[1::2], strict=True):
        for x in range(0, len(top), 2):
            assert len(set(top[x : x + 2] + bottom[x : x + 2])) <= 2


@pytest.mark.parametrize("size", [(80, 24), (60, 24), (100, 18)])
async def test_header_with_the_models_stays_while_the_chat_scrolls(size) -> None:
    async with _chat(FakeResearch(), size) as (app, pilot):
        await _send(app, pilot, "/snapshot TEST")
        await pilot.press("pagedown", "pagedown", "pagedown")
        await pilot.pause()
        assert app.query_one("#chat").scroll_y > 0
        spider = app.query_one(".logo.small")
        assert spider.region.y == 1 and spider.region.height == 5
        assert app.query_one(Header).region.height == 6
        details = str(app.query_one("Header > .small .details", Static).render())
        assert "snapshot:14b" in details and "filings:20b" in details
        assert "/work" in details


@pytest.mark.parametrize(("width", "shown"), [(213, True), (140, True), (139, False)])
async def test_wide_window_says_what_spider_ai_is_for(width, shown) -> None:
    async with _chat(FakeResearch(), (width, 40)) as (app, pilot):
        about = app.query_one("#about")
        assert about.display is shown
        for part in about.query(Static) if shown else ():
            assert about.region.contains_region(part.region)
        await _send(app, pilot, "/help")
        assert app.query_one("Header > .big").display is False
