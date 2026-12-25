"""
The command layer (tech §2.1): every write of user data is a command, recorded as one change set.

A command is a typed, frozen model with an `apply` that writes, in the caller's transaction. `execute` runs it inside a
savepoint, with the change set named in the transaction's `jess.change_set_id`: the database's trigger
(`jess_record_change`) records each row's values before and after, and refuses a write to a recorded table while no
change set is named. Then the change set itself is written, with its actor, summary and space. A command that raises
leaves nothing: its savepoint rolls back.

In a transaction of a model's or an agent's run (`jess.db.fencing`), a command is refused once the run's token isn't
current, or when it isn't one the run may use, and every command of the run writes to one change set, undone together.

Each command declares an `example`, which sets up what it needs and returns one to run: a test runs every registered
command, undoes it and compares the database with the start.
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, ClassVar, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import Text, case, func, literal, literal_column, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.fencing import check_fence, fence_of
from jess.db.models import Change, ChangeSet
from jess.db.user import require_user

# The transaction settings the triggers read: the change set a write belongs to, and who acts
CHANGE_SET_SETTING = "jess.change_set_id"
ACTOR_SETTING = "jess.actor"
SUMMARY_MAX_LENGTH = 500
# The SQLSTATE of a write the trigger refused because no command runs
OUTSIDE_THE_COMMAND_LAYER = "JS001"


class Actor(StrEnum):
    YOU = "you"
    JESS = "jess"
    SYSTEM = "system"


class CommandError(Exception):
    """A command, or an undo, refused: nothing was written. `code` and `details` are what the API answers."""

    status: ClassVar[int] = 409
    code: ClassVar[str] = "refused"

    def details(self) -> dict[str, Any]:
        return {}


class NotFoundError(CommandError):
    status = 404
    code = "not_found"


class RuleBrokenError(CommandError):
    """
    The database refused what the command, or the undo, would leave: a rule it keeps across rows, named in `rule`.

    Such as an item inside itself (`parent_loop`), or an item outside its parent's space (`parent_space`).
    """

    code = "rule_broken"

    def __init__(self, rule: str, message: str) -> None:
        super().__init__(message)
        self.rule = rule

    def details(self) -> dict[str, Any]:
        return {"rule": self.rule}


class NotForRunsError(CommandError):
    """A run asked for a command that isn't among its own: it changes something only you may."""

    status = 403
    code = "not_for_runs"

    def __init__(self, command: str | None) -> None:
        super().__init__(f"A run can't do this by itself: {command or 'a write with no command'}")


# The database's own keys that hold a rule, by name: the rule the API names
_RULE_KEYS = {
    "fk_items_parent_id_items": ("parent_space", "An item is always in its parent's space"),
    "fk_items_place_id_places": ("known_place", "An item's place stays while an item happens there"),
}


@dataclass(frozen=True)
class Done[T]:
    """What a command did: its plain-language summary, its space, and the value it gives back."""

    summary: str
    value: T
    space_id: UUID | None = None


@dataclass(frozen=True)
class Executed[T]:
    """The recorded change set and its summary, None when the command changed nothing, and the command's value."""

    change_set_id: UUID | None
    value: T
    summary: str | None = None


COMMANDS: dict[str, type[Command[Any]]] = {}


