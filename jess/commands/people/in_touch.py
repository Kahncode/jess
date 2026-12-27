"""
Keeping in touch (features §16c, §13): a rhythm you choose for a person, and a follow-up when it is due.

It counts whole days from the last contact, and is due that morning. The follow-up comes once: the next one is counted
from the next contact, or from when you closed this one, as you may have called them. A contact while it is open closes
it. Someone you were never in touch with is counted from the day you chose the rhythm.
"""

import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Self
from uuid import UUID

from pydantic import Field
from sqlalchemy import delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.conditions.specs import OnCondition, TimePasses
from jess.commands.decisions.effects import close
from jess.commands.decisions.views import DecisionState
from jess.commands.items.common import OPEN_STATUSES, Preset, Status
from jess.commands.items.create import CreateItem, example_space
from jess.commands.items.lifecycle import Complete
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.people.views import PersonView, example_person, get_person, last_contacts, read_person
from jess.commands.reminders.commands import matter_key
from jess.commands.reminders.views import MORNING
from jess.commands.series import clock
from jess.commands.series.rules import comes_at
from jess.db.connection_models import Connection
from jess.db.contact_models import ContactMade, KeepInTouch
from jess.db.decision_models import Decision
from jess.db.models import Item, ItemPerson, Space
from jess.db.people_models import ContactAddress
from jess.db.reminder_models import Reminder
from jess.db.user import require_user

EveryDays = Annotated[int, Field(ge=1, le=730)]
_TITLE_LENGTH = 60


@dataclass(frozen=True)
class Rhythm:
    person_id: UUID
    every_days: int
    item_id: UUID | None
    is_open: bool
    last_contact: datetime | None
    # The day the next follow-up is for, or the one that is open was
    next_on: date
    # That morning, where you are
    due_at: datetime


async def read_rows(session: AsyncSession, person_ids: Collection[UUID] | None = None) -> list[Rhythm]:
    query = (
        select(KeepInTouch, Item.created_at, Item.status, Item.done_at, Item.drop_id)
        .outerjoin(Item, Item.id == KeepInTouch.item_id)
        .order_by(KeepInTouch.id)
    )
    if person_ids is not None:
        query = query.where(KeepInTouch.person_id.in_(person_ids))
    rows = (await session.execute(query.execution_options(populate_existing=True))).all()
    if not rows:
        return []
    contacts = await last_contacts(session, [row.person_id for row, *_ in rows])
    zone, found = await zone_or_utc(session), []
    for row, asked_at, status, done_at, drop_id in rows:
        last = contacts.get(row.person_id)
        since = last or row.since
        closed_at = done_at if status == Status.DONE else _when(drop_id) if status == Status.DROPPED else None
        if closed_at is not None and since < asked_at:
            # You closed it with nothing Jess could see: you may have called them, or it can wait another round
            since = closed_at
        next_on = since.astimezone(zone).date() + timedelta(days=row.every_days)
        found.append(
            Rhythm(
                row.person_id,
                row.every_days,
                row.item_id,
                status in OPEN_STATUSES,
                last,
                next_on,
                comes_at(next_on, MORNING, zone),
            )
        )
    return found


def _when(drop_id: UUID | None) -> datetime | None:
    """A UUIDv7 holds its time, and nothing else says when an item was dropped."""
    return None if drop_id is None else datetime.fromtimestamp((drop_id.int >> 80) / 1000, UTC)


