"""
The rituals Jess ships (features §10, D156): code says what each starts as, and from then on it is yours like any other.

    register_shipped(Shipped("weekly_review", RitualSpec(...), runs=run_review))

Each is added once, off, as an instance starts or once a release brings it (`ship`); one you removed stays removed. It
goes on when you keep the onboarding's card (`turn_on_shipped`). Its name is stored: never rename it.
"""

from collections.abc import Awaitable, Callable, Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Self
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.rituals.rows import list_rituals, write_ritual
from jess.commands.rituals.spec import RitualSpec, RitualView
from jess.commands.runs.registry import Outcome
from jess.db.models import Change

# In place of only showing its parts: the ritual, and the run it is in
type Runs = Callable[[AsyncSession, RitualView, UUID], Awaitable[Outcome]]


@dataclass(frozen=True)
class Shipped:
    name: str
    # As it starts
    spec: RitualSpec
    runs: Runs | None = None


SHIPPED: dict[str, Shipped] = {}


def register_shipped(shipped: Shipped) -> Shipped:
    if SHIPPED.setdefault(shipped.name, shipped) is not shipped:
        msg = f"Two rituals are shipped as {shipped.name}"
        raise ValueError(msg)
    return shipped


async def shipped_ritual(session: AsyncSession, name: str) -> RitualView | None:
    """As it is now. None: you removed it, or it isn't added yet."""
    return next((each for each in await list_rituals(session) if each.shipped == name), None)


class ShipRituals(Command[None]):
    """Add those that never were."""

    command = "rituals.ship"

    async def apply(self, session: AsyncSession) -> Done[None]:
        new = await _never_shipped(session)
        for each in new:
            await write_ritual(session, each.spec, None, shipped=each.name)
        names = ", ".join(f'"{each.spec.name}"' for each in new)
        return Done(f"Added {names}, for you to turn on", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls()


async def _never_shipped(session: AsyncSession) -> list[Shipped]:
    # From what was recorded, so that one you removed isn't brought back
    added = select(Change.after["shipped"].astext).where(Change.table_name == "rituals", Change.before.is_(None))
    known = set((await session.execute(added)).scalars())
    return [each for name, each in SHIPPED.items() if name not in known]


async def ship(session: AsyncSession) -> None:
    if await _never_shipped(session):
        await execute(session, ShipRituals(), actor=Actor.SYSTEM)


async def turn_on_shipped(session: AsyncSession, but: Collection[UUID], now: datetime) -> None:
    """Each that never ran, by its first run, but those you turned off on the card."""
    from jess.commands.backups.first import try_first  # noqa: PLC0415 - starting runs reads the rituals
    from jess.commands.runs.registry import routine_named  # noqa: PLC0415

    for each in await list_rituals(session):
        if each.shipped is None or each.is_on or each.empty or each.id in but:
            continue
        if (routine := await routine_named(session, each.routine)) is not None:
            await try_first(session, routine, now)
