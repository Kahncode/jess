"""
The user a transaction acts for, and the instance's one user.

Every table with a `user_id` is protected by row-level security: the app account sees and writes only the rows of the
user its transaction is set to, and none while no user is set. The user is set once per transaction, by
`Database.transaction(user_id=...)`: for a request, from its sign-in session; for a job, from the transaction that
queued it.
"""

import uuid
from uuid import UUID

from sqlalchemy import insert, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.models import User

# The setting row-level security reads, through the database function `jess_user_id()`
USER_SETTING = "jess.user_id"

# Tables with a `user_id` that commands don't write, so the command layer doesn't record them: its own history and the
# event log it writes for each change set, the items' update log and the results of updates, of going back and of restore tests (history
# too, append-only), the time engine's schedule, its runs (`jess.db.time_models`), what each did, called and read (`jess.db.run_models`), your chats, whose
# words go for good with them (`jess.db.chat_models`), and the conditions' saved states, the secret inventory and
# its uses, which follow the vault (`jess.db.secret_models`), when each account was last read, the copy of its calendars,
# which follows the provider (`jess.db.calendar_models`), the journal of what Jess writes there (`jess.db.calendar_write_models`), the planner's runs and
# what it hasn't looked at yet or has already, the provider's models with their prices and what each call cost
# (`jess.db.model_models`), what you add until it is sorted, whose recording is gone once its text is there
# (`jess.db.capture_models`), what Jess keeps of your mail, which follows the provider (`jess.db.mail_models`), when you were in touch with whom, which follows both (`jess.db.contact_models`), how the interview about your writing goes and what you corrected in drafts (`jess.db.writing_models`), the devices that take notifications and what waits to reach one (`jess.db.push_models`), what became of each notification (`jess.db.notification_models`), and what sign-in and
# idempotency keep (passkeys are never undone: an undo would bring back one you removed). Every other table with a
# `user_id` is recorded, as tests/test_user_data.py checks
BOOKKEEPING_TABLES = frozenset(
    {
        "asked_tasks",
        # Where a project's files are in Drive, and who made each version there: what Google doesn't say
        "drive_folders",
        "drive_versions",
        # What a model said of events that may be time off
        "time_off_asks",
        "time_off_looks",
        "time_off_offers",
        # Found once both are there: a tie is no change to the reply, which can still be undone
        "auto_reply_ties",
        "look_backs",
        # What reads a measure by itself, and the goals one was thought of for: the engine's, beside the measures
        "measure_looks",
        "measure_proposals",
        "script_repairs",
        "users",
        "change_sets",
        "changes",
        "events",
        "item_events",
        "sessions",
        # The hash of an agent's key: an undo would bring back one you replaced or removed
        "agent_tokens",
        "passkeys",
        "push_subscriptions",
        "push_messages",
        "notifications",
        "app_notices",
        "idempotency_keys",
        "update_results",
        "go_backs",
        # Its test alone turns it on, never an undo
        "home_routes",
        "restore_tests",
        "wakes",
        "condition_states",
        "runs",
        "routine_runs",
        "routine_run_parts",
        # The routine's going on, or its pause, starts them anew
        "routine_watches",
        "routine_events",
        "run_events",
        "tool_calls",
        "run_sources",
        "run_reached",
        "skill_uses",
        "skill_checks",
        # Its files are no part of any undo
        "workspaces",
        "chats",
        "messages",
        # What was looked up to connect: the connection it becomes is yours to change, not this
        "found_connections",
        "message_pictures",
        "chat_items",
        "chat_cards",
        "handed_work",
        # The engine's, beside the tasks it is on: an undo of what it made leaves how it went
        "item_work",
        "task_research",
        "together_tasks",
        # So is what it looked at for work to offer
        "work_looks",
        "secrets",
        "secret_uses",
        "connection_reads",
        "calendar_events",
        "calendar_syncs",
        "calendar_writes",
        "plan_runs",
        "new_tasks",
        "seen_conflicts",
        "passed_times",
        # What was seen of your days, and what is learned from it: worked out again each night
        "finished_tasks",
        "day_times",
        "learned_ratios",
        "learned_capacities",
        # What your rules in your own words answered: asked again when it isn't there
        "rule_answers",
        "model_prices",
        "model_rests",
        "speech_models",
        "embedding_models",
        "voice_models",
        "tidied_pages",
        "captures",
        # A file you deleted can't come back, and its text comes from the file (`jess.db.source_models`). Of a segment, only
        # that its person became another is recorded (migration 0089)
        "sources",
        "kept_files",
        # The checks of the script library, and what runs read of it
        "library_checks",
        "library_reads",
        "library_looks",
        "source_segments",
        "source_reviews",
        # What was in a dump that is gone since (`jess.db.import_models`). Of a piece, only what was decided and what it
        # became is recorded (migration 0091)
        "imports",
        "import_apps",
        "import_files",
        "import_pieces",
        # Of a part, only your answer (migration 0111)
        "import_parts",
        # Where the writing of a script or a skill you kept is: what is to be written is told by the things you kept
        "import_makings",
        "cost_entries",
        "checked_texts",
        "mailboxes",
        "mail_labels",
        "mail_meetings",
        "mail_follows",
        "emails",
        "sorted_emails",
        "mail_drafts",
        "meeting_notes",
        # Which travel events were read for trips
        "trip_looks",
        # Which trips had your other tasks read: once each
        "trip_asks",
        "notes_searches",
        "found_notes",
        "notes_waits",
        "contacts_made",
        "offered_times",
        "people_lookbacks",
        "writing_interviews",
        "writing_questions",
        "writing_corrections",
        "writing_corrected_drafts",
    }
)


class UserAlreadyExistsError(Exception):
    def __init__(self) -> None:
        super().__init__("This instance already has its user: one instance has one user")


class NoUserError(RuntimeError):
    def __init__(self) -> None:
        super().__init__("No user is set for this transaction")


async def set_user(session: AsyncSession, user_id: UUID) -> None:
    """Act for this user until the transaction ends. Only once per transaction."""
    if await current_user(session) is not None:
        msg = "The transaction's user is already set: it is set once per transaction"
        raise RuntimeError(msg)
    await session.execute(text("SELECT set_config(:name, :value, true)"), {"name": USER_SETTING, "value": str(user_id)})


async def current_user(session: AsyncSession) -> UUID | None:
    value = (await session.execute(text("SELECT jess_user_id()"))).scalar_one()
    return value if value is None or isinstance(value, UUID) else UUID(str(value))


async def require_user(session: AsyncSession) -> UUID:
    if (user_id := await current_user(session)) is None:
        raise NoUserError
    return user_id


async def act_for_instance_user(session: AsyncSession) -> UUID | None:
    """
    Act for the instance's one user, for the admin API, the worker's loops and the send probe of the self-check alone.

    None before the user exists, with the first passkey.
    """
    user_id = (await session.execute(text("SELECT jess_instance_user()"))).scalar_one()
    if user_id is None:
        return None
    user_id = user_id if isinstance(user_id, UUID) else UUID(str(user_id))
    await set_user(session, user_id)
    return user_id


async def create_user(session: AsyncSession) -> UUID:
    """Create the instance's user and act for it in this transaction. A second user is refused."""
    user_id = uuid.uuid7()
    await set_user(session, user_id)
    try:
        async with session.begin_nested():
            await session.execute(insert(User).values(id=user_id))
    except IntegrityError as error:
        raise UserAlreadyExistsError from error
    return user_id
