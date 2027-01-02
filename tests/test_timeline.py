"""`GET /api/plan/timeline`: what a project or a filter finds, over time, with what each comes after."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID, uuid7

import pytest
from httpx2 import AsyncClient
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Preset
from jess.commands.items.lifecycle import Complete, Drop
from jess.commands.items.links import Link, LinkKind
from jess.commands.items.waiting import SetWaiting
from jess.commands.layer import Actor, ChangeSetRow, recording
from jess.commands.series import clock
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.db.planning_models import PlannedBlock
from jess.db.user import require_user
from tests.items import item, run, space

type Ids = dict[str, UUID]

NOW = datetime(2027, 1, 5, 10, tzinfo=UTC)


async def _planned(session: AsyncSession, item_id: UUID, **at: Any) -> None:  # noqa: ANN401
    async with recording(session, ChangeSetRow(actor=Actor.JESS, summary="Planned")):
        ids = {"id": uuid7(), "user_id": await require_user(session), "item_id": item_id}
        await session.execute(insert(PlannedBlock).values(**ids, kind="work", **at))


def _hours(day: int, first: int, last: int) -> dict[str, datetime]:
    return {"starts_at": datetime(2027, 1, day, first, tzinfo=UTC), "ends_at": datetime(2027, 1, day, last, tzinfo=UTC)}


@pytest.fixture
async def ids(database: Database, user_id: UUID, monkeypatch: pytest.MonkeyPatch) -> Ids:
    """A workshop on the 14th, which its slides and a room elsewhere come before, and what has no time."""
    monkeypatch.setattr(clock, "now", lambda: NOW)
    async with database.transaction(user_id=user_id) as session:
        await run(session, ChangeSettings(home_time_zone="Europe/Brussels"))
        work = await space(session, "Work")
        found: Ids = {"Project": (await item(session, "Project", preset=Preset.PROJECT, space_id=work)).id}
        found["Room"] = (await item(session, "Room", space_id=work)).id
        for title in ("Slides", "Draft", "Workshop", "Catering", "Old", "Dropped"):
            found[title] = (await item(session, title, parent_id=found["Project"])).id
        found["Pictures"] = (await item(session, "Pictures", parent_id=found["Slides"], due=date(2027, 1, 9))).id
        found["Visit"] = (await item(session, "Visit", parent_id=found["Old"])).id
        for first, then in (("Draft", "Slides"), ("Slides", "Workshop"), ("Room", "Workshop"), ("Dropped", "Workshop")):
            await run(session, Link(kind=LinkKind.BLOCKS, from_item_id=found[first], to_item_id=found[then]))
        # A time that went by plans nothing
        await _planned(session, found["Catering"], **_hours(4, 9, 10))
        for day in (6, 7):
            await _planned(session, found["Pictures"], **_hours(day, 9, 11))
        await _planned(session, found["Workshop"], on_date=date(2027, 1, 14))
        await run(session, SetWaiting(item_id=found["Room"], who="Marta", what="A yes", chase_on=date(2027, 1, 8)))
        for title in ("Draft", "Visit"):
            await run(session, Complete(item_id=found[title]))
        await run(session, Drop(item_id=found["Dropped"]))
    return found


async def test_a_project_over_time(api: AsyncClient, ids: Ids) -> None:
    answer = await api.get("/api/plan/timeline", params={"project_id": str(ids["Project"])})

    assert answer.status_code == 200, answer.text
    found = answer.json()
    assert [each["title"] for each in found["projects"]] == ["Project"]
    items = {each["title"]: each for each in found["items"]}
    # Done or not, with a time or without one, each is there once; what is elsewhere is not
    assert set(items) == {"Slides", "Pictures", "Draft", "Workshop", "Catering", "Old", "Visit"}
    assert len(found["items"]) == 7
    # Nor does what was done plan what it is in
    assert {title for title, each in items.items() if each["starts_at"] is None} == {"Catering", "Old"}
    # From its first time to its last, and so for what it is in
    for title in ("Pictures", "Slides"):
        assert (items[title]["starts_at"], items[title]["ends_at"]) == ("2027-01-06T09:00:00Z", "2027-01-07T11:00:00Z")
    workshop = items["Workshop"]
    assert (workshop["on_date"], workshop["starts_at"]) == ("2027-01-14", "2027-01-13T23:00:00Z")
    assert {(each["title"], each["done"]) for each in workshop["after"]} == {("Slides", False), ("Room", False)}
    assert [(each["title"], each["done"]) for each in items["Pictures"]["after"]] == [("Draft", True)]
    # The day it is held on leaves the slides until then; its own due date leaves the pictures less
    late = {
        title: each["latest"] and (each["latest"]["title"], each["latest"]["ends_at"]) for title, each in items.items()
    }
    assert late["Slides"] == ("Workshop", "2027-01-13T23:00:00Z")
    assert late["Pictures"] == ("Pictures", "2027-01-09T23:00:00Z")
    assert (late["Workshop"], late["Draft"], late["Old"]) == (None, None, None)


async def test_what_waits_goes_on_until_it_is_to_be_chased(
    api: AsyncClient, ids: Ids, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def room() -> dict[str, Any]:
        items = (await api.get("/api/plan/timeline")).json()["items"]
        return next(each for each in items if each["id"] == str(ids["Room"]))

    assert ((await room())["waiting_on"], (await room())["ends_at"]) == ("Marta", "2027-01-08T23:00:00Z")
    # Chased or not, it still waits
    late = NOW + timedelta(days=20)
    monkeypatch.setattr(clock, "now", lambda: late)
    assert datetime.fromisoformat((await room())["ends_at"]) == late


async def test_it_takes_the_filter_of_every_view(api: AsyncClient, ids: Ids) -> None:
    async def titles(**narrowed: str) -> set[str]:
        answer = await api.get("/api/plan/timeline", params=narrowed)
        return {each["title"] for each in answer.json()["items"]}

    assert await titles(status="waiting") == {"Room"}
    assert await titles(planned="no_time", project_id=str(ids["Project"])) == {"Slides", "Catering", "Old"}
