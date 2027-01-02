"""
The time zone of your device (tech §3.10): a change that fits no trip raises one card, and home's zone stays until then.

A yes is a trip with no end: it ends once the device is back in home's time zone. A second look at the same zone within
two weeks, as with a phone and a computer that report in turn, isn't asked again.
"""

from datetime import datetime, timedelta
from typing import Any, Self
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.trip import DeviceBeside
from jess.commands.decisions.views import DecisionState, DecisionView, database_now
from jess.commands.layer import Command, Done
from jess.commands.settings import ChangeSettings, TimeZone
from jess.commands.trips.cards import open_found
from jess.commands.trips.commands import AddTrip
from jess.commands.trips.travels import same_clock
from jess.commands.zones import NoTimeZoneError, home_zone
from jess.db.models import Decision
from jess.db.trip_models import Trip

KIND = "trips.device"
WHILE_HERE, LIVES_HERE, KEEP = "while_here", "lives_here", "keep"
_NOT_AGAIN = timedelta(days=14)
# A device is there a little before or after the trip's own times
_AROUND = timedelta(days=1)


def city_of(zone: str) -> str:
    """The name in `Europe/Lisbon`: "Lisbon"."""
    return zone.rpartition("/")[2].replace("_", " ")


class FollowDevice(Command[None]):
    """Your yes to the time zone your device is in: a trip until it is back, or home from now on."""

    command = "trips.follow_device"
    only_yours = True
    time_zone: TimeZone
    lives_here: bool = False

    async def apply(self, session: AsyncSession) -> Done[None]:
        city = city_of(self.time_zone)
        if self.lives_here:
            await ChangeSettings(home_time_zone=self.time_zone).apply(session)
            return Done(f"Your home time zone is {city}'s now", None)
        trip = AddTrip(place=city, time_zone=self.time_zone, starts_at=await database_now(session), ends_at=None)
        await trip.apply(session)
        return Done(f"I plan in {city} time until you're back", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await AddTrip.example(session)  # a space to keep its project in
        return cls(time_zone="Europe/Lisbon")


class DeviceElsewhere(DecisionKind):
    name = KIND
    template = Template.CHOOSE
    words = CardWords.OURS
    undated = "Your times stay in home's time zone until you answer"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if not isinstance(answer, ChooseAnswer) or answer.option == KEEP:
            return None
        zone = card.matter_key.partition(":")[2]
        return FollowDevice(time_zone=zone, lives_here=answer.option == LIVES_HERE)

    async def beside(self, session: AsyncSession, card: DecisionView) -> DeviceBeside:
        return DeviceBeside(time_zone=card.matter_key.partition(":")[2], home_zone=(await home_zone(session)).key)


register_kind(DeviceElsewhere())


async def device_moved(session: AsyncSession, zone: str) -> None:
    """In the change set of the device's report, when its zone changed."""
    now = await database_now(session)
    try:
        home = await home_zone(session)
    except NoTimeZoneError:
        return
    there = ZoneInfo(zone)
    await _close_others(session, zone)
    if same_clock(home, there, now):
        # You are back
        back = update(Trip).where(Trip.ends_at.is_(None), Trip.starts_at < now)
        await session.execute(back.values(ends_at=now))
    elif not await _fits_a_trip(session, there, now) and not await _asked_lately(session, zone, now):
        await _card(zone, now).apply(session)


async def _close_others(session: AsyncSession, zone: str) -> None:
    query = select(Decision).where(Decision.kind == KIND, Decision.state == DecisionState.OPEN)
    for row in (await session.execute(query.with_for_update())).scalars().all():
        if row.matter_key != f"{KIND}:{zone}":
            await close(session, row, DecisionState.DISMISSED, None)


async def _fits_a_trip(session: AsyncSession, there: ZoneInfo, now: datetime) -> bool:
    """One of yours now, whether you plan in its time or not, or one that already waits for your answer."""
    query = select(Trip.time_zone).where(Trip.starts_at <= now + _AROUND)
    yours = (await session.execute(query.where(Trip.ends_at.is_(None) | (Trip.ends_at >= now - _AROUND)))).scalars()
    found = [
        each.time_zone
        for _, each in await open_found(session)
        if each.starts_at - _AROUND <= now <= each.ends_at + _AROUND
    ]
    return any(same_clock(ZoneInfo(each), there, now) for each in [*yours, *found])


async def _asked_lately(session: AsyncSession, zone: str, now: datetime) -> bool:
    query = select(Decision.id).where(Decision.matter_key == f"{KIND}:{zone}", Decision.created_at > now - _NOT_AGAIN)
    return (await session.execute(query.limit(1))).first() is not None


def _card(zone: str, now: datetime) -> RaiseDecision:
    city = city_of(zone)
    return RaiseDecision(
        kind=KIND,
        matter_key=f"{KIND}:{zone}",
        material=now.isoformat(),
        payload=ChoosePayload(
            title=f"Your device is in {city} time: plan in it?",
            line="Until you answer, everything stays in home's time.",
            options=[
                Option(key=WHILE_HERE, label=f"Plan in {city} time while I'm here"),
                Option(key=LIVES_HERE, label="I live here now"),
                Option(key=KEEP, label="Keep home time"),
            ],
        ),
    )
