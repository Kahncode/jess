"""Make a key, change what it may do, replace it and remove it. Its secret is given once, and only its hash is kept."""

import uuid
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import delete, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.agent_keys.letting_in import hash_of, new_token
from jess.commands.agent_keys.views import AgentKeyView, get_key, view_key
from jess.commands.calendars.days import zone_or_utc
from jess.commands.costs.limits import Amount, SetLimit, Target
from jess.commands.items.create import example_space
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.series import clock
from jess.commands.spaces import SpaceNotFoundError
from jess.db.agent_models import AgentKeyRow, AgentNote, AgentToken
from jess.db.models import Space
from jess.db.user import require_user

KeyName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60, pattern=r"^[^\x00-\x1f]*$")
]
Spaces = Annotated[tuple[UUID, ...], Field(min_length=1, max_length=100)]


class EndsBeforeTodayError(CommandError):
    code = "ends_before_today"

    def __init__(self) -> None:
        super().__init__("Its last day is over already")


class TalkNeedsReadError(CommandError):
    code = "talk_needs_read"

    def __init__(self) -> None:
        super().__init__("Only a key that may read can talk to me: my answers say what it may read")


class MadeKey(BaseModel):
    """A key with its secret, shown once: nothing keeps it."""

    key: AgentKeyView
    secret: str


class NewAgentKey(BaseModel):
    name: KeyName
    can_read: bool = True
    can_add: bool = True
    can_update: bool = True
    # It asks Jess things and hands it work, in chats of its own: it can learn what Jess knows in these spaces
    can_talk: bool = False
    # What it writes counts as yours: only as you say so
    trusted: bool = False
    space_ids: Spaces
    ends_on: date | None = None
    # In dollars, what Jess's answers to it may cost; None: no limit of its own
    most_a_month: Amount | None = None

    @model_validator(mode="after")
    def _opens_something(self) -> Self:
        if not (self.can_read or self.can_add or self.can_update):
            msg = "A key may read, add or update"
            raise ValueError(msg)
        if self.can_talk and not self.can_read:
            msg = "Only a key that may read can talk to Jess"
            raise ValueError(msg)
        return self


async def _limit(session: AsyncSession, key_id: UUID, most_a_month: Decimal | None) -> None:
    """In the same change set as the key, undone with it."""
    await SetLimit(target=Target(agent_key_id=key_id), amount=most_a_month).apply(session)


async def _known(session: AsyncSession, space_ids: tuple[UUID, ...]) -> list[UUID]:
    known = set(await session.scalars(select(Space.id).where(Space.id.in_(space_ids))))
    if known != set(space_ids):
        raise SpaceNotFoundError
    return list(dict.fromkeys(space_ids))


async def _ends_at(session: AsyncSession, ends_on: date | None) -> datetime | None:
    """The end of that day, where you are."""
    if ends_on is None:
        return None
    ends_at = datetime.combine(ends_on + timedelta(days=1), time(), await zone_or_utc(session))
    if ends_at <= clock.now():
        raise EndsBeforeTodayError
    return ends_at


async def _give_token(session: AsyncSession, key_id: UUID) -> str:
    """A new one, in the place of any it had."""
    token = new_token()
    values = {"token_hash": hash_of(token), "last_used_at": None}
    new = upsert(AgentToken).values(key_id=key_id, user_id=await require_user(session), **values)
    await session.execute(new.on_conflict_do_update(index_elements=[AgentToken.key_id], set_=values))
    return token


class MakeAgentKey(Command[MadeKey], NewAgentKey):
    command = "agents.make_key"

    async def apply(self, session: AsyncSession) -> Done[MadeKey]:
        key_id = uuid.uuid7()
        values = self.model_dump(include=NewAgentKey.model_fields.keys() - {"space_ids", "most_a_month"})
        values |= {"space_ids": await _known(session, self.space_ids), "ends_at": await _ends_at(session, self.ends_on)}
        await session.execute(insert(AgentKeyRow).values(id=key_id, user_id=await require_user(session), **values))
        if self.most_a_month is not None:
            await _limit(session, key_id, self.most_a_month)
        secret = await _give_token(session, key_id)
        return Done(f"Let {self.name} in, with a key", MadeKey(key=await view_key(session, key_id), secret=secret))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(name="Claude Code", space_ids=(await example_space(session),), ends_on=date(2100, 1, 31))


