"""
User data: row-level security on every table with a `user_id`, and writes only through the command layer.

The fixture fills every such table through the code that writes it. A table added later without a row here fails the
first test, so it can't go untested.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import LiteralString
from uuid import UUID

import psycopg
import pytest
from psycopg import sql
from psycopg.types.json import Jsonb
from sqlalchemy import insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.api import idempotency
from jess.chat.sending import NewChat, create_chat
from jess.commands import COMMANDS, Actor, execute, undo
from jess.commands.backups.going_back import ReportedGoBack, record_going_back
from jess.commands.backups.restore_test import ReportedRestoreTest, record_restore_test
from jess.commands.brain.in_runs import RunAtWork
from jess.commands.brain.provenance import note_source
from jess.commands.calendars import journal
from jess.commands.calendars.reading import EventsRead, period_to_copy
from jess.commands.calendars.saving import save_events
from jess.commands.calendars.writes import Noted, WritableCalendar
from jess.commands.connections.commands import SaveCalendars
from jess.commands.connections.reading import mark_read
from jess.commands.costs.ledger import Purpose, reserve
from jess.commands.free_times.offers import note_offer
from jess.commands.items.create import example_item
from jess.commands.items.log import EntryKind, write_to_log
from jess.commands.layer import OUTSIDE_THE_COMMAND_LAYER, ChangeSetRow, record_failure, recording
from jess.commands.models.listing import keep_listed
from jess.commands.models.roles import Role
from jess.commands.people.looking_back import queue_looking_back
from jess.commands.planning.starting import start_replan
from jess.commands.runs.events import add_event
from jess.commands.runs.leases import NewRun, RunKind, open_run
from jess.commands.scheduling.spans import Span
from jess.commands.secrets.recording import record_secret_events
from jess.commands.spaces import CreateSpace, list_spaces
from jess.commands.updates.results import ReportedResult, record_result
from jess.db.connection_models import CalendarRow
from jess.db.database import Database
from jess.db.model_models import EmbeddingModel, SpeechModel
from jess.db.run_models import RunReached, ToolCall
from jess.db.user import BOOKKEEPING_TABLES, UserAlreadyExistsError, create_user, current_user, require_user
from jess.jobs import defer, job
from jess.providers.events import CalendarEvent, EventStatus, ReadEvents
from jess.providers.writing import EventContent
from jess.settings import JessSettings
from jess.tools.loaded import Loaded, record_sources
from jess.worker.main import run_worker
from shared.approval_contract import Action
from tests.conftest import ScratchDatabase, signed_in_token
from tests.filling_commands import FILLING_COMMANDS
from tests.mail_rows import fill_mail
from tests.secrets_service import FakeVault, added, used
from tests.source_rows import fill_sources
from tests.writing_desk import fill_writing

USER_TABLES: LiteralString = """
    SELECT table_name::text FROM information_schema.columns
    WHERE table_schema = 'public' AND column_name = 'user_id'
    UNION SELECT 'users'
"""
RECORDED_TABLES: LiteralString = """
    SELECT c.relname::text FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid WHERE t.tgname = 'record_change'
"""
PLANNING_ROWS: list[LiteralString] = [
    "INSERT INTO measures (id, user_id, item_id, name, method) VALUES (uuidv7(), jess_user_id(), :item, 'km', 'asked')",
    (
        "INSERT INTO measure_readings (id, user_id, measure_id, value, read_at)"
        " SELECT uuidv7(), jess_user_id(), id, 6.5, now() FROM measures"
    ),
    "INSERT INTO seen_conflicts (id, user_id, key, until) SELECT uuidv7(), jess_user_id(), 'a', now() FROM items WHERE id = :item",
    (
        "INSERT INTO passed_times (id, user_id, item_id, block_id, day, starts_at, ends_at, event_there)"
        " VALUES (uuidv7(), jess_user_id(), :item, uuidv7(), '2027-01-04', now(), now() + interval '1 hour', false)"
    ),
    "INSERT INTO blocks (id, user_id, item_id, kind, on_date) VALUES (uuidv7(), jess_user_id(), :item, 'work', '2027-01-04')",
]
KEYS: LiteralString = """
    SELECT a.attname::text FROM pg_index i JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey)
    WHERE i.indrelid = %s::regclass AND i.indisprimary