class Command[T](BaseModel):
    """A typed command. A subclass sets `command`, its unique and stable name, and implements `apply` and `example`."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    command: ClassVar[str]
    # In a run, a change set of its own, apart from its turn's: a question to you, which undoing the turn leaves there
    apart: ClassVar[bool] = False
    # It records what happened outside Jess, which putting the rows back wouldn't take back: no undo
    final: ClassVar[bool] = False

    @classmethod
    def __pydantic_init_subclass__(cls, **kwargs: Any) -> None:  # noqa: ANN401
        super().__pydantic_init_subclass__(**kwargs)
        if "command" not in cls.__dict__:
            return  # a parametrised base, such as Command[Space]
        if "example" not in cls.__dict__ or "apply" not in cls.__dict__:
            msg = f"The command {cls.command} must implement apply and example"
            raise TypeError(msg)
        if cls.command in COMMANDS:
            msg = f"Two commands are named {cls.command}"
            raise TypeError(msg)
        COMMANDS[cls.command] = cls

    async def apply(self, session: AsyncSession) -> Done[T]:
        raise NotImplementedError

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        """Set up what the command needs, through other commands, and return one to run."""
        raise NotImplementedError


@dataclass
class ChangeSetRow:
    """A change set to write once its block ran: the block may still set its summary and space."""

    actor: Actor
    summary: str
    command: str | None = None
    space_id: UUID | None = None
    undoes: UUID | None = None
    failure: str | None = None
    id: UUID = field(default_factory=uuid.uuid7)
    # A run's turn: the change set may be there already, and says more from now on
    of_turn: bool = False
    # Set by `recording` once the block ran: False when the block changed nothing, so no change set was written
    recorded: bool = False


async def _name_change_set(session: AsyncSession, change_set_id: UUID | None, actor: Actor | None) -> None:
    await session.execute(
        text("SELECT set_config(:name, :value, true), set_config(:actor_name, :actor, true)"),
        {
            "name": CHANGE_SET_SETTING,
            "value": "" if change_set_id is None else str(change_set_id),
            "actor_name": ACTOR_SETTING,
            "actor": "" if actor is None else actor.value,
        },
    )


async def check_rules(session: AsyncSession) -> None:
    """
    Check now the rules the database checks at commit: those spanning rows, such as an item never inside itself.

    A command may break one on the way, never at its end: `recording` calls this before it ends, so a broken rule
    refuses the command, in its savepoint, and never fails the commit.
    """
    try:
        await session.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
    except DBAPIError as error:
        diag = getattr(error.orig, "diag", None)
        state = getattr(error.orig, "sqlstate", None) or ""
        if state.startswith("JS") and diag is not None and diag.message_hint:
            raise RuleBrokenError(diag.message_hint, diag.message_primary or "") from error
        if diag is not None and (rule := _RULE_KEYS.get(diag.constraint_name or "")):
            raise RuleBrokenError(*rule) from error
        raise
    await session.execute(text("SET CONSTRAINTS ALL DEFERRED"))


@asynccontextmanager
async def recording(session: AsyncSession, row: ChangeSetRow) -> AsyncIterator[ChangeSetRow]:
    """
    Record the block's writes in a change set, then write it, unless nothing changed.

    All in a savepoint: if the block raises, nothing stays, the change set's name included.
    """
    user_id = await require_user(session)
    await _enter_run(session, row)
    current = (
        await session.execute(text("SELECT current_setting(:name, true)"), {"name": CHANGE_SET_SETTING})
    ).scalar()
    if current:
        msg = "A command runs inside another: each command is its own change set"
        raise RuntimeError(msg)
    async with session.begin_nested():
        before = await _written(session, row.id)
        await _name_change_set(session, row.id, row.actor)
        yield row
        await _name_change_set(session, None, None)
        if await _written(session, row.id) != before:
            await _write_change_set(session, user_id, row)
            row.recorded = True
        await check_rules(session)


async def _enter_run(session: AsyncSession, row: ChangeSetRow) -> None:
    """In a run's transaction: refuse what the run may not do, and write to the change set of its turn."""
    if (fence := fence_of(session)) is None:
        return
    await check_fence(session)
    if fence.commands is not None and (row.command not in fence.commands or row.undoes is not None):
        raise NotForRunsError(row.command)
    apart = row.command is not None and COMMANDS[row.command].apart
    if fence.change_set_id is not None and not apart:
        row.id, row.of_turn = fence.change_set_id, True


async def _written(session: AsyncSession, change_set_id: UUID) -> list[str]:
    """What the change set holds, each change with the write that left it: a write of the same row leaves another."""
    mark = Change.id.cast(Text) + literal(":") + literal_column("xmin").cast(Text)
    query = select(mark).where(Change.change_set_id == change_set_id).order_by(Change.id)
    return list((await session.execute(query)).scalars())


async def _write_change_set(session: AsyncSession, user_id: UUID, row: ChangeSetRow) -> None:
    new = insert(ChangeSet).values(
        id=row.id,
        user_id=user_id,
        actor=row.actor.value,
        command=row.command,
        summary=row.summary[:SUMMARY_MAX_LENGTH],
        space_id=row.space_id,
        undoes=row.undoes,
        failure=row.failure,
    )
    if not row.of_turn:
        await session.execute(new)
        return
    # It says all the turn did, once each
    said = func.strpos(ChangeSet.summary, new.excluded.summary) > 0
    summary = case((said, ChangeSet.summary), else_=ChangeSet.summary + "; " + new.excluded.summary)
    same_space = ChangeSet.space_id == new.excluded.space_id
    values = {"summary": func.left(summary, SUMMARY_MAX_LENGTH), "space_id": case((same_space, ChangeSet.space_id))}
    await session.execute(new.on_conflict_do_update(index_elements=[ChangeSet.id], set_=values))


async def execute[T](session: AsyncSession, command: Command[T], *, actor: Actor) -> Executed[T]:
    """Run a command in the session's transaction and record it as one change set, for the transaction's user."""
    async with recording(session, ChangeSetRow(actor=actor, summary="", command=command.command)) as row:
        done = await command.apply(session)
        # Known once the command ran: the change set is written after it
        row.summary, row.space_id = done.summary, done.space_id
    if not row.recorded:
        return Executed(change_set_id=None, value=done.value)
    return Executed(change_set_id=row.id, value=done.value, summary=row.summary[:SUMMARY_MAX_LENGTH])


async def record_failure(
    session: AsyncSession, *, actor: Actor, summary: str, failure: str, space_id: UUID | None = None
) -> UUID:
    """Record something that failed, for Activity: a change set with no changes, never undoable."""
    user_id = await require_user(session)
    row = ChangeSetRow(actor=actor, summary=summary, space_id=space_id, failure=failure)
    await _write_change_set(session, user_id, row)
    return row.id


async def record_entry(
    session: AsyncSession, *, actor: Actor, summary: str, space_id: UUID | None = None, entry_id: UUID | None = None
) -> UUID:
    """
    Record, for Activity, a write to history that is never undone: a change set with no changes.

    Such as a note in an item's update log, which is append-only (`jess.commands.items.log`). `entry_id` is the
    entry's, for something that has an id already and is recorded once; a new one otherwise.
    """
    user_id = await require_user(session)
    row = ChangeSetRow(actor=actor, summary=summary, space_id=space_id, id=entry_id or uuid.uuid7())
    await _write_change_set(session, user_id, row)
    return row.id
