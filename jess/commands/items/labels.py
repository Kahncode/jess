"""
Labels: life areas such as home, couple or health (features §4).

A name is unique whatever its case: "Health" and "health" are one label. Removing a label leaves its items as they
are. A label is in use, or suggested by Jess or declined by you (`jess.commands.learning.areas`): adding a label by name takes it into use.
"""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID

from psycopg.errors import UniqueViolation
from pydantic import BaseModel, StringConstraints, model_validator
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import get_item, quoted
from jess.commands.items.create import example_item
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.db.kept_view_models import KeptView
from jess.db.models import ItemLabel, Label
from jess.db.user import require_user

LabelName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
_UNIQUE_NAME = "uq_labels_user_id_lower_name"


class LabelState(StrEnum):
    IN_USE = "in_use"
    SUGGESTED = "suggested"
    DECLINED = "declined"


class LabelView(BaseModel):
    id: UUID
    name: str
    state: LabelState
    created_at: datetime


class LabelListed(LabelView):
    # How many items carry it, finished and dropped ones included
    items: int


class LabelNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such label")


class LabelNameTakenError(CommandError):
    code = "label_name_taken"

    def __init__(self, name: str) -> None:
        super().__init__(f'There is a label named "{name}" already')


def _label_view(label: Label) -> LabelView:
    return LabelView.model_validate(label, from_attributes=True)


async def get_label(session: AsyncSession, label_id: UUID) -> Label:
    query = select(Label).where(Label.id == label_id).execution_options(populate_existing=True)
    if (label := (await session.execute(query)).scalar_one_or_none()) is None:
        raise LabelNotFoundError
    return label


async def label_named(session: AsyncSession, name: str) -> Label:
    """The label of that name, whatever its case, taken into use, its suggestion closed; a new one if there is none."""
    found = select(Label).where(func.lower(Label.name) == name.lower()).execution_options(populate_existing=True)
    if (label := (await session.execute(found)).scalar_one_or_none()) is not None:
        if label.state != LabelState.IN_USE:
            await _close_card(session, label.id)
            await session.execute(update(Label).where(Label.id == label.id).values(state=LabelState.IN_USE))
            label = await get_label(session, label.id)
        return label
    values = {"id": uuid.uuid7(), "user_id": await require_user(session), "name": name}
    return (await session.execute(insert(Label).values(**values).returning(Label))).scalar_one()


async def _close_card(session: AsyncSession, label_id: UUID) -> None:
    """Close the card that asks about a suggested label, if it is open."""
    from jess.commands.decisions.effects import close  # noqa: PLC0415 - decisions use the items' commands
    from jess.commands.decisions.views import DecisionState  # noqa: PLC0415
    from jess.db.models import Decision  # noqa: PLC0415

    query = select(Decision).where(
        Decision.matter_key == f"labels.suggest:{label_id}", Decision.state == DecisionState.OPEN
    )
    for row in (await session.execute(query.with_for_update())).scalars().all():
        await close(session, row, DecisionState.DISMISSED, None)


async def close_suggestion(session: AsyncSession, name: str) -> None:
    """Forget the label of that name that isn't in use, with the card that asks about it."""
    unused = delete(Label).where(func.lower(Label.name) == name.lower(), Label.state != LabelState.IN_USE)
    for label_id in (await session.execute(unused.returning(Label.id))).scalars().all():
        await _close_card(session, label_id)


async def list_labels(session: AsyncSession) -> list[LabelListed]:
    counts = select(ItemLabel.label_id, func.count().label("number")).group_by(ItemLabel.label_id).subquery()
    query = (
        select(Label, func.coalesce(counts.c.number, 0))
        .outerjoin(counts, counts.c.label_id == Label.id)
        .order_by(func.lower(Label.name))
    )
    rows = await session.execute(query)
    return [LabelListed(**_label_view(label).model_dump(), items=items) for label, items in rows.all()]


class CreateLabel(Command[LabelView]):
    """A label by that name: the one there is, whatever its case, or a new one."""

    command = "labels.create"
    name: LabelName

    async def apply(self, session: AsyncSession) -> Done[LabelView]:
        label = await label_named(session, self.name)
        return Done(f'Added the label "{label.name}"', _label_view(label))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(name=f"Area {uuid.uuid4().hex[:8]}")


