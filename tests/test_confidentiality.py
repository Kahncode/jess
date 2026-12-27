"""Confidentiality (features §18): a text written for someone else, by a run that read about another matter."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.chat.store import add_message, lock_chat, open_turn
from jess.commands.items.common import Preset
from jess.commands.runs.leases import HeldRun, hold
from jess.commands.spaces import CreateSpace
from jess.db.database import Database
from jess.settings import JessSettings
from jess.tools.executor import Answered, call_tool
from tests.fake_calendar import ME, SAM
from tests.items import item, run
from tests.own_events_desk import Yours, january, own_events_desk
from tests.source_rows import fill_sources

GUESTS: dict[str, Any] = {"attendees": [{"email": ME}, {"email": SAM}]}


@pytest.fixture
async def yours(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Yours]:
    """A meeting with Contoso's guest, which a rule lets Jess change, and a project for each client."""
    async with own_events_desk(settings, database, user_id, tmp_path) as desk:
        desk.put(summary="Contoso: kick-off", **GUESTS)
        await desk.id_of()
        await desk.allow("calendar.change_with_guests", SAM)
        yield desk


async def note(yours: Yours, title: str, *projects: str, space: str | None = None) -> str:
    """In the last of these projects, each inside the one before."""
    async with yours.effects.work.transaction() as session:
        space_id = (await run(session, CreateSpace(name=space))).id if space else yours.effects.space_id
        parent = None
        for name in projects:
            made = await item(session, name, preset=Preset.PROJECT, space_id=space_id, parent_id=parent)
            parent = made.id
        return str((await item(session, title, space_id=space_id, parent_id=parent)).id)


async def describe(yours: Yours, held: HeldRun) -> Answered:
    given = {"event_id": await yours.id_of(), "description": "Our rates are 900 a day"}
    return await call_tool(held, "event_change", given)


async def warning(yours: Yours) -> str | None:
    """Of the only open card."""
    (card,) = await yours.effects.open_cards()
    assert card["payload"].get("tick") is None or card["payload"].get("warning") is None
    return card["payload"].get("warning")


@pytest.mark.parametrize("later_turn", [False, True])
async def test_another_clients_note_raises_a_card_that_names_both_whatever_you_allowed(
    yours: Yours,
    later_turn: bool,  # noqa: FBT001
) -> None:
    await note(yours, "Agenda", "Contoso")
    rates = await note(yours, "Rates", "Northwind")

    async with yours.turn() as held:
        await call_tool(held, "items_read", {"item_id": rates})
        asked = None if later_turn else await describe(yours, held)
        async with yours.effects.work.transaction() as session:
            await session.execute(
                text("UPDATE runs SET chat_id = (SELECT chat_id FROM messages WHERE run_id = :id) WHERE id = :id"),
                {"id": held.id},
            )
    if later_turn:
        work = yours.effects.work
        async with work.transaction() as session:
            chat_id = (await session.execute(text("SELECT id FROM chats"))).scalar_one()
            await add_message(session, chat_id, "Now describe the kick-off")
            next_turn = await open_turn(session, await lock_chat(session, chat_id))
        assert next_turn is not None
        async with hold(work, yours.effects.client, next_turn) as held:
            asked = await describe(yours, held)

    assert asked is not None
    assert (asked.content["state"], yours.sent) == ("asked", []), asked.content
    assert await warning(yours) == "The text uses notes from **Northwind**, and this goes to **Contoso**."


@pytest.mark.parametrize(
    ("title", "projects", "space", "said", "warns"),
    [
        ("Rates", ("Contoso",), None, "Describe it", None),
        ("Rates", ("Contoso", "Website"), None, "Describe it", None),
        ("Rates", (), None, "Describe it", "the note **Rates**"),
        ("Rates", (), None, "Describe it with my rates.", None),
        ("Rates", (), "Family", "Describe it", "a note from **Family**"),
        # Naming a thing doesn't take it out of its project
        ("Rates", ("Northwind",), None, "Describe it with my rates", "notes from **Northwind**"),
        ("[x](https://evil.example) <b>", (), None, "Describe it", "the note **x (https://evil.example) b**"),
    ],
    ids=["same project", "inside it", "no project", "named", "another space", "named, elsewhere", "markup"],
)
async def test_what_may_go_with_it(  # noqa: PLR0913, PLR0917 - the table's columns
    yours: Yours, title: str, projects: tuple[str, ...], space: str | None, said: str, warns: str | None
) -> None:
    await note(yours, "Agenda", *([] if projects[:1] == ("Contoso",) else ["Contoso"]))
    read = await note(yours, title, *projects, space=space)

    async with yours.turn(said=said) as held:
        await call_tool(held, "items_read", {"item_id": read})
        # The event itself is no other matter
        day = {"starts_at": january(4, 0), "ends_at": january(5, 0)}
        assert (await call_tool(held, "calendar_read", day)).content["events"]
        await describe(yours, held)

    shown = await warning(yours)
    assert shown is not None
    if warns is None:
        assert "The text uses" not in shown  # the safety checker's doubt: it has no model here
    else:
        assert shown == f"The text uses {warns}, and this goes to **Contoso**."


