"""
A new label (features §4): suggested once when three open items share an area of life that none of your labels covers.

Jess names the area as it sorts what you add (`captures.interpreting`), and code counts. The label is kept as
`suggested` with its card, and as `declined` after your no: neither is suggested again. An area never comes from outside
material, whose words would then be in Jess's card and in what it reads beside your own.
"""

from typing import Any, Self, override
from uuid import UUID, uuid4, uuid7

from sqlalchemy import exists, func, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import LabelBeside, LabelFor
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ConfirmAnswer, ConfirmPayload, Template
from jess.commands.decisions.views import DecisionView
from jess.commands.injection.origins import label_is_outside
from jess.commands.items.common import OPEN_STATUSES
from jess.commands.items.create import example_item
from jess.commands.items.labels import LabelName, LabelState, get_label
from jess.commands.items.projects import project_of
from jess.commands.layer import Actor, Command, Done, execute
from jess.db.learning_models import ItemArea
from jess.db.models import Item, ItemLabel, Label, Space
from jess.db.user import require_user
from jess.jobs import defer, job

KIND = "labels.suggest"
_ENOUGH = 3


async def note_area(session: AsyncSession, item_id: UUID, area: str) -> None:
    """In the command that adds your item: its area, and a look at whether enough others share it."""
    values = {"id": uuid7(), "user_id": await require_user(session), "item_id": item_id, "name": area}
    await session.execute(upsert(ItemArea).values(**values).on_conflict_do_nothing(index_elements=["item_id"]))
    await defer(session, suggest_label, name=area)


async def areas_named(session: AsyncSession) -> list[str]:
    """Those noted or declined, for the model to name the same one alike. Not those that are labels in use, nor a name from outside."""
    in_use = select(func.lower(Label.name)).where(Label.state == LabelState.IN_USE)
    noted = select(ItemArea.name).where(func.lower(ItemArea.name).not_in(in_use))
    known = select(Label.name).where(Label.state != LabelState.IN_USE, ~label_is_outside())
    return sorted((await session.execute(noted.union(known))).scalars())


async def _sharing(session: AsyncSession, name: str) -> list[Item]:
    """The open items of that area with no label in use, the oldest first."""
    labeled = exists().where(
        ItemLabel.item_id == Item.id, ItemLabel.label_id == Label.id, Label.state == LabelState.IN_USE
    )
    query = select(Item).join(ItemArea, ItemArea.item_id == Item.id)
    query = query.where(func.lower(ItemArea.name) == name.lower(), Item.status.in_(OPEN_STATUSES), ~labeled)
    return list((await session.execute(query.order_by(Item.id))).scalars())


@job(name="labels.suggest")
async def suggest_label(session: AsyncSession, name: str) -> None:
    # Until the transaction ends: one capture queues a job for each of its things, and those of one area take turns
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"{KIND}:{await require_user(session)}:{name.lower()}"},
    )
    there = select(Label.id).where(func.lower(Label.name) == name.lower())
    if (await session.execute(there)).first() is None and len(await _sharing(session, name)) >= _ENOUGH:
        await execute(session, SuggestLabel(name=name), actor=Actor.JESS)


class SuggestLabel(Command[None]):
    """Keep the label as suggested, and ask."""

    command = "labels.suggest"
    name: LabelName

    async def apply(self, session: AsyncSession) -> Done[None]:
        label_id = uuid7()
        values = {"id": label_id, "user_id": await require_user(session), "state": LabelState.SUGGESTED}
        await session.execute(insert(Label).values(**values, name=self.name))
        payload = ConfirmPayload(
            title=f"Do you want a label for {self.name}?",
            line="Several of your tasks are about it, and none of your labels fit.",
            yes_label="Add the label",
            no_label="No label for this",
        )
        await RaiseDecision(kind=KIND, matter_key=f"{KIND}:{label_id}", payload=payload).apply(session)
        return Done(f'Suggested the label "{self.name}"', None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(name=f"Garden {uuid4().hex[:8]}")


async def _example(session: AsyncSession) -> UUID:
    """A suggested label, with an item of its area."""
    name = f"Garden {uuid4().hex[:8]}"
    await execute(session, SuggestLabel(name=name), actor=Actor.JESS)
    await execute(
        session, NoteArea(item_id=(await example_item(session, "Order seeds")).id, name=name), actor=Actor.YOU
    )
    return (await session.execute(select(Label.id).where(Label.name == name))).scalar_one()


class NoteArea(Command[None]):
    """The area of an item none of your labels fits."""

    command = "items.note_area"
    item_id: UUID
    name: LabelName

    async def apply(self, session: AsyncSession) -> Done[None]:
        await note_area(session, self.item_id, self.name)
        return Done("Noted what it is about", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(item_id=(await example_item(session, "Prune the apple tree")).id, name="Garden")


class AddSuggestedLabel(Command[None]):
    """Your yes: the label is in use, on every open item of its area that has none."""

    command = "labels.add_suggested"
    label_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        label = await get_label(session, self.label_id)
        items = await _sharing(session, label.name)
        await session.execute(update(Label).where(Label.id == label.id).values(state=LabelState.IN_USE))
        for each in items:
            values = {"id": uuid7(), "user_id": each.user_id, "item_id": each.id, "label_id": label.id}
            await session.execute(upsert(ItemLabel).values(**values).on_conflict_do_nothing())
        on = "1 task" if len(items) == 1 else f"{len(items)} tasks"
        return Done(f"{label.name} added, on {on}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(label_id=await _example(session))


class DeclineLabel(Command[None]):
    """Your no. One you made yourself since stays."""

    command = "labels.decline"
    label_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        name = (await get_label(session, self.label_id)).name
        suggested = update(Label).where(Label.id == self.label_id, Label.state == LabelState.SUGGESTED)
        await session.execute(suggested.values(state=LabelState.DECLINED))
        return Done(f"No label. I won't suggest {name} again.", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(label_id=await _example(session))


class LabelSuggestion(DecisionKind):
    name = KIND
    template = Template.CONFIRM
    undated = "A suggestion: nothing waits for it"

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        label_id = UUID(card.matter_key.removeprefix(f"{KIND}:"))
        yes = isinstance(answer, ConfirmAnswer) and answer.confirmed
        return AddSuggestedLabel(label_id=label_id) if yes else DeclineLabel(label_id=label_id)

    @override
    async def beside(self, session: AsyncSession, card: DecisionView) -> LabelBeside | None:
        query = select(Label.name).where(Label.id == UUID(card.matter_key.removeprefix(f"{KIND}:")))
        if (name := (await session.execute(query)).scalar_one_or_none()) is None:
            return None
        spaces = dict((await session.execute(select(Space.id, Space.name))).all())
        items = [
            LabelFor(
                item_id=each.id,
                title=each.title,
                where=await project_of(session, each.parent_id) or spaces[each.space_id],
            )
            for each in await _sharing(session, name)
        ]
        return LabelBeside(items=items)


register_kind(LabelSuggestion())
