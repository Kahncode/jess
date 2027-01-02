"""
Spaces (features §4): create, rename, and remove one only once it is empty, and never the last.

Removing one can first move everything in it to another space, in the same change set, so one undo brings back the
space and what it held.
"""

import uuid
from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from psycopg.errors import ForeignKeyViolation, UniqueViolation
from pydantic import BaseModel, StringConstraints
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.db.mcp_models import McpServerRow
from jess.db.model_models import Allowance
from jess.db.models import Connection, Item, RuleWindow, SchedulingRule, Space, TrustRuleRow
from jess.db.project_file_models import FilePlace
from jess.db.time_off_models import TimeOff
from jess.db.user import require_user

SpaceName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
_UNIQUE_NAME = "uq_spaces_user_id_lower_name"
# The one the onboarding offers for your own life. Nothing else says whether a space is work, so any other name counts as
# work: what you never get to is looked for there only once you turn it on (features §11)
_PERSONAL = "personal"


class SpaceView(BaseModel):
    id: UUID
    name: str
    created_at: datetime


class SpaceNameTakenError(CommandError):
    code = "space_name_taken"

    def __init__(self, name: str) -> None:
        super().__init__(f'There is a space named "{name}" already')


class Holds(BaseModel):
    """How many items a space holds, by preset, finished and dropped ones included: what removing it would move."""

    tasks: int = 0
    projects: int = 0
    goals: int = 0
    objectives: int = 0
    follow_ups: int = 0


class SpacePaused(BaseModel):
    # None: until resumed
    until: datetime | None


class SpaceListed(SpaceView):
    holds: Holds
    # While it is paused (features §9): its routines, conditions and follow-ups are held
    paused: SpacePaused | None


class SpaceNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such space")


class SpaceNotEmptyError(CommandError):
    code = "space_not_empty"

    def __init__(self, name: str) -> None:
        super().__init__(f'The space "{name}" still holds something: move it to another space first')


class LastSpaceError(CommandError):
    code = "last_space"

    def __init__(self) -> None:
        super().__init__("This is your only space, so it stays")


def is_work(name: str) -> bool:
    """Whether a space of this name is for work: nothing else says it, so any other than "Personal" is."""
    return name.casefold() != _PERSONAL


def _name_taken(error: IntegrityError) -> bool:
    return isinstance(error.orig, UniqueViolation) and error.orig.diag.constraint_name == _UNIQUE_NAME


def _paused(space: Space, now: datetime) -> SpacePaused | None:
    if not space.paused or (space.paused_until is not None and space.paused_until <= now):
        return None
    return SpacePaused(until=space.paused_until)


async def list_spaces(session: AsyncSession) -> list[SpaceListed]:
    """Every space, oldest first, with what it holds and its pause."""
    from jess.commands.series import clock  # noqa: PLC0415 - the series import spaces through items

    now = clock.now()
    rows = await session.execute(select(Space).order_by(Space.created_at, Space.id))
    counts = await session.execute(
        select(Item.space_id, Item.preset, func.count()).group_by(Item.space_id, Item.preset)
    )
    holds: dict[UUID, dict[str, int]] = {}
    for space_id, preset, number in counts.all():
        holds.setdefault(space_id, {})[f"{preset}s"] = number
    return [
        SpaceListed(
            **SpaceView.model_validate(space, from_attributes=True).model_dump(),
            holds=Holds.model_validate(holds.get(space.id, {})),
            paused=_paused(space, now),
        )
        for space in rows.scalars()
    ]


