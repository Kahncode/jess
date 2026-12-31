"""Telling you when something happens on the web, or in a connected service (features §17, tech §3.3)."""

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.layer import Actor, execute
from jess.commands.library.changing import ClaimedChangeError
from jess.commands.runs.leases import HeldRun
from jess.commands.watching.keeping import KeepWatch, is_only_a_watch
from jess.db.database import Database
from jess.jobs import Work
from jess.settings import DataSettings, JessSettings
from jess.tools.executor import call_tool
from jess.web import outing
from tests import chat_desk
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase
from tests.effect_desk import verdict
from tests.fake_openrouter import Reply, calls, says
from tests.mcp_desk import McpDesk, mcp_desk, offered
from tests.model_run_rows import MODEL_RUNS
from tests.sandbox_desk import running_sandbox
from tests.watch_desk import SAYS, TESTS, WatchDesk, a_space, script, watch_desk, writes
from tests.web_desk import Page, WebDesk, web_desk

SHOP = "http://slopes.example/pass"
ASKED = f"Tell me when {SAYS} on {SHOP}"
REMINDER, BROKEN = "reminders.due", "conditions.broken"


class _Desk:
    def __init__(self, web: WebDesk, watch: WatchDesk) -> None:
        self.web, self.watch = web, watch

    def page(self, body: str, status: int = 200, location: str | None = None) -> None:
        self.web.web.pages[SHOP] = Page(f"<p>{body}</p>", status, location=location)

    async def ask(self, *answers: Reply, chat: str | None = None, **more: Any) -> Any:  # noqa: ANN401
        more = {"says": SAYS, "address": SHOP, "space_id": str(await a_space(self.watch.work)), **more}
        self.web.chat.outside.answers = [calls("tell_me_when", **more), *answers, says("I look every hour.")]
        return await self.web.chat.talk(ASKED, chat)

    def models_asked(self) -> int:
        return len(self.web.chat.outside.calls)


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(
        update={"data": DataSettings(root=data_folder(tmp_path / "dätä of"))}
    )


@pytest.fixture
async def desk(  # noqa: PLR0913, PLR0917 - fixtures
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
) -> AsyncIterator[_Desk]:
    # The checks take a while on a busy machine
    monkeypatch.setattr(chat_desk, "WAIT", 50)
    async with web_desk(settings, database, user_id, tmp_path, monkeypatch) as web:
        running: Any = type("Running", (), {"settings": outing.get_settings().sandbox})
        real, chat = getattr(request, "param", False), web.chat
        async with watch_desk(
            chat.settings, chat.work, chat.models.secrets, running, tmp_path, monkeypatch, real_checks=real
        ) as watch:
            desk = _Desk(web, watch)
            desk.page("Snow: 40 cm</p><p>Ski pass: soon")
            yield desk


async def test_looks_each_hour_without_a_model_and_tells_once(desk: _Desk) -> None:
    await desk.ask(writes(script()))
    told = json.dumps(desk.web.chat.asked())
    assert "Ski pass: soon" in told
    assert '\\"looks_every_min\\":60' in told
    asked, (item,) = desk.models_asked(), await desk.watch.rows("SELECT id, title, preset FROM items")
    assert (item["title"], item["preset"]) == ("The ski pass goes on sale", "follow_up")
    (reminder,) = await desk.web.chat.read(f"/items/{item['id']}/reminders")
    assert reminder["said"] == (
        "I'll remind you when the ski pass goes on sale. I look every hour. Last I saw: “Ski pass: soon”."
    )

    await desk.watch.goes_by(minutes=50)
    assert await desk.watch.looks() == []
    # The page changes, and not what matters in it
    desk.page("Snow: 55 cm</p><p>Ski pass: soon")
    await desk.watch.goes_by(minutes=11)
    await desk.watch.goes_by(hours=1)
    assert await desk.watch.looks() == ["Not yet: the ski pass goes on sale"] * 2
    assert await desk.watch.cards() == []

    desk.page("Ski pass: on sale")
    for _ in range(3):
        await desk.watch.goes_by(hours=1)
    assert await desk.watch.cards() == [
        (REMINDER, "The ski pass goes on sale", "The ski pass goes on sale: “Ski pass: on sale”.")
    ]
    assert len(await desk.watch.looks()) == 3
    assert desk.models_asked() == asked


