"""
Which items and labels hold words that may be someone else's (tech §1.3).

Those that came from outside (`items.tainted`), and those a tainted run wrote in since: its title, its notes, whom it
waits on, or its log. A label is one whose name a tainted run wrote. Taint only spreads, so rewriting them yourself doesn't clear one.
"""

from collections.abc import Collection
from typing import Any
from uuid import UUID

from sqlalchemy import ColumnElement, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.models import Change, Item, ItemEvent, Label, WaitingOn
from jess.db.time_models import Run


def _changed(table: str, *columns: str) -> Any:  # noqa: ANN401 - a query of ids
    """The rows of a table whose words a tainted run wrote."""
    tainted = select(Run.change_set_id).where(Run.tainted, Run.change_set_id.is_not(None))
    wrote = or_(*(Change.after.has_key(name) for name in columns))
    return select(Change.row_id).where(Change.change_set_id.in_(tainted), Change.table_name == table, wrote)


def title_is_outside() -> ColumnElement[bool]:
    """A condition on `items`."""
    return or_(Item.tainted, Item.id.in_(_changed("items", "title")))


def label_is_outside() -> ColumnElement[bool]:
    """A condition on `labels`."""
    return Label.id.in_(_changed("labels", "name"))


def _whole_is_outside() -> ColumnElement[bool]:
    waits = select(WaitingOn.item_id).where(WaitingOn.id.in_(_changed("waiting_on", "who", "what")))
    noted = select(ItemEvent.item_id).join(Run, Run.id == ItemEvent.run_id).where(Run.tainted, ItemEvent.text != "")
    wrote = _changed("items", "title", "body")
    return or_(Item.tainted, Item.id.in_(wrote), Item.id.in_(waits), Item.id.in_(noted))


async def outside_items(session: AsyncSession, titles: Collection[UUID], whole: Collection[UUID] = ()) -> set[UUID]:
    """Of these items, those whose title, or for `whole` ones anything in them, may be someone else's words."""
    if not titles and not whole:
        return set()
    query = select(Item.id).where(
        or_(Item.id.in_(titles) & title_is_outside(), Item.id.in_(whole) & _whole_is_outside())
    )
    return set((await session.execute(query)).scalars())


async def outside_labels(session: AsyncSession) -> set[UUID]:
    """Of all your labels: they are few."""
    return set((await session.execute(select(Label.id).where(label_is_outside()))).scalars())