class CreateSpace(Command[SpaceView]):
    command = "spaces.create"
    name: SpaceName

    async def apply(self, session: AsyncSession) -> Done[SpaceView]:
        values = {"name": self.name, "slow_burn": not is_work(self.name)}
        statement = insert(Space).values(id=uuid.uuid7(), user_id=await require_user(session), **values)
        try:
            space = (await session.execute(statement.returning(Space))).scalar_one()
        except IntegrityError as error:
            if _name_taken(error):
                raise SpaceNameTakenError(self.name) from error
            raise
        view = SpaceView.model_validate(space, from_attributes=True)
        return Done(f'Added the space "{self.name}"', view, space_id=view.id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(name="Example")


class RenameSpace(Command[SpaceView]):
    command = "spaces.rename"
    space_id: UUID
    name: SpaceName

    async def apply(self, session: AsyncSession) -> Done[SpaceView]:
        old = (await session.execute(select(Space.name).where(Space.id == self.space_id))).scalar_one_or_none()
        if old is None:
            raise SpaceNotFoundError
        statement = update(Space).where(Space.id == self.space_id).values(name=self.name).returning(Space)
        try:
            space = (await session.execute(statement)).scalar_one()
        except IntegrityError as error:
            if _name_taken(error):
                raise SpaceNameTakenError(self.name) from error
            raise
        view = SpaceView.model_validate(space, from_attributes=True)
        return Done(f'Renamed the space "{old}" to "{self.name}"', view, space_id=view.id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        created = await execute(session, CreateSpace(name="Before"), actor=Actor.YOU)
        return cls(space_id=created.value.id, name="After")


class RemoveSpace(Command[None]):
    """
    Remove a space: refused for the last one, and while anything is in it.

    Every table that holds a space's rows refers to it. `move_to_space_id` moves every item in it, finished and
    dropped ones included, and its connected accounts to that space first. Its scheduling rules, how to
    work with you there, what you allowed Jess to do there and its cost limit are removed with it, and what Jess asks
    to do there is closed.
    """

    command = "spaces.remove"
    space_id: UUID
    move_to_space_id: UUID | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        spaces = dict((await session.execute(select(Space.id, Space.name).with_for_update())).all())
        name = spaces.get(self.space_id)
        if name is None:
            raise SpaceNotFoundError
        if len(spaces) == 1:
            raise LastSpaceError
        if self.move_to_space_id is None:
            return await self._remove(session, name, "")
        target = spaces.get(self.move_to_space_id)
        if target is None or self.move_to_space_id == self.space_id:
            raise SpaceNotFoundError
        for held in (Item, Connection, McpServerRow):
            moved = update(held).where(held.space_id == self.space_id).values(space_id=self.move_to_space_id)
            await session.execute(moved)
        return await self._remove(session, name, f', after moving everything in it to "{target}"')

    async def _remove(self, session: AsyncSession, name: str, after: str) -> Done[None]:
        from jess.commands.agreement.working import forget_page  # noqa: PLC0415 - the agreement imports spaces
        from jess.commands.effects.cards import close_cards_of  # noqa: PLC0415 - the effects import spaces
        from jess.commands.learning.trusting import forget_space  # noqa: PLC0415 - so does what Jess learns
        from jess.commands.work_offers.offering import forget_kinds  # noqa: PLC0415 - and the work it offers

        # Its own scheduling rules go with it: the space its things moved to has its own
        rules = select(SchedulingRule.id).where(SchedulingRule.space_id == self.space_id)
        await session.execute(delete(RuleWindow).where(RuleWindow.rule_id.in_(rules)))
        await session.execute(delete(SchedulingRule).where(SchedulingRule.space_id == self.space_id))
        await close_cards_of(session, self.space_id)
        await forget_space(session, self.space_id)
        await forget_kinds(session, self.space_id)
        await forget_page(session, self.space_id)
        # Being off there isn't being off where its things go
        await session.execute(delete(TimeOff).where(TimeOff.space_id == self.space_id))
        # What you allowed there isn't allowed where its things go
        await session.execute(delete(TrustRuleRow).where(TrustRuleRow.space_id == self.space_id))
        # So does its limit; what was spent there stays in the ledger
        await session.execute(delete(Allowance).where(Allowance.space_id == self.space_id))
        # And where its projects kept their files: those that moved follow their new space
        await session.execute(delete(FilePlace).where(FilePlace.space_id == self.space_id))
        try:
            await session.execute(delete(Space).where(Space.id == self.space_id))
            await session.flush()
        except IntegrityError as error:
            if isinstance(error.orig, ForeignKeyViolation):
                raise SpaceNotEmptyError(name) from error
            raise
        return Done(f'Removed the space "{name}"{after}', None, space_id=self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        created = await execute(session, CreateSpace(name="Doomed"), actor=Actor.YOU)
        await execute(session, CreateSpace(name="Kept"), actor=Actor.YOU)
        return cls(space_id=created.value.id)