async def test_what_never_says_so_is_never_taken_for_it(desk: _Desk) -> None:
    await desk.ask(writes(script()))
    login = "http://slopes.example/login"
    desk.web.web.pages[login] = Page("<p>Sign in. Ski pass: on sale</p>")
    asked = desk.models_asked()
    for body, status, location in (("Ski pass: on sale", 500, None), ("", 200, None), ("", 302, login)):
        desk.page(body, status, location)
        await desk.watch.goes_by(hours=1)
    # Away for three hours is no news; for a day, it is said, once
    assert await desk.watch.cards() == []
    for _ in range(3):
        await desk.watch.goes_by(hours=12)
    ((kind, title, _),) = await desk.watch.cards()
    assert (kind, title) == (BROKEN, "I can't tell whether the ski pass goes on sale")
    assert desk.models_asked() == asked

    # It works again: the card goes by itself
    desk.page("Ski pass: soon")
    await desk.watch.goes_by(hours=1)
    assert await desk.watch.cards() == []


async def test_a_model_reads_only_what_changed_and_later_at_the_spending_limit(desk: _Desk) -> None:
    await desk.ask(writes(script(by_code=False)))
    asked = desk.models_asked()
    await desk.watch.goes_by(hours=1)
    assert desk.models_asked() == asked

    desk.page("Ski pass: from Monday")
    desk.web.chat.outside.answers = [calls("final_result", happened=False)]
    await desk.watch.goes_by(hours=1)
    await desk.watch.goes_by(hours=1)
    assert desk.models_asked() == asked + 1

    desk.page("Ski pass: yours for 40 euros")
    await desk.web.chat.write("PUT", "/costs/limits", {"amount": "0"})
    await desk.watch.goes_by(hours=1)
    assert desk.models_asked() == asked + 1
    assert [kind for kind, *_ in await desk.watch.cards()] == ["costs.limit"]
    await desk.web.chat.write("PUT", "/costs/limits", {"amount": "50"})
    desk.web.chat.outside.answers = [calls("final_result", happened=True)]
    await desk.watch.goes_by(hours=1)
    assert [kind for kind, *_ in await desk.watch.cards()] == [REMINDER]


def _commands_asked(monkeypatch: pytest.MonkeyPatch) -> list[frozenset[str]]:
    """Those that each transaction of a run asks for from now on."""
    asked, work = list[frozenset[str]](), HeldRun.work

    def noted(held: HeldRun, commands: frozenset[str] = frozenset()) -> Work:
        asked.append(commands)
        return work(held, commands)

    monkeypatch.setattr(HeldRun, "work", noted)
    return asked