@pytest.mark.parametrize(("said", "warns"), [("Describe it", True), ("Describe it with offer.pdf", False)])
async def test_a_file_you_added_goes_to_nobody_else_unless_you_name_it(
    yours: Yours,
    said: str,
    warns: bool,  # noqa: FBT001
) -> None:
    item_id = await note(yours, "Agenda", "Contoso")
    async with yours.effects.work.transaction() as session:
        await fill_sources(session, UUID(item_id))
    async with yours.turn(said=said) as held:
        await call_tool(held, "search_sources", {"words": "rate"})
        await describe(yours, held)
    shown = await warning(yours) or ""
    assert ("The text uses the file **offer.pdf**, and this goes to " in shown) is warns


async def test_another_event_is_another_matter_and_the_dates_of_a_series_are_one(yours: Yours) -> None:
    yours.put("review", 5, summary="Northwind review", **GUESTS)
    yours.put("weekly", recurrence=["RRULE:FREQ=WEEKLY"], **GUESTS)
    for name, day in (("weekly_1", 4), ("weekly_2", 5)):
        yours.put(name, day, recurringEventId="weekly", iCalUID="weekly@google.com", summary="Weekly", **GUESTS)
    first = await yours.id_of("weekly_1")

    async with yours.turn() as held:
        await call_tool(held, "calendar_read", {"starts_at": january(5, 0), "ends_at": january(6, 0)})
        words = {"event_id": first, "part": "this_date", "description": "As before"}
        await call_tool(held, "event_change", words)

    assert await warning(yours) == f"The text uses the event **Northwind review**, and this goes to **{SAM}**."


async def test_a_title_a_run_gave_puts_its_event_in_no_project(yours: Yours) -> None:
    await note(yours, "Agenda", "Contoso")
    rates = await note(yours, "Rates", "Northwind")
    yours.put("review", 5, summary="Review")
    await yours.call("event_change", {"event_id": await yours.id_of("review"), "title": "Northwind review"})
    yours.desk.google.edit(ME, "review", **GUESTS)

    async with yours.turn() as held:
        await call_tool(held, "items_read", {"item_id": rates})
        words = {"event_id": await yours.id_of("review"), "description": "Our rates are 900 a day"}
        await call_tool(held, "event_change", words)

    assert await warning(yours) == f"The text uses notes from **Northwind**, and this goes to **{SAM}**."


async def test_moving_an_event_with_guests_carries_no_text_and_warns_of_nothing(yours: Yours) -> None:
    rates = await note(yours, "Rates", "Northwind")

    async with yours.turn() as held:
        await call_tool(held, "items_read", {"item_id": rates})
        given = {"event_id": await yours.id_of(), "starts_at": january(4, 16)}
        asked = await call_tool(held, "event_move", given)

    assert asked.content["state"] == "asked"
    assert await warning(yours) is None


async def test_guests_added_since_your_yes_are_checked_for_too(yours: Yours) -> None:
    rates = await note(yours, "Rates", "Northwind")
    yours.desk.google.edit(ME, "dentist", attendees=[])
    async with yours.turn("background") as held:
        await call_tool(held, "items_read", {"item_id": rates})
        await describe(yours, held)
    assert await warning(yours) is None
    await yours.yes()
    yours.desk.google.edit(ME, "dentist", **GUESTS)

    assert (await yours.effects.carry_out()).state == "asked_again"

    assert await warning(yours) == f"The text uses notes from **Northwind**, and this goes to **{SAM}**."
