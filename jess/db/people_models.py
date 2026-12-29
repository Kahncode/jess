"""
The people and companies around you, as code acts on them (tech §2.2; features §16c).

- `people`, `organisations`: one row for each page of that kind in the brain, written with the page's own row. A person
  may have no page: it is made with the first thing to say about them. What is known in words stays in the page.
- `contact_addresses`: where each can be written to or called. One read from outside is `claimed_by` its source, and
  isn't known until you confirm it.
- `item_people`: who an item is with. When a person can be reached is in `opening_hours`.
"""

from datetime import date
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, Date, ForeignKey, Index, Text, UniqueConstraint, Uuid, false, text
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, user_id_column

ADDRESS_CHECKS = {
    "of": "num_nonnulls(person_id, organisation_id) = 1",
    "channel": "channel IN ('email', 'phone', 'slack', 'whatsapp', 'linkedin')",
    "address": "address = btrim(address) AND length(address) BETWEEN 1 AND 320",
    "claimed_by": "length(claimed_by) BETWEEN 1 AND 300",
}


class Organisation(Base):
    __tablename__ = "organisations"
    __table_args__ = (UniqueConstraint("page_id"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    page_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("brain_pages.id"))
    # Its page's
    name: Mapped[str] = mapped_column(Text)


class Person(Base):
    """Two people may have the same name: a person is their id, never their name."""

    __tablename__ = "people"
    __table_args__ = (UniqueConstraint("page_id"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # None until there is something to say about them
    page_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("brain_pages.id"))
    # Their page's, once they have one
    name: Mapped[str] = mapped_column(Text)
    # Taken from an email or a contact: it may be someone else's words
    name_untrusted: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # The company they are with
    organisation_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("organisations.id"), index=True)


class ContactAddress(Base):
    """`claimed_by`: who or what says so. Empty: you confirmed it, so it is known."""

    __tablename__ = "contact_addresses"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in ADDRESS_CHECKS.items()),
        Index(
            "uq_contact_addresses_of",
            "person_id",
            "organisation_id",
            "channel",
            text("lower(address)"),
            unique=True,
            postgresql_nulls_not_distinct=True,
        ),
        Index("ix_contact_addresses_organisation_id", "organisation_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    person_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("people.id"))
    organisation_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("organisations.id"))
    channel: Mapped[str] = mapped_column(Text)
    address: Mapped[str] = mapped_column(Text)
    claimed_by: Mapped[str | None] = mapped_column(Text)
    # You wrote to it, and that alone made it known: you never confirmed it
    by_mail: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # The day you confirmed it, or its source claimed it. None for one known only by mail
    said_on: Mapped[date | None] = mapped_column(Date)


class ItemPerson(Base):
    __tablename__ = "item_people"
    __table_args__ = (UniqueConstraint("item_id", "person_id"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"))
    person_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("people.id"), index=True)
