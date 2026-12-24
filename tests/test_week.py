"""What the Week shows (features §19b): events with their page at Google, and the blocks planned beside them."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands import Actor
from jess.commands.layer import ChangeSetRow, recording
from jess.db.database import Database
from jess.settings import JessSettings
from tests.calendar_copy import Copy
from tests.connected_jess import connected_jess
from tests.fake_calendar import ME, event
from tests.items import item

WEEK = {"starts_at": "2027-01-04T00:00:00+01:00", "ends_at": "2027-01-11T00:00:00+01:00"}
PLAN = """
    INSERT INTO blocks (id, user_id, item_id, kind, starts_at, ends_at, on_date, google_calendar_id, google_event_id)
    VALUES
    (uuidv7(), jess_user_id(), :item, 'work', '2027-01-05T09:00+01', '2027-01-05T10:00+01', NULL, :calendar, 'block1'),
    (uuidv7(), jess_user_id(), :item, 'travel', '2027-01-05T10:00+01', '2027-01-05T10:30+01', NULL, NULL, NULL),
    (uuidv7(), jess_user_id(), :item, 'work', NULL, NULL, '2027-01-10', NULL, NULL),
    (uuidv7(), jess_user_id(), :item, 'work', '2027-01-11T09:00+01', '2027-01-11T10:00+01', NULL, NULL, NULL),
    (uuidv7(), jess_user_id(), :item, 'work', NULL, NULL, '2027-01-11', NULL, NULL)
"""


@pytest.fixture
async def copy(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Copy]:
    async with connected_jess(settings, database, user_id, tmp_path) as jess:
        yield await Copy.connect(jess, database, user_id)


async def test_a_block_is_shown_once_with_its_task(copy: Copy) -> None:
    made = {"extendedProperties": {"private": {"jess_item": "any"}}}
    times = ("2027-01-05T09:00:00+01:00", "2027-01-05T10:00:00+01:00")
    copy.jess.google.events.put(ME, event("block1", *times, **made), event("yours", *times))
    await copy.sync()
    async with copy.database.transaction(user_id=copy.user) as session:
        task = await item(session, "Write the outline", space_id=copy.jess.space)
        async with recording(session, ChangeSetRow(actor=Actor.YOU, summary="Planned")):
            await session.execute(text(PLAN), {"item": task.id, "calendar": ME})

    week = (await copy.jess.api.get("/api/calendar/events", params=WEEK)).json()

    assert [each["title"] for each in week["events"]] == ["yours"]
    assert [(each["title"], each["item_id"], each["done"], each["on_date"]) for each in week["blocks"]] == [
        ("Write the outline", str(task.id), False, None),
        ("Write the outline", str(task.id), False, "2027-01-10"),
    ]


async def test_an_event_opens_its_page_at_google_as_its_account_and_no_other_site(copy: Copy) -> None:
    day = ("2027-01-04", "2027-01-05")
    page = "https://www.google.com/calendar/event?eid=abc"
    others = ["javascript:alert(1)", "http://www.google.com/x", "https://google.com.example.org/x", "https://[", ""]
    copy.jess.google.events.put(
        ME, event("0", *day, htmlLink=page), *(event(f"{n}", *day, htmlLink=link) for n, link in enumerate(others, 1))
    )
    await copy.sync()

    week = (await copy.jess.api.get("/api/calendar/events", params=WEEK)).json()

    links = {each["title"]: each["link"] for each in week["events"]}
    assert links.pop("0") == f"{page}&authuser=alex.example%40gmail.com"
    assert links == dict.fromkeys(["1", "2", "3", "4", "5"])
