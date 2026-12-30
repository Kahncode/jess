"""What an agent does with its key: add an item, change one, each as one change set (tech §1.20)."""

from collections.abc import Sequence
from datetime import date
from typing import Any, Self
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.agent_keys.items import After, Kind, NewThing, ThingChanges, space_named, what_blocks
from jess.commands.agent_keys.keys import example_key
from jess.commands.items.body import SaveBody
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import Body, Estimate, ItemView, OriginKind, Preset, Priority, Title, get_item, view
from jess.commands.items.create import CreateItem, example_item
from jess.commands.items.links import Link, LinkKind, Unlink
from jess.commands.layer import Actor, AgentsRight, Command, Done, execute
from jess.db.agent import Agent
from jess.db.models import Item, ItemLink


async def _put_after(session: AsyncSession, item_id: UUID, after: Sequence[UUID]) -> bool:
    """Whether what must be done before it changed. A link to an item the key can't see stays."""
    before, wanted = {each.id for each in await what_blocks(session, item_id)}, set(after)
    for each in sorted(wanted - before):
        await Link(kind=LinkKind.BLOCKS, from_item_id=each, to_item_id=item_id).apply(session)
    gone = select(ItemLink.id).where(
        ItemLink.to_item_id == item_id,
        ItemLink.kind == LinkKind.BLOCKS,
        ItemLink.from_item_id.in_(before - wanted),
    )
    for link_id in (await session.scalars(gone)).all():
        await Unlink(link_id=link_id).apply(session)
    return before != wanted


class AddForAgent(Command[ItemView]):
    """What an agent adds: yours at once with a trusted key, else a candidate that waits for your yes."""

    command = "agents.add_item"
    agents_right = AgentsRight.ADD
    key_id: UUID
    trusted: bool
    title: Title
    kind: Kind = Preset.TASK
    space_id: UUID | None = None
    parent_id: UUID | None = None
    notes: Body = ""
    priority: Priority | None = None
    due: date | None = None
    estimate_min: Estimate | None = None
    after: After = ()

    @classmethod
    async def of(cls, session: AsyncSession, agent: Agent, new: NewThing) -> Self:
        placed = new.space is not None or new.parent_id is None
        space_id = await space_named(session, agent, new.space) if placed else None
        return cls(**new.model_dump(exclude={"space"}), space_id=space_id, key_id=agent.key_id, trusted=agent.trusted)

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        given: dict[str, Any] = self.model_dump(include={"title", "space_id", "parent_id", "priority", "due"})
        given |= {"estimate_min": self.estimate_min, "preset": self.kind, "body": self.notes}
        given |= {"origin_kind": OriginKind.AGENT, "origin_ref": self.key_id, "tainted": not self.trusted}
        done = await CreateItem(**given).apply(session)
        item_id = done.value.id
        if not self.trusted:
            await session.execute(update(Item).where(Item.id == item_id).values(state="candidate"))
        await _put_after(session, item_id, self.after)
        return Done(done.summary, view(await get_item(session, item_id)), space_id=done.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        first = await example_item(session, "Order the certificate")
        key = await example_key(session, space_ids=(first.space_id,))
        given: dict[str, Any] = {"space_id": first.space_id, "notes": "By the end of the month.", "after": (first.id,)}
        return cls(key_id=key.id, trusted=False, title="Renew the certificate", **given)


async def example_added(session: AsyncSession) -> ItemView:
    """An item an agent added, waiting for a yes, for a command's example."""
    return (await execute(session, await AddForAgent.example(session), actor=Actor.JESS)).value


class UpdateForAgent(Command[ItemView]):
    """Change an item's facets, its notes and what it waits for, in one change set."""

    command = "agents.update_item"
    agents_right = AgentsRight.UPDATE
    item_id: UUID
    changes: ThingChanges

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        changes = self.changes
        fields = changes.model_fields_set - {"notes", "notes_version", "after"}
        done = await ChangeItem(item_id=self.item_id, **{name: getattr(changes, name) for name in fields}).apply(
            session
        )
        more: list[str] = []
        if changes.notes is not None:
            if changes.notes != done.value.body:
                more.append("notes")
            saved = SaveBody(item_id=self.item_id, body=changes.notes, base_revision_id=changes.notes_version)
            await saved.apply(session)
        if changes.after is not None and await _put_after(session, self.item_id, changes.after):
            more.append("what comes before it")
        # `Changed "X": due date`, or `Changed "X"` alone
        joined = ": " if done.summary.endswith('"') else ", "
        summary = joined.join([done.summary, ", ".join(more)]) if more else done.summary
        item = view(await get_item(session, self.item_id))
        return Done(summary, item, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        first = await example_item(session, "Order the certificate")
        item = await example_item(session, "Renew it", space_id=first.space_id, body="Soon.")
        changes = ThingChanges(
            due=date(2027, 2, 1), notes="Now.", notes_version=item.body_revision_id, after=(first.id,)
        )
        return cls(item_id=item.id, changes=changes)
