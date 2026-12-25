"""
The cards about the plan (features §7, §9b, D86): one for each matter, raised, renewed and closed.

- A task has one matter, `plan.task:<item>`: it doesn't fit before its due date (`plan.no_fit`), or it would if
  something moved (`plan.moves`).
- Everything planned that is on something else in your calendar has one matter together, `plan.conflicts`.

Its material state is what would make it another question: the due date, the length, another way out. So once settled or
dismissed, it stays closed through every later check. A card closes too when it is settled elsewhere (`settled`).
"""

from collections.abc import Collection
from datetime import datetime, timedelta
from hashlib import sha256
from typing import Self
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.views import DecisionState, DecisionView
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.planning.examples import DAY, example_blocks
from jess.commands.planning.offer_words import no_place_words, offer_words
from jess.commands.planning.offers import ABOUT, NoPlace, Offer, OfferedMove, WhyOffered
from jess.commands.planning.result import When
from jess.commands.planning.settled import TASK, close_open
from jess.commands.series.engine import home_zone
from jess.commands.settings import ChangeSettings, read_settings
from jess.db.models import Decision, PlannedBlock

NO_FIT, MOVES = "plan.no_fit", "plan.moves"
CONFLICTS = "plan.conflicts"
# An answer comes this long before the time it is about, so that there is time to get there
_AHEAD = timedelta(minutes=30)
# Six in the evening of its due date, when nothing sooner decides
_EVENING = timedelta(hours=6)


def matter_of(about: Offer | NoPlace) -> str:
    is_conflict = isinstance(about, Offer) and about.why is WhyOffered.CONFLICT
    return CONFLICTS if is_conflict else f"{TASK}{about.item_id}"


def _material(about: Offer | NoPlace) -> str:
    if isinstance(about, NoPlace):
        return f"{about.due}|{about.minutes}|{about.rule_id or ''}|{','.join(about.ways)}"
    if about.why is WhyOffered.CONFLICT:
        return sha256(" ".join(about.conflicts).encode()).hexdigest()
    return f"{about.due}|{about.why}"


def _decide_by(about: Offer | NoPlace, now: datetime) -> datetime:
    """Before the first time it is about, whether that is left or taken."""
    if isinstance(about, NoPlace):
        first = [about.due_at - _EVENING, *([about.at.starts_at - _AHEAD] if about.at else [])]
    else:
        times = [time for each in (*about.moves, *about.stuck) for time in (each.was, each.now) if time]
        first = [each.starts_at - _AHEAD for each in times]
    return max(now, min(first))


async def raise_about(
    session: AsyncSession, about: Offer | NoPlace, now: datetime, *, again: bool = False, note: str = ""
) -> DecisionView | None:
    """Its card; None when it was settled in this state already. `again`: with new times, whatever its state."""
    zone = await home_zone(session)
    no_fit = isinstance(about, NoPlace)
    payload = (
        await no_place_words(session, about, zone, now) if no_fit else await offer_words(session, about, zone, now)
    )
    if note:
        payload = payload.model_copy(update={"line": f"{note} {payload.line or ''}".strip()})
    card = RaiseDecision(
        kind=NO_FIT if no_fit else MOVES,
        matter_key=matter_of(about),
        material=_material(about),
        payload=payload,
        item_id=about.item_id,
        decide_by=_decide_by(about, now),
        about=about.model_dump(mode="json"),
        again=again,
    )
    return (await execute(session, card, actor=Actor.JESS)).value


async def about_of(session: AsyncSession, decision_id: UUID) -> Offer | NoPlace | None:
    query = select(Decision.about).where(Decision.id == decision_id)
    kept = (await session.execute(query)).scalar_one_or_none()
    return None if kept is None else ABOUT.validate_python(kept)


async def open_matters(session: AsyncSession) -> dict[str, Offer | NoPlace]:
    query = select(Decision.matter_key, Decision.about).where(
        Decision.state == DecisionState.OPEN, Decision.kind.in_((NO_FIT, MOVES))
    )
    return {key: ABOUT.validate_python(about) for key, about in await session.execute(query)}


class ClosePlanCards(Command[int]):
    """Close the cards whose matter is no more. Its value: how many."""

    command = "plan.close_cards"
    matters: tuple[str, ...]

    async def apply(self, session: AsyncSession) -> Done[int]:
        return Done("Closed what the plan settled", await close_open(session, self.matters, over=True))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await example_card(session)
        return cls(matters=(CONFLICTS,))


async def close_matters(session: AsyncSession, matters: Collection[str]) -> None:
    if matters:
        await execute(session, ClosePlanCards(matters=tuple(sorted(matters))), actor=Actor.JESS)


async def follow_replan(
    session: AsyncSession, unplaced: Collection[NoPlace], late: Collection[UUID], now: datetime
) -> None:
    """
    After a replan: every card about times is out of date, and what still doesn't fit has its own.

    `late`: what it planned after its due date. Whether there is time before takes a search: the job asks about those.
    """
    left = {matter_of(each) for each in unplaced} | {f"{TASK}{each}" for each in late}
    await close_matters(session, (await open_matters(session)).keys() - left)
    for each in unplaced:
        await raise_about(session, each, now)


async def example_card(session: AsyncSession) -> DecisionView:
    """A card about a planned task that something else came on, with nowhere else to go."""
    block_id, _ = await example_blocks(session)
    row = (await session.execute(select(PlannedBlock).where(PlannedBlock.id == block_id))).scalar_one()
    assert row.starts_at is not None  # noqa: S101 - it was written just before
    assert row.ends_at is not None  # noqa: S101
    if (await read_settings(session)).home_time_zone is None:
        await execute(session, ChangeSettings(home_time_zone="Europe/Paris"), actor=Actor.YOU)
    was = When(starts_at=row.starts_at, ends_at=row.ends_at)
    stuck = OfferedMove(block_id=block_id, item_id=row.item_id, title="Outline", was=was, now=None)
    offer = Offer(why=WhyOffered.CONFLICT, item_id=row.item_id, stuck=(stuck,), conflicts=(str(block_id),))
    card = await raise_about(session, offer, DAY)
    assert card is not None  # noqa: S101 - a matter of its own
    return card
