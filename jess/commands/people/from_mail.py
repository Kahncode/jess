"""
The people you wrote to (features §16c, D146): added from the headers of what you sent, with no model.

`people_written` asks the providers what it needs, before anything is written: whether an address is a machine's, and
who your contacts say it is. `AddWritten` then adds each person once.

An address you wrote to is known, since you wrote to it yourself. One nearly the same as another known one is a claim
instead (tech §1.5). Of two that only your mail made known, the one you wrote to first is the known one: the reading
goes back in time, so the newer may be found first, and it is the newer that may be a trick.
"""

import re
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Annotated, Self
from uuid import UUID, uuid7

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.recorded import day_of
from jess.commands.calendars.saving import your_addresses
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.people.alike import Known
from jess.commands.people.history import lock_people, note_kept, note_mail
from jess.commands.people.persons import insert_person, name_from
from jess.db.connection_models import Connection
from jess.db.contact_models import ContactMade, PeopleLookback
from jess.db.mail_models import EmailRow
from jess.db.people_models import ContactAddress
from jess.db.user import require_user
from jess.providers.contacts import Contact, ContactsProvider
from jess.providers.mail import Headers, MailProvider
from jess.providers.problems import ProviderError
from shared.core.logging import get_logger

# A plain address: nothing that means something else in a search, a header or a page
_PLAIN = re.compile(r"[^\s\"'(){}\[\]<>,;:\\|]+@[^\s\"'(){}\[\]<>,;:\\|@]+\.[^\s\"'(){}\[\]<>,;:\\|@.]+")
_NO_REPLY = re.compile(
    r"(^|[-_.+])(no|do-?_?not|donot|dont|ne-?pas|nicht|niet)[-_.]?(reply|replies|answer|repondre|antworten|beantwoorden)"
    r"|noresponder|no-responder|unsubscribe|mailer-daemon|^postmaster$|^bounces?([-+_.]|$)"
)
_NEARLY = "an email you sent, to an address nearly the same as"


class Written(BaseModel):
    """Someone you wrote to."""

    model_config = ConfigDict(frozen=True)
    # In lower case
    address: Annotated[str, Field(min_length=3, max_length=320)]
    name: str = ""
    # The first time, of those just read
    at: AwareDatetime
    # Their other addresses, as your contacts give them
    also: tuple[str, ...] = ()


class _Row(BaseModel):
    """An address there is."""

    model_config = ConfigDict(from_attributes=True)
    id: UUID
    person_id: UUID | None
    address: str
    claimed_by: str | None
    by_mail: bool


async def own_addresses(session: AsyncSession, found: Iterable[Headers] = ()) -> frozenset[str]:
    """Yours: those of your accounts, and any you sent from."""
    names = (await session.execute(select(Connection.name))).scalars()
    aliases = (await session.execute(select(func.unnest(PeopleLookback.own_addresses)))).scalars()
    sent = (await session.execute(select(EmailRow.sender).where(EmailRow.sent).distinct())).scalars()
    now = (each.sender.address for each in found if each.sent and each.sender)
    every = (*(each for each in names if "@" in each), *aliases, *filter(None, sent), *now)
    return await your_addresses(session) | {each.lower() for each in every}


def is_nobody(address: str) -> bool:
    """A machine's by its name, or one that can't be written down as it is."""
    return not _PLAIN.fullmatch(address) or bool(_NO_REPLY.search(address.rpartition("@")[0]))


