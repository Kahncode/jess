"""Going out from home (features §18b; tech §5.4, §5.5, D191): which way a page and a search go, and the one card."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands import Actor, execute
from jess.commands.decisions.answering import AnswerDecision, DismissDecision
from jess.commands.decisions.templates import ChooseAnswer
from jess.commands.home_route.suggesting import STAY, Refused, suggest_home_route
from jess.commands.onboarding.progress import FinishOnboarding
from jess.db.database import Database
from jess.settings import JessSettings
from jess.web.engines import ENGINES
from tests.fake_openrouter import calls, says
from tests.web_desk import Page, WebDesk, reports, web_desk

FIRST, SECOND, MOVED = "http://trains.example/times", "http://rail.example/fares", "http://moved.example/"
GONE = "http://gone.example/"
PAGE = Page("<p>From 42 euros</p>")


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[WebDesk]:
    async with web_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        for web in (desk.web, desk.from_home):
            web.results, web.pages = [(FIRST, "Times", "All")], {FIRST: PAGE, SECOND: PAGE}
        yield desk


async def _read(desk: WebDesk, *addresses: str) -> list[str]:
    """How each of them ended, asked for in one run, one after the other."""
    steps = [calls("web_open", address=each) for each in addresses]
    chat = await desk.ask(f"Read {' and '.join(addresses)}", *steps, reports("Read"), then=says("Read."))
    return [each["status"] for each in chat["messages"][-1]["work"]["tools"][1:]]


async def _rows(desk: WebDesk, query: str) -> list[tuple[object, ...]]:
    async with desk.chat.work.transaction() as session:
        return [tuple(row) for row in (await session.execute(text(query))).all()]


async def test_in_one_run_a_page_goes_by_home_while_it_is_on_and_by_the_server_once_it_is_off(desk: WebDesk) -> None:
    await desk.home.turned_on(desk.chat.work)

    def falls_asleep(_: str) -> object:
        desk.home.awake = False
        return calls("web_open", address=SECOND)

    steps = (calls("web_open", address=FIRST), falls_asleep)
    await desk.ask(f"Read {FIRST} and {SECOND}", *steps, reports("Read"), then=says("Read."))  # type: ignore[arg-type]
    assert (desk.from_home.opened, desk.web.opened) == ([FIRST], [SECOND])
    assert await _rows(desk, "SELECT last_used_at IS NOT NULL FROM home_routes") == [(True,)]


async def test_a_refusal_from_home_is_tried_once_from_the_server_and_its_redirects_stay_there(desk: WebDesk) -> None:
    await desk.home.turned_on(desk.chat.work)
    desk.from_home.pages |= {MOVED: Page(status=302, location=FIRST), FIRST: Page(status=429)}
    desk.web.pages[FIRST] = Page(status=302, location=SECOND)
    assert await _read(desk, MOVED, GONE) == ["done", "refused"]
    # The second page isn't there: that is no refusal
    assert desk.from_home.opened == [MOVED, FIRST, GONE]
    assert desk.web.opened == [FIRST, SECOND]


async def test_a_search_that_no_engine_answers_from_home_is_tried_once_from_the_server(desk: WebDesk) -> None:
    await desk.home.turned_on(desk.chat.work)
    desk.from_home.refusing = set(ENGINES)
    steps = (calls("web_search", query="trains"), calls("web_search", query="again"), reports("Found"))
    chat = await desk.ask("Which train?", *steps, then=says("Found."))
    assert [each["status"] for each in chat["messages"][-1]["work"]["tools"][1:]] == ["done", "done"]
    # The second time each was left alone at home, and none on the server
    assert (len(desk.from_home.searched), len(desk.web.searched)) == (len(ENGINES), 2 * len(ENGINES))
    assert await _rows(desk, "SELECT DISTINCT route FROM engine_rests") == [("home",)]


async def test_until_it_is_turned_on_everything_is_direct_and_nothing_is_asked_of_home(desk: WebDesk) -> None:
    assert await _read(desk, FIRST) == ["done"]
    assert (desk.home.asked, desk.from_home.heads) == (0, [])


async def test_when_secrets_can_t_tell_a_page_goes_by_the_server(desk: WebDesk) -> None:
    await desk.home.turned_on(desk.chat.work)
    desk.home.down = True
    assert await _read(desk, FIRST) == ["done"]
    assert (desk.from_home.opened, desk.web.opened) == ([], [FIRST])


async def _finish(desk: WebDesk) -> None:
    async with desk.chat.work.transaction() as session:
        await execute(session, FinishOnboarding(keys=[]), actor=Actor.YOU)


async def _cards(desk: WebDesk) -> list[tuple[object, ...]]:
    return await _rows(desk, "SELECT id, payload->>'line', state FROM decisions WHERE kind = 'home_route.suggest'")


@pytest.mark.parametrize("dismissed", [False, True])
async def test_sites_that_refuse_the_server_raise_one_card_ever(desk: WebDesk, *, dismissed: bool) -> None:
    desk.web.pages[FIRST] = Page(status=403)
    await _read(desk, FIRST)
    # The onboarding is still to propose it
    assert await _cards(desk) == []
    await _finish(desk)
    await _read(desk, FIRST, SECOND)
    [(card, line, _)] = await _cards(desk)
    assert str(line).startswith("1 of 2 sites refused me today, because I come from a server.")
    async with desk.chat.work.transaction() as session:
        if dismissed:
            await execute(session, DismissDecision(decision_id=UUID(str(card)), version=1), actor=Actor.YOU)
        else:
            no = AnswerDecision(decision_id=UUID(str(card)), version=1, answer=ChooseAnswer(option=STAY))
            await execute(session, no, actor=Actor.YOU)
    await _read(desk, FIRST)
    assert [state for _, _, state in await _cards(desk)] == ["dismissed" if dismissed else "answered"]


async def test_runs_that_end_together_raise_one_card(desk: WebDesk) -> None:
    await _finish(desk)

    async def suggest() -> bool:
        async with desk.chat.work.transaction() as session:
            return await suggest_home_route(session, Refused(asked=0, sites=0, engines=True))

    assert sorted(await asyncio.gather(suggest(), suggest(), suggest())) == [False, False, True]
    [(_, line, _)] = await _cards(desk)
    assert str(line).startswith("Every search engine refused me today")