async def example_key(session: AsyncSession, **given: Any) -> AgentKeyView:  # noqa: ANN401
    """A key for a command's example, in a new space unless given."""
    given = {"name": "Claude Code"} | given
    if "space_ids" not in given:
        given["space_ids"] = (await example_space(session),)
    return (await execute(session, MakeAgentKey(**given), actor=Actor.YOU)).value.key


class AgentKeyChanges(BaseModel):
    """What to change; the rest stays. `ends_on` or `most_a_month` given as null: no end, or no limit, any more."""

    name: KeyName | None = None
    can_read: bool | None = None
    can_add: bool | None = None
    can_update: bool | None = None
    can_talk: bool | None = None
    trusted: bool | None = None
    space_ids: Spaces | None = None
    ends_on: date | None = None
    most_a_month: Amount | None = None

    @model_validator(mode="after")
    def _not_emptied(self) -> Self:
        if any(getattr(self, name) is None for name in self.model_fields_set - {"ends_on", "most_a_month"}):
            msg = "Only the end and the limit can be emptied"
            raise ValueError(msg)
        return self


class ChangeAgentKey(Command[AgentKeyView], AgentKeyChanges):
    command = "agents.change_key"
    key_id: UUID

    async def apply(self, session: AsyncSession) -> Done[AgentKeyView]:
        before = await get_key(session, self.key_id, lock=True)
        given = self.model_fields_set - {"key_id", "most_a_month"}
        values: dict[str, Any] = {name: getattr(self, name) for name in given}
        if self.space_ids is not None:
            values["space_ids"] = await _known(session, self.space_ids)
        if "ends_on" in given:
            values["ends_at"] = await _ends_at(session, self.ends_on)
        if not values.get("can_read", before.can_read):
            if self.can_talk:
                raise TalkNeedsReadError
            # Its answers would say what it may no longer read
            values["can_talk"] = False
        if "most_a_month" in self.model_fields_set:
            await _limit(session, self.key_id, self.most_a_month)
        if values:
            await session.execute(update(AgentKeyRow).where(AgentKeyRow.id == self.key_id).values(**values))
        key = await view_key(session, self.key_id)
        return Done(f"Changed what {key.name} may do", key)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        key = await example_key(session)
        return cls(key_id=key.id, name="Codex", can_add=False, space_ids=(await example_space(session),))


class ReplaceAgentKey(Command[MadeKey]):
    """A new secret for it: the one before opens nothing from now on, and no undo brings it back."""

    command = "agents.replace_key"
    final = True
    key_id: UUID

    async def apply(self, session: AsyncSession) -> Done[MadeKey]:
        await get_key(session, self.key_id, lock=True)
        secret = await _give_token(session, self.key_id)
        key = await view_key(session, self.key_id)
        return Done(f"Gave {key.name} a new key", MadeKey(key=key, secret=secret), entry=True)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(key_id=(await example_key(session)).id)


class RemoveAgentKey(Command[None]):
    """It opens nothing from now on. What its agent did stays, and what it added still waits for you."""

    command = "agents.remove_key"
    final = True
    key_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        key = await get_key(session, self.key_id, lock=True)
        await session.execute(delete(AgentToken).where(AgentToken.key_id == key.id))
        await session.execute(delete(AgentNote).where(AgentNote.key_id == key.id))
        await _limit(session, key.id, None)
        await session.execute(update(AgentKeyRow).where(AgentKeyRow.id == key.id).values(removed_at=clock.now()))
        return Done(f"Removed the key of {key.name}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(key_id=(await example_key(session)).id)
