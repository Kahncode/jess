"""Helpers for the item tests: items made through their commands, and large trees made at once."""

from typing import Any
from uuid import UUID

from sqlalchemy import exists, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor, Command, execute
from jess.commands.items.common import ItemView, Preset
from jess.commands.items.create import CreateItem
from jess.commands.layer import ChangeSetRow, recording
from jess.commands.people.addresses import Whose
from jess.commands.people.views import Channel
from jess.commands.spaces import CreateSpace
from jess.db.people_models import ContactAddress


async def run[T](session: AsyncSession, command: Command[T]) -> T:
    return (await execute(session, command, actor=Actor.YOU)).value


async def space(session: AsyncSession, name: str) -> UUID:
    return (await run(session, CreateSpace(name=name))).id


async def item(session: AsyncSession, title: str, **fields: Any) -> ItemView:  # noqa: ANN401
    return await run(session, CreateItem(title=title, **fields))


async def big_project(session: AsyncSession, space_id: UUID, size: int) -> UUID:
    """A project with `size` items under it, ten per sub-project, recorded as one change set."""
    project = await item(session, "Big project", preset=Preset.PROJECT, space_id=space_id)
    columns = "id, user_id, space_id, parent_id, title, preset, done_kind, origin_kind"
    async with recording(session, ChangeSetRow(actor=Actor.YOU, summary="Added a big project")):
        await session.execute(
            text(
                f"INSERT INTO items ({columns}) SELECT uuidv7(), jess_user_id(), :space, :project, 'Part ' || n,"  # noqa: S608
                " 'project', 'finite', 'you' FROM generate_series(1, :parts) n ORDER BY n"
            ),
            {"space": space_id, "project": project.id, "parts": size // 10},
        )
        await session.execute(
            text(
                f"INSERT INTO items ({columns}) SELECT uuidv7(), jess_user_id(), :space, p.id, p.title || ' task ' || n,"  # noqa: S608
                " 'task', 'finite', 'you' FROM items p, generate_series(1, 9) n WHERE p.parent_id = :project"
                " ORDER BY p.id, n"
            ),
            {"space": space_id, "project": project.id},
        )
    return project.id


async def is_known(session: AsyncSession, whose: Whose, channel: Channel, address: str) -> bool:
    """Whether this is theirs, and not only by someone's claim."""
    query = select(exists().where(whose.is_at(channel, address), ContactAddress.claimed_by.is_(None)))
    return bool((await session.execute(query)).scalar_one())
