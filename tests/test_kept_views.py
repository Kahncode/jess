"""The one filter on what is planned and due, the views you keep, and a view opened by asking (features §19b)."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest
from httpx2 import AsyncClient
from sqlalchemy import insert

from jess.commands.items.common import Owner, Preset
from jess.commands.items.labels import LabelItem, MergeLabels
from jess.commands.items.links import Link, LinkKind
from jess.commands.items.waiting import SetWaiting
from jess.commands.layer import Actor, ChangeSetRow, recording
from jess.commands.scheduling.windows import AddWindow
from jess.commands.series import clock
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.db.models import PlannedBlock
from jess.settings import JessSettings
from tests.chat_desk import ChatDesk, chat_desk, words_of
from tests.conftest import write_headers
from tests.fake_openrouter import calls, says
from tests.items import item, run, space
from tests.test_routine_schedule import hours

# A Wednesday, 23:30 in Brussels: in UTC the day is the same, and the month too
NOW = datetime(2027, 1, 20, 22, 30, tzinfo=UTC)


@pytest.fixture
async def planned(database: Database, user_id: UUID, monkeypatch: pytest.MonkeyPatch) -> dict[str, UUID]:
    """Tasks by when they are planned or due; `Evenings` is a window from 19:00 in Brussels."""
    monkeypatch.setattr(clock, "now", lambda: NOW)
    blocks = {
        # After midnight in UTC, and after yours
        "Tonight": (NOW + timedelta(minutes=10), None),
        "Tomorrow evening": (datetime(2027, 1, 21, 18, 30, tzinfo=UTC), None),
        "Tomorrow at noon": (datetime(2027, 1, 21, 11, tzinfo=UTC), None),
        "Some time today": (None, date(2027, 1, 20)),
        "This morning": (datetime(2027, 1, 20, 8, tzinfo=UTC), None),
    }
    async with database.transaction(user_id=user_id) as session:
        await run(session, ChangeSettings.model_validate({"home_time_zone": "Europe/Brussels"}))
        ids = {"home": await space(session, "Home")}
        window = await run(
            session, AddWindow(name="Evenings", hours=hours(*((day, "19:00", "00:00") for day in range(7))))
        )
        ids["evenings"] = window.id
        for title in (*blocks, "Due at the end", "Jess's own", "Waiting"):
            due = date(2027, 1, 31) if title == "Due at the end" else date(2027, 2, 1) if title == "Waiting" else None
            owner = Owner.JESS if title == "Jess's own" else Owner.YOU
            ids[title] = (await item(session, title, space_id=ids["home"], due=due, owner=owner)).id
        await run(session, SetWaiting(item_id=ids["Waiting"], who="Ada", what="a key", chase_on=date(2027, 2, 2)))
        async with recording(session, ChangeSetRow(actor=Actor.JESS, summary="Planned")):
            for title, (starts, day) in blocks.items():
                ends = None if starts is None else starts + timedelta(hours=1)
                when = {"starts_at": starts, "ends_at": ends, "on_date": day}
                ids_of = {"id": uuid.uuid7(), "user_id": user_id, "item_id": ids[title]}
                await session.execute(insert(PlannedBlock).values(**ids_of, kind="work", **when))
    return ids


@pytest.mark.parametrize(
    ("narrowed", "titles"),
    [
        ({"window_id": "evenings"}, ["Tonight", "Tomorrow evening"]),
        ({"planned": "today"}, ["Tonight", "Some time today"]),
        # Over by now, it has no time to come; what waits or is Jess's isn't yours to plan
        ({"planned": "no_time"}, ["This morning", "Due at the end"]),
        ({"due": "this_month"}, ["Due at the end"]),
    ],
)
async def test_a_filter_on_what_is_planned_or_due_follows_your_day(
    api: AsyncClient, planned: dict[str, UUID], narrowed: dict[str, str], titles: list[str]
) -> None:
    asked = {name: str(planned.get(value, value)) for name, value in narrowed.items()}
    found = (await api.get("/api/items", params=asked)).json()["items"]
    assert [each["title"] for each in found] == titles
    assert all("today" not in (each["planned"] or {}) for each in found)


async def test_a_goal_has_all_that_is_under_it_or_serves_it(
    api: AsyncClient, database: Database, user_id: UUID
) -> None:
    async with database.transaction(user_id=user_id) as session:
        goal = await item(session, "Run 10 km", preset=Preset.GOAL, space_id=await space(session, "Home"))
        result = await item(session, "Run each week", preset=Preset.OBJECTIVE, parent_id=goal.id)
        training = await item(session, "Training", preset=Preset.PROJECT, space_id=goal.space_id)
        await item(session, "Intervals", parent_id=training.id)
        await item(session, "Buy milk", space_id=goal.space_id)
        await run(session, Link(kind=LinkKind.SERVES, from_item_id=training.id, to_item_id=result.id))
    found = (await api.get("/api/items", params={"goal_id": str(goal.id)})).json()["items"]
    assert [each["title"] for each in found] == ["Run each week", "Training", "Intervals"]
    assert found[1]["serves"] == [str(result.id)]


async def test_views_are_kept_in_your_order_and_undone(api: AsyncClient, database: Database, user_id: UUID) -> None:
    async def write(method: str, path: str, body: Any, status: int = 200) -> Any:  # noqa: ANN401
        answer = await api.request(method, f"/api{path}", json=body, headers=write_headers())
        assert answer.status_code == status, answer.text
        return answer.json()

    async def names() -> list[str]:
        return [each["name"] for each in (await api.get("/api/views")).json()]

    async with database.transaction(user_id=user_id) as session:
        cellar = await item(session, "Clear the cellar", space_id=await space(session, "Home"))
        house, home = [await run(session, LabelItem(item_id=cellar.id, name=name)) for name in ("House", "Home")]
    kept = {
        name: (await write("POST", "/views", {"name": name, "kind": kind, "filter": where}))["value"]
        for name, kind, where in (
            ("Home stuff", "list", {"label_id": str(house.id)}),
            ("Mine", "week", {"owner": "you"}),
            ("Waiting", "list", {"status": "waiting"}),
        )
    }
    again = await write("POST", "/views", {"name": "home STUFF", "kind": "list", "filter": {}}, status=409)
    assert again["error"] == "view_name_taken"

    moved = await write("POST", f"/views/{kept['Waiting']['id']}/move", {"to": 0})
    assert await names() == ["Waiting", "Home stuff", "Mine"]
    await write("POST", f"/activity/{moved['change_set_id']}/undo", {})
    assert await names() == ["Home stuff", "Mine", "Waiting"]

    path = f"/views/{kept['Mine']['id']}"
    changed = await write("PATCH", path, {"filter": {"status": "done"}})
    assert (changed["value"]["name"], changed["value"]["filter"]["owner"]) == ("Mine", None)
    await write("DELETE", path, None)
    assert await names() == ["Home stuff", "Waiting"]

    # A label merged into another takes its views with it
    async with database.transaction(user_id=user_id) as session:
        await run(session, MergeLabels(label_id=house.id, into_label_id=home.id))
    assert (await api.get("/api/views")).json()[0]["filter"]["label_id"] == str(home.id)


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ChatDesk]:
    async with chat_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def test_asking_opens_the_list_and_a_name_that_is_not_there_is_asked_about(desk: ChatDesk) -> None:
    async with desk.work.transaction() as session:
        home, work = await space(session, "Home"), await space(session, "Work")
        for title, where in (("Boiler", home), ("Quote", work)):
            task = await item(session, title, space_id=where)
            await run(session, SetWaiting(item_id=task.id, who="Ada", what="a call", chase_on=date(2031, 1, 8)))
        await item(session, "Paint", space_id=home)
        for _ in range(2):
            await item(session, "Garden", preset=Preset.PROJECT, space_id=home)
    asked: dict[str, Any] = {
        "name": "Waiting in Home",
        "asked": "Show me what waits for someone in Home",
        "status": "waiting",
    }
    desk.outside.answers = [
        calls("views_show", **asked, label="home"),
        calls("views_show", **asked, project="Garden"),
        calls("views_show", **asked, space="home"),
        says("One task waits for someone in Home. Keep it as a view?"),
        calls("views_show", **asked, space="Home", keep=True),
        says("Kept."),
    ]

    chat = await desk.talk(asked["asked"])

    told = [words_of(each) for each in desk.asked()["messages"] if each["role"] == "tool"]
    assert '"but_is_a":["space"]' in told[0].replace(" ", "")
    assert told[1].count('"Garden"') >= 2
    reply = chat["messages"][-1]
    address = urlsplit(reply["work"]["opens"])
    assert address.path == "/projects"
    said = {"called": [asked["name"]], "asked": [asked["asked"]], "space": [str(home)], "status": ["waiting"]}
    assert parse_qs(address.query) == said
    assert '"tasks":1' in told[2].replace(" ", "")
    assert await desk.read("/views") == []

    chat = await desk.talk("Yes, keep it", chat["id"])
    [view] = await desk.read("/views")
    assert (view["name"], view["asked"], view["filter"]["space_id"]) == (asked["name"], asked["asked"], str(home))
    assert chat["messages"][-1]["work"]["opens"] == f"/projects?view={view['id']}"
    await desk.write("POST", f"/activity/{chat['messages'][-1]['work']['change_set_id']}/undo", {})
    assert await desk.read("/views") == []
