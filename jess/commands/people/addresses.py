"""
Where a person or a company can be written to or called, on each channel (features §18, tech §1.5).

One you give is known. One read from outside is claimed, with its source, and only you make it known: `is_known` is
what the check of a recipient reads, and never counts a claim. One you wrote to yourself is known too
(`jess.commands.people.from_mail`), unless it is nearly the same as another known one.
"""

import uuid
from typing import Annotated, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import ColumnElement, delete, exists, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.known import one_line
from jess.commands.layer import Actor, Command, Done, NotFoundError, execute
from jess.commands.people.history import note_kept
from jess.commands.people.views import AddressView, Channel, Source, example_person, get_company, get_person
from jess.commands.scheduling.hours import refuse
from jess.db.people_models import ContactAddress
from jess.db.user import require_user

Address = Annotated[
    str,
    StringConstraints(strip_whitespace=True),
    AfterValidator(one_line),
    Field(min_length=1, max_length=320),
]


class AddressNotFoundError(NotFoundError):
    code = "address_not_found"

    def __init__(self) -> None:
        super().__init__("No such address")


class NewAddress(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    channel: Channel
    address: Address

    @model_validator(mode="after")
    def _an_email(self) -> Self:
        name, _, domain = self.address.rpartition("@")
        if self.channel is Channel.EMAIL and (not name or not domain or " " in self.address):
            refuse("email_address", "This isn't an email address")
        return self


class Whose(BaseModel):
    """A person or a company, one of the two."""

    person_id: UUID | None = None
    company_id: UUID | None = None

    @model_validator(mode="after")
    def _one(self) -> Self:
        if (self.person_id is None) == (self.company_id is None):
            msg = "An address is a person's or a company's"
            raise ValueError(msg)
        return self

    async def name(self, session: AsyncSession, *, alone: bool = False) -> str:
        """Refused when they are gone. `alone`: as `get_person` holds them."""
        if self.person_id is not None:
            return (await get_person(session, self.person_id, alone=alone)).name
        assert self.company_id is not None  # noqa: S101 - one of the two
        return (await get_company(session, self.company_id, alone=alone)).name

    def is_at(self, channel: Channel, address: str) -> ColumnElement[bool]:
        row = ContactAddress
        whose = row.person_id == self.person_id if self.person_id else row.organisation_id == self.company_id
        return whose & (row.channel == channel) & (func.lower(row.address) == func.lower(address))


async def is_known(session: AsyncSession, whose: Whose, channel: Channel, address: str) -> bool:
    """Whether you confirmed that this is theirs. One that is only claimed isn't known."""
    query = select(exists().where(whose.is_at(channel, address), ContactAddress.claimed_by.is_(None)))
    return bool((await session.execute(query)).scalar_one())


async def _there(session: AsyncSession, whose: Whose, new: NewAddress) -> AddressView | None:
    """The same address of theirs, locked."""
    query = select(ContactAddress).where(whose.is_at(new.channel, new.address)).with_for_update()
    row = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    return None if row is None else AddressView.model_validate(row, from_attributes=True)


async def _insert(session: AsyncSession, whose: Whose, new: NewAddress, claimed_by: str | None) -> AddressView:
    view = AddressView(id=uuid.uuid7(), **new.model_dump(), claimed_by=claimed_by)
    of = {"person_id": whose.person_id, "organisation_id": whose.company_id}
    await session.execute(insert(ContactAddress).values(user_id=await require_user(session), **of, **view.model_dump()))
    if new.channel is Channel.EMAIL:
        await note_kept(session, [new.address])
    return view


class AddAddress(Command[AddressView], Whose):
    """Your word that this is an address of theirs: it is known, also when it was only claimed."""

    command = "people.add_address"
    only_yours = True
    new: NewAddress

    async def apply(self, session: AsyncSession) -> Done[AddressView]:
        name = await self.name(session, alone=True)
        if (view := await _there(session, self, self.new)) is None:
            view = await _insert(session, self, self.new, None)
        else:
            view = await _confirm(session, view)
        return Done(f'Added an address of "{name}"', view)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        new = NewAddress(channel=Channel.EMAIL, address="marta@example.com")
        return cls(person_id=await example_person(session), new=new)


class ClaimAddress(Command[AddressView], Whose):
    """Note an address read from outside, with who says so. One that is there already stays as it is."""

    command = "people.claim_address"
    new: NewAddress
    claimed_by: Source

    async def apply(self, session: AsyncSession) -> Done[AddressView]:
        name = await self.name(session, alone=True)
        view = await _there(session, self, self.new) or await _insert(session, self, self.new, self.claimed_by)
        # Not the address: it is someone else's words
        return Done(f'Noted an address someone says is that of "{name}"', view)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        new = NewAddress(channel=Channel.PHONE, address="+32 2 555 01 23")
        company_id = await example_person(session, company=True)
        return cls(company_id=company_id, new=new, claimed_by="an email from Marta")


async def _confirm(session: AsyncSession, view: AddressView) -> AddressView:
    """Your word, also over what an email you sent said."""
    known = update(ContactAddress).where(ContactAddress.id == view.id).values(claimed_by=None, by_mail=False)
    await session.execute(known)
    return view.model_copy(update={"claimed_by": None})


async def _get(session: AsyncSession, address_id: UUID) -> tuple[AddressView, str]:
    """The address, locked, and whose it is."""
    query = select(ContactAddress).where(ContactAddress.id == address_id).with_for_update()
    row = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    if row is None:
        raise AddressNotFoundError
    name = await Whose(person_id=row.person_id, company_id=row.organisation_id).name(session)
    return AddressView.model_validate(row, from_attributes=True), name


class ConfirmAddress(Command[AddressView]):
    """Your word that a claimed address is theirs: it is known from now on."""

    command = "people.confirm_address"
    only_yours = True
    address_id: UUID

    async def apply(self, session: AsyncSession) -> Done[AddressView]:
        view, name = await _get(session, self.address_id)
        return Done(f'Confirmed an address of "{name}"', await _confirm(session, view))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        claimed = await execute(session, await ClaimAddress.example(session), actor=Actor.JESS)
        return cls(address_id=claimed.value.id)


class RemoveAddress(Command[None]):
    """Remove an address, known or claimed."""

    command = "people.remove_address"
    address_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        _, name = await _get(session, self.address_id)
        await session.execute(delete(ContactAddress).where(ContactAddress.id == self.address_id))
        return Done(f'Removed an address of "{name}"', None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(address_id=(await execute(session, await AddAddress.example(session), actor=Actor.YOU)).value.id)