async def people_written(
    session: AsyncSession, mail: MailProvider, contacts: ContactsProvider | None, found: Sequence[Headers]
) -> tuple[Written, ...]:
    """Who these emails are to that isn't known yet, without lists and machines. Raises a `ProviderError`."""
    own, first = await own_addresses(session, found), dict[str, Written]()
    for each in sorted(found, key=lambda one: one.at):
        for who in (*each.to, *each.cc) if each.sent and not each.automatic else ():
            address = who.address.lower()
            if address not in own and not is_nobody(address):
                there = first.setdefault(address, Written(address=address, name=who.name, at=each.at))
                if not there.name and who.name:
                    first[address] = there.model_copy(update={"name": who.name})
    known = {row.address.lower() for row in await _rows(session) if row.claimed_by is None}
    new = [each for address, each in first.items() if address not in known]
    # One after the other: each is a few requests, which the provider counts by the second
    new = [each for each in new if not await mail.is_automatic(each.address)]
    if not new or contacts is None:
        return tuple(new)
    everyone = await _contacts(contacts)
    return tuple(_as_contact(each, everyone) for each in new)


def _as_contact(written: Written, contacts: Sequence[Contact]) -> Written:
    """As your contacts have them, when only one of them has this address."""
    theirs = [each for each in contacts if written.address in {email.lower() for email in each.emails}]
    if len(theirs) != 1:
        return written
    also = tuple(sorted({email.lower() for email in theirs[0].emails} - {written.address}))
    return written.model_copy(update={"name": theirs[0].name or written.name, "also": also})


async def _contacts(contacts: ContactsProvider) -> tuple[Contact, ...]:
    """Without them, nobody is joined: you still can."""
    try:
        return await contacts.everyone()
    except ProviderError as error:
        get_logger().info("The contacts couldn't be read", problem=error.problem)
        return ()


async def _rows(session: AsyncSession) -> list[_Row]:
    query = select(ContactAddress).where(ContactAddress.channel == "email").order_by(ContactAddress.id)
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars()
    return [_Row.model_validate(each) for each in rows]


def _is_doubt(row: _Row) -> bool:
    """A claim made here, of someone whose address it was from the start."""
    return row.claimed_by is not None and row.claimed_by.startswith(_NEARLY)


class _Book:
    """The addresses there are, as they change while people are added."""

    def __init__(self, rows: Iterable[_Row], own: Iterable[str], first: dict[str, datetime]) -> None:
        self.rows: dict[str, list[_Row]] = {}
        # When you first wrote to those only your mail made known. The others you said yourself, or are yours
        self._own = frozenset(own)
        self._first, self._known = first, Known(self._own)
        for each in rows:
            self.add(each)

    def add(self, row: _Row) -> None:
        self.rows.setdefault(row.address.lower(), []).append(row)
        if row.claimed_by is None:
            self._known.add(row.address.lower())

    def doubt(self, address: str, claimed_by: str) -> list[UUID]:
        """It is a claim from now on. The rows that were known."""
        rows = [each for each in self.rows.get(address, []) if each.claimed_by is None]
        for row in rows:
            row.claimed_by, row.by_mail = claimed_by, False
        if address not in self._own:
            self._known.discard(address)
        return [each.id for each in rows]

    def is_known(self, address: str) -> bool:
        return any(each.claimed_by is None for each in self.rows.get(address, []))

    def wrote(self, written: Written) -> None:
        self._first[written.address] = written.at

    def near(self, written: Written) -> tuple[set[str], bool]:
        """The known ones it may be taken for, and whether you wrote to it before all of them."""
        near = {each for each in self._known.near(written.address) if not self.rows.get(each) or self.is_known(each)}
        only_mail = all(
            each.by_mail for address in near for each in self.rows.get(address, []) if each.claimed_by is None
        )
        before = all(address in self._first and written.at < self._first[address] for address in near)
        return near, only_mail and before

    def person_at(self, addresses: Iterable[str]) -> UUID | None:
        """The one person these are known to be of."""
        rows = [each for address in addresses for each in self.rows.get(address, []) if each.claimed_by is None]
        people = {each.person_id for each in rows if each.person_id}
        return people.pop() if len(people) == 1 else None


