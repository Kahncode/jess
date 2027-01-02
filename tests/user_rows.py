"""A row in every table of user data, written by the code that writes it in Jess."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import LiteralString
from uuid import UUID

from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.api import idempotency
from jess.chat.sending import NewChat, create_chat
from jess.commands import COMMANDS, Actor, execute, undo
from jess.commands.backups.going_back import ReportedGoBack, record_going_back
from jess.commands.backups.restore_test import ReportedRestoreTest, record_restore_test
from jess.commands.brain.in_runs import RunAtWork
from jess.commands.brain.provenance import note_source
from jess.commands.brain.recorded import brain_files, in_files
from jess.commands.calendars import journal
from jess.commands.calendars.reading import EventsRead, period_to_copy
from jess.commands.calendars.saving import save_events
from jess.commands.calendars.writes import Noted, WritableCalendar
from jess.commands.connections.commands import SaveCalendars
from jess.commands.connections.reading import mark_read
from jess.commands.costs.ledger import Purpose, reserve
from jess.commands.free_times.offers import note_offer
from jess.commands.home_route.state import turn_on
from jess.commands.items.create import example_item
from jess.commands.items.log import EntryKind, write_to_log
from jess.commands.layer import ChangeSetRow, record_failure, recording
from jess.commands.mcp.finding.rows import add_found
from jess.commands.models.listing import keep_listed
from jess.commands.models.roles import Role
from jess.commands.people.looking_back import queue_looking_back
from jess.commands.planning.starting import start_replan
from jess.commands.runs.events import add_event
from jess.commands.runs.leases import NewRun, RunKind, open_run
from jess.commands.scheduling.spans import Span
from jess.commands.secrets.recording import record_secret_events
from jess.commands.spaces import CreateSpace
from jess.commands.tidying.looking import digests, note_looked_at
from jess.commands.updates.results import ReportedResult, record_result
from jess.db.chat_models import Chat, HandedWork
from jess.db.connection_models import CalendarRow
from jess.db.item_work_models import ItemWork
from jess.db.model_models import EmbeddingModel, SpeechModel, VoiceModel
from jess.db.research_models import TaskResearch
from jess.db.run_models import RunReached, ToolCall
from jess.db.together_models import TogetherTask
from jess.db.user import require_user
from jess.providers.events import CalendarEvent, EventStatus, ReadEvents
from jess.providers.writing import EventContent
from jess.tools.loaded import Loaded, record_sources
from shared.approval_contract import Action
from tests.conftest import signed_in_token
from tests.home_desk import COMPUTER
from tests.import_desk import fill_imports
from tests.mail_rows import fill_mail
from tests.pace_rows import PACE_ROWS
from tests.push_desk import fill_push
from tests.secrets_service import FakeVault, added, used
from tests.source_rows import fill_sources, fill_workspace
from tests.trips_desk import READ_FOR_TRIPS
from tests.writing_desk import fill_writing

# Commands whose examples together write in every table that a command writes: running all of them takes ten times longer,
# and `tests/test_commands.py` runs each one. For a new table, add one that writes in it
FILLING = [
    "agents.note_work",
    "agreement.save_soul",
    "backups.delete_old",
    "blocks.follow_google",
    "brain.ask_which",
    "notifications.less",
    "calendars.keep_jess_calendar",
    "captures.skip",
    "captures.sort",
    "code.allow_host",
    "connections.look_back",
    "costs.set_limit",
    "effects.ask_again",
    "effects.decline",
    "injection.answer",
    "items.note_area",
    "items.set_hours",
    "items.split",
    "library.keep",
    "library.keep_draft",
    "skills.merge",
    "mail.close_meeting",
    "mail.correct",
    "mail.record_move",
    "mcp.add_api",
    "measures.add_reading",
    "mcp.add_local",
    "mcp.save_tools",
    "models.set_role",
    "onboarding.raise_news",
    "own_events.record_told",
    "people.add_address",
    "people.ask_in_touch",
    "people.claim_address",
    "plan.write",
    "reviews.keep",
    "reviews.keep_time",
    "reviews.say_how_it_went",
    "routines.keep",
    "routines.turn_on",
    "send_list.leave",
    "series.advance",
    "settings.change",
    "slow_burn.leave_alone",
    "travel.change_rules",
    "travel.follow_google",
    "trust.set_rule",
    "updates.offer",
    "work.offer",
    "workspaces.more_room",
    "writing.add_part",
    "holidays.leave_out",
    "holidays.set_calendar",
    "holidays.work",
    "time_off.record",
    "trips.hold",  # last: the project its trip makes would be one of the review's above
]

# What a run read of the library, which its tools note
_READ: LiteralString = (
    "INSERT INTO library_reads (run_id, path, user_id, version)"
    " SELECT id, 'library/shared/dates.py', user_id, repeat('a', 40) FROM runs LIMIT 1"
)
# And of the skills: a use, and an example that was checked
_SKILLS: list[LiteralString] = [
    "INSERT INTO skill_uses (run_id, skill, user_id) SELECT id, 'theme', user_id FROM runs LIMIT 1",
    "INSERT INTO skill_checks (id, user_id, digest, passed) VALUES (uuidv7(), jess_user_id(), repeat('a', 64), true)",
    # And what the weekly upkeep looked at
    (
        "INSERT INTO library_looks (id, user_id, kind, name, digest)"
        " VALUES (uuidv7(), jess_user_id(), 'skill', 'theme', repeat('a', 64))"
    ),
]
# The state of a task that was looked at for work to offer
_LOOKED: LiteralString = (
    "INSERT INTO work_looks (id, user_id, item_id, words, seen_at) VALUES (uuidv7(), jess_user_id(), :item, '', now())"
)
# What Jess learns from its work: a script that broke, a task asked for in a chat, and a chat looked back on
_LEARNED: list[LiteralString] = [
    (
        "INSERT INTO script_repairs (id, user_id, script, version, digest, state, run_id)"
        " SELECT uuidv7(), user_id, 'total', repeat('a', 40), repeat('0', 64), 'mended', id FROM runs LIMIT 1"
    ),
    (
        "INSERT INTO asked_tasks (id, user_id, task_id, run_id, chat_id, said, words, steps)"
        " SELECT uuidv7(), c.user_id, uuidv7(), r.id, c.id, 'Add these up', '{add}', '{items_read}'"
        " FROM chats c, runs r LIMIT 1"
    ),
    "INSERT INTO look_backs (id, user_id, chat_id, run_id) SELECT uuidv7(), c.user_id, c.id, r.id FROM chats c, runs r LIMIT 1",
]
PLANNING_ROWS: list[LiteralString] = [
    "INSERT INTO time_off_looks (id, user_id, calendar_id, event_id, title) VALUES (uuidv7(), jess_user_id(), 'a', 'b', 'c')",
    "INSERT INTO time_off_offers (time_off_id, user_id) VALUES (uuidv7(), jess_user_id())",
    "INSERT INTO time_off_asks (id, user_id, item_id, words, title) VALUES (uuidv7(), jess_user_id(), :item, 'calls', 'Call')",
    "INSERT INTO time_off_yeses (id, user_id, item_id, starts_at, ends_at) VALUES (uuidv7(), jess_user_id(), :item, now(), now() + interval '1 hour')",
    # What a rule in your own words answered, kept by the plan that asked it
    "INSERT INTO rule_answers (user_id, digest, answers) SELECT user_id, repeat('0', 64), '{}' FROM items WHERE id = :item",
    "INSERT INTO seen_conflicts (id, user_id, key, until) VALUES (uuidv7(), jess_user_id(), 'a', now())",
    (
        "INSERT INTO passed_times (id, user_id, item_id, block_id, day, starts_at, ends_at, event_there)"
        " VALUES (uuidv7(), jess_user_id(), :item, uuidv7(), '2027-01-04', now(), now() + interval '1 hour', false)"
    ),
    "INSERT INTO blocks (id, user_id, item_id, kind, on_date) VALUES (uuidv7(), jess_user_id(), :item, 'work', '2027-01-04')",
    *PACE_ROWS,
]
# What reads a measure by itself, and a goal one was thought of for, which no command writes
_GOALS: list[LiteralString] = [
    "INSERT INTO measure_looks (measure_id, user_id, made_for, state) SELECT id, user_id, '', '{}' FROM measures",
    "INSERT INTO measure_proposals (item_id, user_id, run_id) SELECT i.id, i.user_id, r.id FROM items i, runs r LIMIT 1",
]


async def fill(session: AsyncSession) -> None:
    """A row in every table of user data, written as Jess writes them."""
    for name in FILLING:
        await execute(session, await COMMANDS[name].example(session), actor=Actor.YOU)
    undone = await execute(session, CreateSpace(name="Undone"), actor=Actor.YOU)
    assert undone.change_set_id is not None
    await undo(session, undone.change_set_id, actor=Actor.YOU)
    await record_failure(session, actor=Actor.JESS, summary="Couldn't read a calendar", failure="Signed out")
    await fill_calendar(session)
    await fill_writes(session, undone.change_set_id)
    item = await example_item(session, "Run 10 km")
    await write_to_log(session, item.id, EntryKind.NOTE, "6.5 km, slow but fine.", actor=Actor.YOU)
    await fill_sources(session, item.id)
    await fill_workspace(session, item.id)
    await fill_imports(session)
    await fill_planning_tables(session, item.id)
    await fill_run_tables(session, item.id)
    await session.execute(text(_LOOKED), {"item": item.id})
    for statement in (_READ, *READ_FOR_TRIPS, *_SKILLS, *_LEARNED, *_GOALS):
        await session.execute(text(statement))
    await fill_writing(session)
    await fill_push(session)
    await start_replan(session)
    await reserve(session, Purpose(Role.CHAT), "example/large", Decimal("0.01"), typed=False)
    await keep_listed(
        session, SpeechModel, [{"model": "example/ear", "name": "Ear", "second_price": Decimal("0.00001")}]
    )
    finder = {"model": "example/finder", "name": "Finder", "read_price": Decimal("0.00001")}
    await keep_listed(session, EmbeddingModel, [finder])
    sayer = {"model": "cedar/sayer", "name": "Sayer", "character_price": 1, "second_price": 0, "voices": ["anna"]}
    await keep_listed(session, VoiceModel, [sayer])
    await turn_on(session, COMPUTER, "203.0.113.7", "198.51.100.4")
    await signed_in_token(session)
    stored = idempotency.StoredResponse(200, "application/json", b"{}")
    await idempotency.store(session, "key", b"request", stored)
    await record_secret_events(session, FakeVault([added(user := await require_user(session)), used(user)]))
    happened_at = datetime(2026, 12, 20, 3, 2, tzinfo=UTC)
    await record_result(
        session,
        ReportedResult(
            id=uuid.uuid7(), outcome="updated", version="0.2.0", from_version="0.1.0", happened_at=happened_at
        ),
    )
    undone = {"action": Action.UNDO, "outcome": "done"}
    await record_going_back(session, ReportedGoBack(id=uuid.uuid7(), happened_at=happened_at, **undone))
    await record_restore_test(session, ReportedRestoreTest(id=uuid.uuid7(), outcome="passed", happened_at=happened_at))


async def fill_calendar(session: AsyncSession) -> None:
    """An account that was read, with an event in its calendar, and the Jess calendar."""
    account = await SaveCalendars.example(session)
    await execute(session, account, actor=Actor.JESS)
    await mark_read(session, account.connection_id)
    query = select(CalendarRow).where(CalendarRow.connection_id == account.connection_id)
    calendar = (await session.execute(query)).scalar_one()
    now = datetime(2026, 12, 24, tzinfo=UTC)
    event = CalendarEvent(
        external_id="dentist", starts_at=now, ends_at=now, busy=True, status=EventStatus.CONFIRMED, etag=""
    )
    read = EventsRead(ReadEvents(events=(event,), token="1"), whole=period_to_copy(now))  # noqa: S106
    await save_events(session, calendar, read, frozenset(), now)
    noted = "INSERT INTO meeting_notes (event_id, user_id, digest, run_id, tries)"
    await session.execute(text(f"{noted} SELECT id, user_id, repeat('0', 64), id, 1 FROM calendar_events"))  # noqa: S608 - no input
    await fill_mail(session, account.connection_id, now)
    await queue_looking_back(session, now)
    await note_offer(session, [uuid.uuid7()], [Span(now, now + timedelta(hours=1))], now)


async def fill_writes(session: AsyncSession, change_set_id: UUID) -> None:
    """A write in a calendar, recorded with a change set."""
    at = datetime(2026, 12, 24, 9, tzinfo=UTC)
    content = EventContent(item_id=uuid.uuid7(), title="Outline", starts_at=at, ends_at=at)
    calendar = WritableCalendar("1001", "jess", main=False)
    write = Noted(uuid.uuid7(), calendar, "block", None, content, None)
    # In a transaction of its own, which waits for no row of this one
    await journal.note(session, [write], at)
    await journal.close_done(session, change_set_id, {write.id: "1"}, at)


async def fill_planning_tables(session: AsyncSession, item_id: UUID) -> None:
    """A row in each table no command writes yet (M2 and later), written as a command would."""
    async with recording(session, ChangeSetRow(actor=Actor.YOU, summary="Planned")):
        for statement in PLANNING_ROWS:
            await session.execute(text(statement), {"item": item_id})


async def fill_run_tables(session: AsyncSession, item_id: UUID) -> None:
    """A run with what it did, written as its executor would, in transactions of its own."""
    run_id = await open_run(session, NewRun(RunKind.AGENT, "chat"))
    await create_chat(session, FakeVault([]), NewChat(text="Run 10 km", item_ids=[item_id]))
    await add_found(session, "Connect my Ledger")
    watch = "INSERT INTO routine_watches (routine_id, user_id, since, watches) SELECT id, user_id, now(), '' FROM made_routines"
    event = "INSERT INTO routine_events (id, user_id, routine_id, key, row) SELECT uuidv7(), user_id, id, '', '{}' FROM made_routines"
    for each in (watch, event):
        await session.execute(text(each))
    picture = "INSERT INTO message_pictures (id, user_id, message_id, media_type, content)"
    await session.execute(text(f"{picture} SELECT uuidv7(), user_id, id, 'image/png', ''::bytea FROM messages LIMIT 1"))  # noqa: S608 - no input
    await add_event(session, run_id, "status", {"status": "running"})
    call = {"user_id": await require_user(session), "run_id": run_id, "tool": "items_read", "arguments": {}}
    await session.execute(insert(ToolCall).values(id=uuid.uuid7(), status="running", **call))
    asked = {"at": datetime.now(UTC), "host": "example.com", "method": "GET", "result": "reached", "status": 200}
    owned = {"user_id": call["user_id"], "run_id": run_id}
    await session.execute(insert(RunReached).values(id=uuid.uuid7(), **owned, **asked))
    await record_sources(session, run_id, Loaded(items={item_id}))
    async with recording(session, ChangeSetRow(actor=Actor.JESS, summary="Remembered a fact")):
        await note_source(
            session, "people/Marta.md", "Prefers email", (RunAtWork(run_id, tainted=False, chat_id=None), None)
        )
    chat_id = (await session.execute(select(Chat.id).limit(1))).scalar_one()
    card = "INSERT INTO chat_cards (id, user_id, chat_id, decision_id)"
    await session.execute(text(f"{card} SELECT uuidv7(), user_id, :chat, id FROM decisions LIMIT 1"), {"chat": chat_id})  # noqa: S608 - no input
    work = {"user_id": call["user_id"], "chat_id": chat_id, "run_id": run_id}
    await session.execute(insert(HandedWork).values(id=uuid.uuid7(), title="Skis", task="Compare", makes="It", **work))
    at_work = {"user_id": call["user_id"], "item_id": item_id, "run_id": run_id, "state": "working"}
    await session.execute(insert(ItemWork).values(id=uuid.uuid7(), **at_work))
    await session.execute(insert(TogetherTask).values(id=uuid.uuid7(), user_id=call["user_id"], item_id=item_id))
    looked = {**owned, "item_id": item_id, "for_day": date(2026, 12, 25), "digest": "-"}
    await session.execute(insert(TaskResearch).values(id=uuid.uuid7(), **looked))
    pages = await in_files(brain_files(session).pages)
    await note_looked_at(session, digests(pages))