class LabelItem(Command[LabelView]):
    """Put a label on an item: one there is, by `label_id`, or by `name`, which makes a new one if needed."""

    command = "labels.add_to_item"
    item_id: UUID
    label_id: UUID | None = None
    name: LabelName | None = None

    @model_validator(mode="after")
    def _one_label(self) -> Self:
        if (self.label_id is None) == (self.name is None):
            msg = "Give a label_id or a name"
            raise ValueError(msg)
        return self

    async def apply(self, session: AsyncSession) -> Done[LabelView]:
        item = await get_item(session, self.item_id)
        if self.label_id is not None:
            label = await get_label(session, self.label_id)
        else:
            label = await label_named(session, self.name)  # pyright: ignore[reportArgumentType]
        values = {"id": uuid.uuid7(), "user_id": item.user_id, "item_id": item.id, "label_id": label.id}
        await session.execute(upsert(ItemLabel).values(**values).on_conflict_do_nothing())
        return Done(f'Labeled {quoted(item.title)} "{label.name}"', _label_view(label), space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "See the dentist")
        return cls(item_id=item.id, name=f"Health {uuid.uuid4().hex[:8]}")


class UnlabelItem(Command[None]):
    command = "labels.remove_from_item"
    item_id: UUID
    label_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        item, label = await get_item(session, self.item_id), await get_label(session, self.label_id)
        await session.execute(delete(ItemLabel).where(ItemLabel.item_id == item.id, ItemLabel.label_id == label.id))
        return Done(f'Took "{label.name}" off {quoted(item.title)}', None, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Plan the trip")
        label = await execute(
            session, LabelItem(item_id=item.id, name=f"Travel {uuid.uuid4().hex[:8]}"), actor=Actor.YOU
        )
        return cls(item_id=item.id, label_id=label.value.id)


class RenameLabel(Command[LabelView]):
    command = "labels.rename"
    label_id: UUID
    name: LabelName

    async def apply(self, session: AsyncSession) -> Done[LabelView]:
        old = (await get_label(session, self.label_id)).name
        # One Jess suggested, or you declined, is no label of yours: yours takes the name
        await close_suggestion(session, self.name)
        statement = update(Label).where(Label.id == self.label_id).values(name=self.name).returning(Label)
        try:
            label = (await session.execute(statement)).scalar_one()
        except IntegrityError as error:
            if isinstance(error.orig, UniqueViolation) and error.orig.diag.constraint_name == _UNIQUE_NAME:
                raise LabelNameTakenError(self.name) from error
            raise
        return Done(f'Renamed the label "{old}" to "{self.name}"', _label_view(label))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        label = await execute(session, CreateLabel(name=f"Fashion {uuid.uuid4().hex[:8]}"), actor=Actor.YOU)
        return cls(label_id=label.value.id, name=f"Clothes {uuid.uuid4().hex[:8]}")


class MergeLabels(Command[LabelView]):
    """Merge a label into another: its items get the other one, then it goes."""

    command = "labels.merge"
    label_id: UUID
    into_label_id: UUID

    async def apply(self, session: AsyncSession) -> Done[LabelView]:
        label, into = await get_label(session, self.label_id), await get_label(session, self.into_label_id)
        if label.id == into.id:
            return Done(f'Merged "{label.name}"', _label_view(into))
        has_both = select(ItemLabel.item_id).where(ItemLabel.label_id == into.id)
        await session.execute(delete(ItemLabel).where(ItemLabel.label_id == label.id, ItemLabel.item_id.in_(has_both)))
        await session.execute(update(ItemLabel).where(ItemLabel.label_id == label.id).values(label_id=into.id))
        # The views you keep follow it
        views = update(KeptView).where(KeptView.label_id == label.id)
        await session.execute(views.values(label_id=into.id))
        await session.execute(delete(Label).where(Label.id == label.id))
        return Done(f'Merged the label "{label.name}" into "{into.name}"', _label_view(into))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        suffix = uuid.uuid4().hex[:8]
        item = await example_item(session, "Book a massage")
        other = await example_item(session, "Go running", space_id=item.space_id)
        both = await execute(session, LabelItem(item_id=item.id, name=f"Wellbeing {suffix}"), actor=Actor.YOU)
        into = await execute(session, LabelItem(item_id=item.id, name=f"Health {suffix}"), actor=Actor.YOU)
        await execute(session, LabelItem(item_id=other.id, label_id=both.value.id), actor=Actor.YOU)
        return cls(label_id=both.value.id, into_label_id=into.value.id)


class RemoveLabel(Command[None]):
    """Remove a label. Its items stay as they are, without it."""

    command = "labels.remove"
    label_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        label = await get_label(session, self.label_id)
        await session.execute(delete(ItemLabel).where(ItemLabel.label_id == label.id))
        await session.execute(delete(Label).where(Label.id == label.id))
        return Done(f'Removed the label "{label.name}"', None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Water the plants")
        label = await execute(session, LabelItem(item_id=item.id, name=f"Home {uuid.uuid4().hex[:8]}"), actor=Actor.YOU)
        return cls(label_id=label.value.id)
