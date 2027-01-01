"""Going through the notes after a meeting (features §5b): whichever app took them, once each, and late as they come."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.sources import adding, files, reading_run
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings, SourcesSettings
from tests.after_meetings_desk import ADA, WORDS, AfterMeetings, about, no_projects, note_taker, picks
from tests.brain_desk import data_folder
from tests.mail_sorting_desk import sorting_mail
from tests.outside_desk import unmarked_in

THINGS = [("Order the tiles", "Kitchen"), ("Call the gardener", "Garden")]
MEETING = "Kitchen and garden"


@pytest.fixture
async def after(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[AfterMeetings]:
    kept = settings.model_copy(
        update={"data": DataSettings(root=data_folder(tmp_path)), "sources": SourcesSettings(root=tmp_path)}
    )
    for module in (adding, files, reading_run):
        monkeypatch.setattr(module, "get_settings", lambda: kept)
    server = note_taker()
    async with sorting_mail(kept, database, user_id, tmp_path, monkeypatch, server=server) as desk:
        yield AfterMeetings(desk, server)


async def test_a_file_that_comes_forty_minutes_later_is_one_card_for_two_projects(after: AfterMeetings) -> None:
    await after.projects()
    await after.let_see_drive()
    await after.ask()
    await after.end(MEETING)
    await after.later(minutes=5)
    assert await after.searches() == [(MEETING, "looking")]
    assert await after.cards() == []

    await after.later(minutes=35)
    await after.attach(MEETING, "notes", WORDS)
    await after.later(picks(0), *about(), minutes=20)
    assert len(await after.cards()) == 1
    assert await after.things() == THINGS
    assert await after.searches() == [(MEETING, "found")]
    # A Drive's file is only linked, and its words are someone else's
    (source,) = await after.desk.run("SELECT storage, link FROM sources")
    assert (source.storage, source.link) == ("reference", "https://drive.google.com/file/d/notes/view")
    assert (await after.desk.run("SELECT count(*) FROM source_segments WHERE text LIKE '%spring%'")).scalar_one() == 0
    assert "spring" not in unmarked_in(after.desk.models.calls)


async def test_a_service_that_takes_notes_gives_the_same(after: AfterMeetings) -> None:
    await after.projects()
    await after.connect()
    await after.ask("notetaker")
    await after.end(MEETING)
    # The app is still writing them
    after.server.answers["open_notes"] = '{"notes": ""}'
    await after.later(*after.in_service(), minutes=5)
    assert await after.searches() == [(MEETING, "looking")]
    assert (await after.desk.run("SELECT count(*) FROM runs WHERE result = 'failed'")).scalar_one() == 0

    after.server.answers["open_notes"] = WORDS
    await after.later(*after.in_service(), *about(), minutes=35)
    assert len(await after.cards()) == 1
    assert await after.things() == THINGS
    # Copied, unless you chose otherwise for the connection
    (source,) = await after.desk.run("SELECT kind, storage FROM sources")
    assert tuple(source) == ("meeting", "snapshot")


async def test_notes_that_never_come_end_after_a_day_and_only_the_wrap_says_so(after: AfterMeetings) -> None:
    await after.connect()
    await after.ask("Notetaker")
    await after.end(MEETING)
    none = after.takes(("list_meetings", {"day": "today"}))
    waited = [5, 10, 15, 30, 60, 120, 240, 480]
    for minutes in waited:
        await after.later(*none, minutes=minutes)
        assert await after.searches() == [(MEETING, "looking")]
    await after.later(*none, minutes=1440 - sum(waited))
    assert await after.searches() == [(MEETING, "none")]
    # Nothing is asked any more
    await after.later(minutes=600)
    assert await after.desk.jess.cards() == []
    assert (await after.desk.run("SELECT count(*) FROM notifications")).scalar_one() == 0

    assert [each.text for each in await after.wrap()] == [MEETING]
    assert await after.wrap() == []


async def test_a_service_asked_too_often_is_asked_again_when_it_said(after: AfterMeetings) -> None:
    await after.connect()
    await after.ask("Notetaker")
    await after.end(MEETING)
    after.server.busy = "Too many calls. Try again in 60 minutes."
    await after.later(*after.takes(("list_meetings", {"day": "today"}), wait_minutes=60), minutes=5)
    after.server.busy = None
    asked = len(after.server.calls)
    await after.later(minutes=55)
    assert len(after.server.calls) == asked

    after.server.answers["open_notes"] = WORDS
    await after.later(*after.in_service(), *no_projects(), minutes=5)
    assert len(await after.cards()) == 1
    assert (await after.desk.run("SELECT count(*) FROM runs WHERE result = 'failed'")).scalar_one() == 0


async def test_the_notes_of_another_meeting_at_the_same_hour_are_not_taken(after: AfterMeetings) -> None:
    await after.connect()
    await after.ask("Notetaker", who=ADA)
    await after.noting.meet("Budget", with_=("tom@example.net",), hour=11)
    await after.end(MEETING)
    after.server.answers["open_notes"] = WORDS
    # The model says that they are this one's
    await after.later(*after.in_service("Budget", ("tom@example.net",)), minutes=5)
    assert await after.searches() == [(MEETING, "looking")]
    assert await after.cards() == []


async def test_notes_in_two_places_are_one_card_on_the_fuller(after: AfterMeetings) -> None:
    await after.projects()
    await after.let_see_drive()
    await after.connect()
    await after.ask("Notetaker")
    await after.end(MEETING)
    await after.attach(MEETING, "notes", "Tiles and garden.")
    # The other place may have fuller ones, so it waits for that
    await after.later(picks(0), *after.takes(("list_meetings", {"day": "today"})), minutes=5)
    assert await after.cards() == []
    after.server.answers["open_notes"] = WORDS
    await after.later(*after.in_service(), *about(), minutes=10)
    assert len(await after.cards()) == 1
    assert await after.things() == THINGS
    await after.later(minutes=600)
    assert (await after.desk.run("SELECT count(*) FROM sources")).scalar_one() == 1


async def test_a_service_that_asked_to_wait_is_not_asked_sooner_for_notes_found_elsewhere(after: AfterMeetings) -> None:
    await after.let_see_drive()
    await after.connect()
    await after.ask("Notetaker")
    await after.end(MEETING)
    await after.attach(MEETING, "notes", WORDS)
    after.server.busy = "Too many calls. Try again in 60 minutes."
    await after.later(picks(0), *after.takes(("list_meetings", {"day": "today"}), wait_minutes=60), minutes=5)
    asked = len(after.server.calls)
    await after.later(*no_projects(), minutes=30)
    assert len(after.server.calls) == asked
    assert len(await after.cards()) == 1


async def test_a_meeting_that_leaves_the_calendar_leaves_no_copy_of_its_notes(after: AfterMeetings) -> None:
    await after.let_see_drive()
    await after.connect()
    await after.ask("Notetaker")
    await after.end(MEETING)
    after.server.answers["open_notes"] = WORDS
    await after.later(*after.in_service(), minutes=5)
    kept = "SELECT count(*) FROM found_notes"
    assert (await after.desk.run(kept)).scalar_one() == 1
    await after.cancel(MEETING)
    await after.later(minutes=10)
    assert await after.searches() == [(MEETING, "none")]
    assert (await after.desk.run(kept)).scalar_one() == 0


async def test_what_you_only_link_is_read_where_it_is_and_kept_nowhere(after: AfterMeetings) -> None:
    await after.projects()
    await after.connect(links_only=True)
    await after.ask("Notetaker")
    await after.end(MEETING)
    after.server.answers["open_notes"] = f"{WORDS}\nThe zanzibar lamp stays."
    await after.later(*after.in_service(), *about(), minutes=5)
    assert await after.things() == THINGS
    source = (await after.desk.run("SELECT id, storage FROM sources")).one()
    assert source.storage == "reference"
    held = await after.read_source(source.id)
    assert "zanzibar" in held
    assert "zanzibar" not in str(
        (await after.desk.run("SELECT array_agg(s::text) FROM source_segments s")).scalar_one()
    )


async def test_two_requests_for_one_meeting_look_for_its_notes_once(after: AfterMeetings) -> None:
    await after.connect()
    await after.ask("Notetaker")
    await after.ask("Notetaker", who=ADA)
    await after.end(MEETING)
    after.server.answers["open_notes"] = WORDS
    await after.later(*after.in_service(), *no_projects(), minutes=5)
    assert len(await after.cards()) == 1


async def test_a_calendar_of_the_routine_leaves_out_the_meetings_of_the_others(after: AfterMeetings) -> None:
    await after.connect()
    main = (await after.desk.run("SELECT id FROM calendars WHERE main")).scalar_one()
    other = (await after.desk.run("SELECT id FROM calendars WHERE NOT main LIMIT 1")).scalar_one()
    await after.ask("Notetaker", calendar_id=str(other))
    await after.end(MEETING)
    assert await after.searches() == []
    # Tried by hand, it is for the meeting that ended before you asked
    await after.ask("Notetaker", calendar_id=str(main))
    assert await after.searches() == [(MEETING, "looking")]