class AddWritten(Command[int]):
    """
    The people you wrote to who aren't there yet, each with their address. Its value: how many were added.

    Two of the same name are two people. An address is given to someone who is there only when your contacts say so.
    """

    command = "people.add_written"
    people: tuple[Written, ...]
    # Your own addresses, which a stranger's may copy
    own: frozenset[str] = frozenset()

    async def apply(self, session: AsyncSession) -> Done[int]:
        await lock_people(session)
        book = _Book(await _rows(session), self.own, await _first_written(session))
        added = 0
        for each in sorted(self.people, key=lambda one: one.at):
            if book.is_known(each.address) or each.address in self.own:
                continue
            near, older = book.near(each)
            if near and older:
                await self._doubt(session, book, near, each)
                near = set()
            claimed = f"{_NEARLY} {min(near)}"[:300] if near else None
            if any(_is_doubt(row) for row in book.rows.get(each.address, [])):
                if claimed is None:
                    await self._make_known(session, book, each.address)
                book.wrote(each)
                continue
            # Someone else's claim that it is a person's stays one: that you wrote to it doesn't say whose it is
            person_id = book.person_at(each.also)
            if person_id is None:
                person_id = await insert_person(session, name_from(each.name, each.address), untrusted=True)
                added += 1
            row = _Row(
                id=uuid7(), person_id=person_id, address=each.address, claimed_by=claimed, by_mail=claimed is None
            )
            # The day of the email that makes the claim
            said_on = await day_of(session, each.at) if claimed else None
            more = {"user_id": await require_user(session), "channel": "email", "said_on": said_on}
            await session.execute(insert(ContactAddress).values(**row.model_dump(), **more))
            book.add(row)
            book.wrote(each)
        await note_kept(session, [each.address for each in self.people])
        return Done(f"Added {added} {'person' if added == 1 else 'people'} you wrote to", added)

    async def _doubt(self, session: AsyncSession, book: _Book, near: set[str], older: Written) -> None:
        """Known only since you wrote to them, and later than to the one they look like."""
        claimed_by = f"{_NEARLY} {older.address}"[:300]
        ids = [each for address in near for each in book.doubt(address, claimed_by)]
        values = {"claimed_by": claimed_by, "by_mail": False, "said_on": await day_of(session, older.at)}
        await session.execute(update(ContactAddress).where(ContactAddress.id.in_(ids)).values(**values))

    async def _make_known(self, session: AsyncSession, book: _Book, address: str) -> None:
        """What it looked like isn't known any more, and you wrote to it again."""
        values = {"claimed_by": None, "by_mail": True, "said_on": None}
        for row in book.rows.pop(address):
            if _is_doubt(row):
                await session.execute(update(ContactAddress).where(ContactAddress.id == row.id).values(**values))
                row = row.model_copy(update=values)  # noqa: PLW2901
            book.add(row)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        at = datetime(2026, 11, 3, 9, tzinfo=UTC)
        first = Written(address="marta@contoso.example", name="Marta", at=at)
        await execute(session, cls(people=(first,)), actor=Actor.JESS)
        near = Written(address="marta@contos0.example", name="Marta", at=at)
        return cls(people=(near, Written(address="tom@fabrikam.example", name="Tom", at=at)))


async def _first_written(session: AsyncSession) -> dict[str, datetime]:
    contact = ContactMade
    query = select(contact.address, func.min(contact.at)).where(contact.direction == "sent").group_by(contact.address)
    return {address: at for address, at in await session.execute(query)}  # noqa: C416 - rows, for the type checker


async def add_people(
    session: AsyncSession, account_id: str, written: tuple[Written, ...], found: Sequence[Headers]
) -> int:
    """Write what `people_written` found, and that you were in touch. How many people were added."""
    added = 0
    if written:
        await lock_people(session)
        # First with those already there: whom you wrote to before whom counts these emails too
        await note_mail(session, account_id, found)
        command = AddWritten(people=written, own=await own_addresses(session, found))
        added = (await execute(session, command, actor=Actor.JESS)).value
    await note_mail(session, account_id, found)
    return added
