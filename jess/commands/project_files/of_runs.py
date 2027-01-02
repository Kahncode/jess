"""
Which files a run reaches (tech §1.4): those of its own project, or of its space's projects when it is about none.

What it is about is its item, or those of its chat. About nothing, it reaches no file. A tool asks here each time, by the
database: nothing the model says widens it.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Preset
from jess.commands.items.projects import nearest_project
from jess.commands.layer import NotFoundError
from jess.commands.project_files.rows import find_row
from jess.commands.runs.leases import HeldRun
from jess.db.chat_models import ChatItem
from jess.db.models import Item
from jess.db.project_file_models import ProjectFile


class NotItsProjectError(NotFoundError):
    """Said of a project that isn't there too: a run isn't told which."""

    def __init__(self) -> None:
        super().__init__("Not a project of this chat or task, so its files aren't given to it")


async def projects_of_run(session: AsyncSession, held: HeldRun) -> list[UUID]:
    """In the order its items came."""
    items = [] if held.item_id is None else [held.item_id]
    if held.about_chat_id is not None:
        linked = select(ChatItem.item_id).where(ChatItem.chat_id == held.about_chat_id).order_by(ChatItem.id)
        items += (await session.execute(linked)).scalars().all()
    found: dict[UUID, None] = {}
    for item_id in items:
        if (project := await nearest_project(session, item_id)) is not None:
            found[project] = None
            continue
        space = select(Item.space_id).where(Item.id == item_id).scalar_subquery()
        there = select(Item.id).where(Item.preset == Preset.PROJECT, Item.space_id == space).order_by(Item.id)
        found |= dict.fromkeys((await session.execute(there)).scalars())
    return list(found)


async def check_project(session: AsyncSession, held: HeldRun, project_id: UUID) -> None:
    if project_id not in await projects_of_run(session, held):
        raise NotItsProjectError


async def file_of_run(session: AsyncSession, held: HeldRun, file_id: UUID) -> ProjectFile:
    row = await find_row(session, file_id)
    await check_project(session, held, row.project_id)
    return row
