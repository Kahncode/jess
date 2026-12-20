"""
The command layer (tech §2.1): every write of user data is a command, recorded as one change set.

A command is a typed, frozen model with an `apply` that writes, in the caller's transaction. `execute` runs it inside a
savepoint, with the change set named in the transaction's `jess.change_set_id`: the database's trigger
(`jess_record_change`) records each row's values before and after, and refuses a write to a recorded table while no
change set is named. Then the change set itself is written, with its actor, summary and space. A command that raises
leaves nothing: its savepoint rolls back.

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
from sqlalchemy import func, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.models import Change, ChangeSet
from jess.db.user import require_user

# The transaction setting the trigger reads: the change set a write belongs to
CHANGE_SET_SETTING = "jess.change_set_id"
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


@dataclass(frozen=True)
class Done[T]:
    """What a command did: its plain-language summary, its space, and the value it gives back."""

    summary: str
    value: T
    space_id: UUID | None = None


@dataclass(frozen=True)
class Executed[T]:
    """The recorded change set, None when the command changed nothing, and the command's value."""

    change_set_id: UUID | None
    value: T


COMMANDS: dict[str, type[Command[Any]]] = {}


class Command[T](BaseModel):
    """A typed command. A subclass sets `command`, its unique and stable name, and implements `apply` and `example`."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    command: ClassVar[str]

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
    # Set by `recording` once the block ran: False when the block changed nothing, so no change set was written
    recorded: bool = False


async def _name_change_set(session: AsyncSession, change_set_id: UUID | None) -> None:
    await session.execute(
        text("SELECT set_config(:name, :value, true)"),
        {"name": CHANGE_SET_SETTING, "value": "" if change_set_id is None else str(change_set_id)},
    )


@asynccontextmanager
async def recording(session: AsyncSession, row: ChangeSetRow) -> AsyncIterator[ChangeSetRow]:
    """
    Record the block's writes in a change set, then write it, unless nothing changed.

    All in a savepoint: if the block raises, nothing stays, the change set's name included.
    """
    user_id = await require_user(session)
    current = (
        await session.execute(text("SELECT current_setting(:name, true)"), {"name": CHANGE_SET_SETTING})
    ).scalar()
    if current:
        msg = "A command runs inside another: each command is its own change set"
        raise RuntimeError(msg)
    async with session.begin_nested():
        await _name_change_set(session, row.id)
        yield row
        await _name_change_set(session, None)
        count = select(func.count()).select_from(Change).where(Change.change_set_id == row.id)
        if (await session.execute(count)).scalar_one():
            await _write_change_set(session, user_id, row)
            row.recorded = True


async def _write_change_set(session: AsyncSession, user_id: UUID, row: ChangeSetRow) -> None:
    await session.execute(
        insert(ChangeSet).values(
            id=row.id,
            user_id=user_id,
            actor=row.actor.value,
            command=row.command,
            summary=row.summary[:SUMMARY_MAX_LENGTH],
            space_id=row.space_id,
            undoes=row.undoes,
            failure=row.failure,
        )
    )


async def execute[T](session: AsyncSession, command: Command[T], *, actor: Actor) -> Executed[T]:
    """Run a command in the session's transaction and record it as one change set, for the transaction's user."""
    async with recording(session, ChangeSetRow(actor=actor, summary="", command=command.command)) as row:
        done = await command.apply(session)
        # Known once the command ran: the change set is written after it
        row.summary, row.space_id = done.summary, done.space_id
    return Executed(change_set_id=row.id if row.recorded else None, value=done.value)


async def record_failure(
    session: AsyncSession, *, actor: Actor, summary: str, failure: str, space_id: UUID | None = None
) -> UUID:
    """Record something that failed, for Activity: a change set with no changes, never undoable."""
    user_id = await require_user(session)
    row = ChangeSetRow(actor=actor, summary=summary, space_id=space_id, failure=failure)
    await _write_change_set(session, user_id, row)
    return row.id