class SetRhythm(Command[PersonView]):
    """Every how many days to be in touch with someone at least. None: no longer."""

    command = "people.keep_in_touch"
    person_id: UUID
    every_days: EveryDays | None

    async def apply(self, session: AsyncSession) -> Done[PersonView]:
        person = await get_person(session, self.person_id, alone=True)
        this = KeepInTouch.person_id == person.id
        if self.every_days is None:
            for each in await read_rows(session, [person.id]):
                if each.is_open and each.item_id is not None:
                    await _close(session, each.item_id)
            await session.execute(delete(KeepInTouch).where(this))
            return Done(f'No longer keeping in touch with "{person.name}"', await read_person(session, person.id))
        changed = update(KeepInTouch).where(this).values(every_days=self.every_days).returning(KeepInTouch.id)
        if (await session.execute(changed)).first() is None:
            values = {"id": uuid.uuid7(), "user_id": await require_user(session), "person_id": person.id}
            values |= {"every_days": self.every_days, "since": clock.now()}
            await session.execute(insert(KeepInTouch).values(**values))
        days = "every day" if self.every_days == 1 else f"every {self.every_days} days"
        return Done(f'Keeping in touch with "{person.name}" {days}', await read_person(session, person.id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(person_id=await example_person(session), every_days=42)


class AskInTouch(Command[None]):
    """The rhythm of a person is due: their follow-up, which comes at once. Never undone: finish or drop it instead."""

    command = "people.ask_in_touch"
    # Undone, it would only come again
    final = True
    person_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        person, space_id = await get_person(session, self.person_id, alone=True), await _space(session, self.person_id)
        soon = clock.now() + timedelta(minutes=1)
        item = CreateItem(
            title=f"Get in touch with {person.name[:_TITLE_LENGTH]}",
            preset=Preset.FOLLOW_UP,
            space_id=space_id,
            wake=OnCondition(condition=TimePasses(at=soon), deadline=soon),
            tainted=person.name_untrusted,
        )
        made = await item.apply(session)
        ids = {"id": uuid.uuid7(), "user_id": await require_user(session)}
        await session.execute(insert(ItemPerson).values(**ids, item_id=made.value.id, person_id=person.id))
        this = KeepInTouch.person_id == person.id
        await session.execute(update(KeepInTouch).where(this).values(item_id=made.value.id))
        return Done(f'Time to get in touch with "{person.name}"', None, space_id=made.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await example_space(session)
        rhythm = await SetRhythm.example(session)
        await execute(session, rhythm, actor=Actor.YOU)
        return cls(person_id=rhythm.person_id)


class BeenInTouch(Command[None]):
    """
    You were in touch since their follow-up came, or it isn't due any more: it is finished.

    It is forgotten too, as only one you close yourself counts as being in touch.
    """

    command = "people.been_in_touch"
    person_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        person = await get_person(session, self.person_id, alone=True)
        for each in await read_rows(session, [person.id]):
            if each.is_open and each.item_id is not None:
                await _close(session, each.item_id)
        await session.execute(update(KeepInTouch).where(KeepInTouch.person_id == person.id).values(item_id=None))
        return Done(f'No need to get in touch with "{person.name}" now', None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        asked = await AskInTouch.example(session)
        await execute(session, asked, actor=Actor.JESS)
        return cls(person_id=asked.person_id)


async def _close(session: AsyncSession, item_id: UUID) -> None:
    """The follow-up, and its card if it came."""
    await Complete(item_id=item_id, drop_open=True).apply(session)
    reminders = (await session.execute(select(Reminder.id).where(Reminder.item_id == item_id))).scalars()
    keys = [matter_key(each) for each in reminders]
    cards = select(Decision).where(Decision.matter_key.in_(keys), Decision.state == DecisionState.OPEN)
    for card in (await session.execute(cards.with_for_update())).scalars():
        await close(session, card, DecisionState.DISMISSED, None)


async def _space(session: AsyncSession, person_id: UUID) -> UUID | None:
    """Where the last thing with them is, else that of the account you were last in touch through, else your first."""
    query = (
        select(Item.space_id).join(ItemPerson, ItemPerson.item_id == Item.id).where(ItemPerson.person_id == person_id)
    )
    through = (
        select(Connection.space_id)
        .join(ContactMade, ContactMade.account_id == Connection.account_id)
        .where(
            ContactMade.address.in_(
                select(ContactAddress.address).where(
                    ContactAddress.person_id == person_id, ContactAddress.claimed_by.is_(None)
                )
            )
        )
        .order_by(ContactMade.at.desc())
    )
    for each in (query.order_by(ItemPerson.id.desc()), through, select(Space.id).order_by(Space.id)):
        if (found := (await session.execute(each.limit(1))).scalar_one_or_none()) is not None:
            return found
    return None


async def why_now(session: AsyncSession, item_id: UUID) -> str | None:
    """What the card of a rhythm's follow-up says. None: it isn't one."""
    query = select(KeepInTouch.person_id).where(KeepInTouch.item_id == item_id)
    if (person_id := (await session.execute(query)).scalar_one_or_none()) is None:
        return None
    last = (await last_contacts(session, [person_id])).get(person_id)
    if last is None:
        return "I know of no email or meeting with them yet."
    return f"You were last in touch on {last.astimezone(await zone_or_utc(session)):%d/%m/%Y}."


async def catch_up(session: AsyncSession, now: datetime) -> int:
    """Each follow-up that is due comes, and each that a contact made needless goes. How many."""
    done = 0
    for each in await read_rows(session):
        due = each.due_at <= now
        if each.is_open == due:
            continue
        command = AskInTouch(person_id=each.person_id) if due else BeenInTouch(person_id=each.person_id)
        await execute(session, command, actor=Actor.JESS)
        done += 1
    return done


async def is_due(session: AsyncSession, now: datetime) -> bool:
    return any(each.is_open != (each.due_at <= now) for each in await read_rows(session))