async def test_a_page_made_again_has_its_script_mended_or_says_so_once(
    desk: _Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    await desk.ask(writes(script()))
    desk.page("Season ticket: soon")
    outside = desk.web.chat.outside
    outside.answers = [writes(script())] * 3
    asked = _commands_asked(monkeypatch)
    for _ in range(4):
        await desk.watch.goes_by(hours=1)
    # Three looks, then three tries, once
    assert outside.answers == []
    assert [kind for kind, *_ in await desk.watch.cards()] == [BROKEN]

    ((card_id,),) = [each.values() for each in await desk.watch.rows("SELECT id FROM decisions WHERE state = 'open'")]
    card = await desk.web.chat.read(f"/decisions/{card_id}")
    body = {"version": card["version"], "answer": {"template": "choose", "option": "again"}}
    await desk.web.chat.write("POST", f"/decisions/{card_id}/answer", body)
    outside.answers = [writes(script("Season ticket"))]
    await desk.watch.goes_by(minutes=1)
    assert (outside.answers, await desk.watch.cards()) == ([], [])
    desk.page("Season ticket: on sale")
    await desk.watch.goes_by(hours=1)
    assert [kind for kind, *_ in await desk.watch.cards()] == [REMINDER]
    assert frozenset().union(*asked) == MODEL_RUNS["conditions.look", "shared"].commands
    held = "SELECT DISTINCT kind, grants, tainted FROM runs WHERE kind <> 'script' AND item_id IS NOT NULL"
    assert [tuple(each.values()) for each in await desk.watch.rows(held)] == [("model", [], True)]


async def test_nothing_is_set_when_it_happened_or_the_page_can_t_tell(desk: _Desk) -> None:
    desk.page("Ski pass: on sale")
    chat = await desk.ask(writes(script(), happened=True))
    assert '\\"happened_already\\":true' in json.dumps(desk.web.chat.asked())
    await desk.ask(calls("final_result", can_tell=False))
    assert "says nothing about it" in json.dumps(desk.web.chat.asked())
    # This chat read the page's words, and nobody gave it this address
    await desk.ask(chat=chat["id"], address="http://evil.example/?q=secret")
    assert "address_not_given" in json.dumps(desk.web.chat.asked())
    assert await desk.watch.rows("SELECT 1 FROM conditions") == []
    assert not [each for each in desk.web.web.opened if "evil" in each]


@pytest.mark.parametrize("desk", [True], indirect=True)
async def test_what_is_written_passes_the_real_checks(desk: _Desk) -> None:
    def answer(told: str) -> Reply:
        name = told.partition("library/scripts/")[2].partition(".py")[0]
        tests = TESTS.replace("{name}", name)
        return calls("final_result", can_tell=True, happened=False, code=script(), tests=tests)

    await desk.ask(answer)  # pyright: ignore[reportArgumentType] - told what to write, as the desk's others
    ((name,),) = [each.values() for each in await desk.watch.rows("SELECT script FROM conditions")]
    assert name.startswith("watch_the_ski_pass_goes_on_sale_")
    # It holds words of the page, so no conversation gets it as Jess's own
    assert name not in json.dumps(desk.web.chat.asked()["messages"][0])


async def test_a_service_is_watched_as_a_page_is(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with (
        mcp_desk(settings, database, user_id, tmp_path) as service,
        running_sandbox(tmp_path) as running,
        watch_desk(settings, service.work, service.jess.secrets, running, tmp_path, monkeypatch) as watch,
    ):
        await _watch_notes(service, watch)
        await watch.goes_by(hours=1)
        assert await watch.looks() == ["Not yet: the ski pass goes on sale"]
        service.server.refuses = {"find_notes"}
        service.server.said = "Ski pass: on sale\n"
        await watch.goes_by(hours=1)
        assert await watch.cards() == []
        service.server.refuses = set()
        await watch.goes_by(hours=1)
        assert [kind for kind, *_ in await watch.cards()] == [REMINDER]
        assert {name for name, _ in service.server.calls} == {"find_notes"}


async def _watch_notes(service: McpDesk, watch: WatchDesk) -> None:
    await service.connect()
    service.server.said = "Ski pass: soon"
    model = service.effects.model
    async with service.effects.run("chat", said=ASKED) as held:
        names = {each: each for each in await offered(held)}
        reads, acts = (next(each for each in names if part in each) for part in ("find_notes", "add_note"))
        more = {"says": SAYS, "arguments": {"words": "ski"}, "space_id": str(service.jess.space)}
        refused = await call_tool(held, "tell_me_when", {**more, "tool": acts, "arguments": {"text": "ski"}})
        assert refused.content["error"] == "not_a_read"
        model.answers = [writes(script())]
        done = await call_tool(held, "tell_me_when", {**more, "tool": reads})
        assert done.status == "done", done.content
    model.answer = verdict()
    assert watch.library.checked


@pytest.mark.parametrize(
    ("path", "code"),
    [
        ("library/scripts/total.py", script()),
        ("library/shared/watch_it.py", script()),
        ("library/scripts/watch_it.py", script().replace("import re\n", "import re\nimport socket\n")),
        ("library/scripts/watch_it.py", script().replace("library.watching", "library.jess")),
        ("library/scripts/watch_it.py", script().replace("sees=found[0]", 'sees=open("/etc/hosts").read()')),
    ],
    ids=["another script", "a shared module", "the network", "a tool", "a file"],
)
async def test_words_from_outside_change_the_library_by_a_pure_watch_alone(  # noqa: PLR0913, PLR0917 - fixtures
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    tmp_path: Path,
    path: str,
    code: str,
) -> None:
    assert is_only_a_watch({"library/scripts/watch_it.py": script()})
    assert not is_only_a_watch({"library/scripts/watch_it.py": script(), "pyproject.toml": ""})
    async with mcp_desk(settings, database, user_id, tmp_path) as service, service.effects.run(tainted=True) as held:
        work: Work = held.work(frozenset({KeepWatch.command}))
        async with work.transaction() as session:
            with pytest.raises(ClaimedChangeError):
                await execute(session, KeepWatch(files={path: code}, summary="tell"), actor=Actor.JESS)