"""
# Those the database computes are written by nobody
GENERATED: LiteralString = "SELECT attname::text FROM pg_attribute WHERE attgenerated <> ''"


async def fill(session: AsyncSession) -> None:
    """A row in every table of user data, written as Jess writes them."""
    for name in FILLING_COMMANDS:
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
    await fill_planning_tables(session, item.id)
    await fill_run_tables(session, item.id)
    await fill_writing(session)
    await start_replan(session)
    await reserve(session, Purpose(Role.CHAT), "example/large", Decimal("0.01"), typed=False)
    await keep_listed(
        session, SpeechModel, [{"model": "example/ear", "name": "Ear", "second_price": Decimal("0.00001")}]
    )
    finder = {"model": "example/finder", "name": "Finder", "read_price": Decimal("0.00001")}
    await keep_listed(session, EmbeddingModel, [finder])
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
    undone = ReportedGoBack(id=uuid.uuid7(), action=Action.UNDO, outcome="done", happened_at=happened_at)
    await record_going_back(session, undone)
    tested = ReportedRestoreTest(id=uuid.uuid7(), outcome="passed", happened_at=happened_at)
    await record_restore_test(session, tested)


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
    await create_chat(session, NewChat(text="Run 10 km", item_ids=[item_id]))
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


def _tables(connection: psycopg.Connection, query: LiteralString) -> set[str]:
    return {name for (name,) in connection.execute(query)}


@pytest.fixture
async def filled(migrated_database: ScratchDatabase, database: Database, user_id: UUID) -> ScratchDatabase:
    async with database.transaction(user_id=user_id) as session:
        await fill(session)
    return migrated_database


@pytest.fixture
def app_connection(filled: ScratchDatabase) -> Iterator[psycopg.Connection]:
    with psycopg.connect(filled.app_url.render_as_string(hide_password=False)) as connection:
        yield connection


def _refused(connection: psycopg.Connection, statement: sql.Composed, params: tuple = ()) -> bool:
    """Whether the statement is refused, or changes no row."""
    try:
        with connection.transaction():
            return connection.execute(statement, params).rowcount == 0
    except psycopg.errors.InsufficientPrivilege:
        return True


def test_the_app_account_reads_and_writes_no_row_of_another_user(
    filled: ScratchDatabase, app_connection: psycopg.Connection
) -> None:
    with filled.owner_connection() as owner:
        tables = _tables(owner, USER_TABLES)
        rows = {
            t: owner.execute(sql.SQL("SELECT to_jsonb(t) FROM {} t LIMIT 1").format(sql.Identifier(t))).fetchone()
            for t in tables
        }
        keys = {t: owner.execute(KEYS, (t,)).fetchone() for t in tables}
        computed = _tables(owner, GENERATED)
    assert [t for t, row in rows.items() if row is None] == [], "fill() must write a row in every table of user data"
    # With no user, then as another one, on the same rows: filling every table is slow
    for user in (None, uuid.uuid4()):
        if user:
            app_connection.execute("SELECT set_config('jess.user_id', %s, false)", (str(user),))
        seen, written = {}, {}
        for table in sorted(tables):
            name, (key,) = sql.Identifier(table), (sql.Identifier(keys[table][0]),)  # pyright: ignore[reportOptionalSubscript]
            seen[table] = app_connection.execute(sql.SQL("SELECT count(*) FROM {}").format(name)).fetchone()
            row = rows[table][0]  # pyright: ignore[reportOptionalSubscript]
            columns = sql.SQL(", ").join(sql.Identifier(each) for each in row if each not in computed)
            added = sql.SQL("INSERT INTO {0} ({1}) SELECT {1} FROM jsonb_populate_record(NULL::{0}, %s::jsonb)")
            written[table] = [
                _refused(app_connection, sql.SQL("UPDATE {} SET {} = {}").format(name, key, key)),
                _refused(app_connection, sql.SQL("DELETE FROM {}").format(name)),
                _refused(app_connection, added.format(name, columns), (Jsonb(row),)),
            ]
        assert seen == dict.fromkeys(tables, (0,)), f"for {user}"
        assert written == {table: [True, True, True] for table in tables}, f"for {user}"


def test_every_table_with_a_user_id_is_recorded_by_the_command_layer_or_bookkeeping(
    migrated_database: ScratchDatabase,
) -> None:
    with migrated_database.owner_connection() as owner:
        user_tables, recorded = _tables(owner, USER_TABLES), _tables(owner, RECORDED_TABLES)
    assert recorded == user_tables - BOOKKEEPING_TABLES


def test_a_write_outside_the_command_layer_is_refused(
    filled: ScratchDatabase, app_connection: psycopg.Connection, user_id: UUID
) -> None:
    app_connection.execute("SELECT set_config('jess.user_id', %s, false)", (str(user_id),))
    with filled.owner_connection() as owner:
        recorded = _tables(owner, RECORDED_TABLES)
        keys = {t: owner.execute(KEYS, (t,)).fetchone()[0] for t in recorded}  # pyright: ignore[reportOptionalSubscript]
    refused = []
    for table in sorted(recorded):
        key = sql.Identifier(keys[table])
        try:
            with app_connection.transaction():
                app_connection.execute(sql.SQL("UPDATE {} SET {} = {}").format(sql.Identifier(table), key, key))
        except psycopg.DatabaseError as error:
            if error.sqlstate == OUTSIDE_THE_COMMAND_LAYER:
                refused.append(table)
    assert refused == sorted(recorded)


async def test_one_instance_has_one_user(database: Database, user_id: UUID) -> None:  # noqa: ARG001
    with pytest.raises(UserAlreadyExistsError):
        async with database.transaction() as session:
            await create_user(session)


@job(name="tests.create_space")
async def create_space_in_a_job(session: AsyncSession, name: str) -> None:
    await execute(session, CreateSpace(name=name), actor=Actor.JESS)


async def test_a_job_acts_for_the_user_who_queued_it(database: Database, settings: JessSettings, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        await defer(session, create_space_in_a_job, name="From a job")

    await run_worker(settings, wait=False, install_signal_handlers=False)

    async with database.transaction(user_id=user_id) as session:
        assert [space.name for space in await list_spaces(session)] == ["From a job"]
    async with database.transaction() as session:
        assert await current_user(session) is None
