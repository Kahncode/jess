"""An import at each step, for the examples of its commands."""

import uuid
from datetime import time
from typing import Any
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.importing.becoming import (
    ChangeThings,
    KeptOption,
    NewCard,
    NewQuestion,
    NewThing,
    Outcome,
    PartKind,
    TaskBecomes,
)
from jess.commands.importing.moving import note
from jess.commands.importing.proposing import ProposePart, get_part
from jess.commands.importing.work import RoutineBecomes, ScriptBecomes
from jess.commands.imports.deciding import DecidePieces
from jess.commands.layer import Actor, execute
from jess.commands.reviews.examples import example_run
from jess.commands.routines.schedule import AtTime
from jess.commands.routines.spec import ScriptPart
from jess.commands.spaces import CreateSpace
from jess.db.import_models import ImportPiece
from jess.db.import_part_models import ImportPart, ImportThing
from jess.db.models import Space
from jess.db.user import require_user
from jess.library.tree import is_script, script_name


async def _piece(session: AsyncSession) -> ImportPiece:
    asked = await DecidePieces.example(session)
    query = select(ImportPiece).where(ImportPiece.id == asked.decided[0].piece_id)
    return (await session.execute(query)).scalar_one()


async def example_grouping(session: AsyncSession) -> dict[str, Any]:
    piece, run_id = await _piece(session), await example_run(session)
    values = {"import_id": piece.import_id, "user_id": piece.user_id, "compared": piece.compared, "sha256": "b" * 64}
    values |= {"file": 2, "path": "cache.txt", "media_type": "text/plain", "readable": True}
    await session.execute(insert(ImportPiece).values(id=(old := uuid.uuid7()), **values))
    await note(session, piece.import_id, going="grouping", go_run_id=run_id)
    part = {"kind": PartKind.TASKS, "title": "Garden", "piece_ids": [piece.id]}
    return {"import_id": piece.import_id, "run_id": run_id, "page": "A list for the garden", "parts": [part]} | {
        "left_out": [("Nobody needs it", [old])]
    }


async def example_prepared(session: AsyncSession) -> dict[str, Any]:
    piece, run_id = await _piece(session), await example_run(session)
    await note(session, piece.import_id, going="parts")
    values = {"id": uuid.uuid7(), "user_id": await require_user(session), "import_id": piece.import_id, "position": 0}
    values |= {"kind": PartKind.TASKS, "title": "Garden", "state": "preparing", "run_id": run_id}
    await session.execute(insert(ImportPart).values(**values))
    await session.execute(update(ImportPiece).where(ImportPiece.id == piece.id).values(part_id=values["id"]))
    thing = NewThing(
        piece_ids=(piece.id,),
        becomes=TaskBecomes(title="Order seeds"),
        why="It is on the list",
        outcome=Outcome.PROPOSED,
    )
    question = NewQuestion(
        title="Is the garden still going?",
        options=(
            KeptOption(label="Yes"),
            KeptOption(label="Not now", changes=(ChangeThings(things=(0,), someday=True),)),
        ),
    )
    return {"part_id": values["id"], "run_id": run_id, "cards": (NewCard(things=(thing,), questions=(question,)),)}


async def example_work(session: AsyncSession) -> tuple[UUID, UUID]:
    """A script you kept that is still to be written, and the routine, off, that is to run it."""
    from jess.commands.routines.rows import list_routines  # noqa: PLC0415 - as below

    script = ScriptBecomes(name="frost_warning", does="Says when it will freeze")
    parts = (ScriptPart(script="frost_warning"),)
    schedule = AtTime(at=time(8), days=(1,))
    routine = RoutineBecomes(name="Frost", does="Says when it will freeze", schedule=schedule, parts=parts)
    things = await _kept(session, script, routine)
    return things[0], next(each.id for each in await list_routines(session) if each.name == "Frost")


async def example_made(session: AsyncSession) -> UUID:
    """A script you kept, in use since."""
    from jess.commands.library.drafts import UseDraft  # noqa: PLC0415 - as below

    used = await UseDraft.example(session)
    await execute(session, used, actor=Actor.YOU)
    name = next(script_name(each) for each in used.files if is_script(each))
    return (await _kept(session, ScriptBecomes(name=name, does="Says hello", update=True)))[0]


async def _kept(session: AsyncSession, *of: ScriptBecomes | RoutineBecomes) -> list[UUID]:
    """The things of a part you said yes to."""
    from jess.commands.importing.answering import KeepPart  # noqa: PLC0415 - its own example is made here

    await example_space(session)
    prepared = await example_prepared(session)
    pieces = prepared["cards"][0].things[0].piece_ids
    things = tuple(
        NewThing(piece_ids=pieces, becomes=each, why="It still runs", outcome=Outcome.PROPOSED) for each in of
    )
    await session.execute(update(ImportPart).where(ImportPart.id == prepared["part_id"]).values(kind=PartKind.WORK))
    command = ProposePart.model_validate(prepared | {"cards": (NewCard(things=things),)})
    await execute(session, command, actor=Actor.JESS)
    await execute(session, KeepPart(part_id=command.part_id), actor=Actor.YOU)
    query = select(ImportThing.id).where(ImportThing.part_id == command.part_id).order_by(ImportThing.position)
    return list((await session.execute(query)).scalars())


async def example_to_ask(session: AsyncSession) -> UUID:
    part_id = (await example_prepared(session))["part_id"]
    ready = update(ImportPart).where(ImportPart.id == part_id).values(state="prepared", run_id=None)
    await session.execute(ready)
    return part_id


async def example_space(session: AsyncSession) -> None:
    if (await session.execute(select(Space.id).limit(1))).first() is None:
        await execute(session, CreateSpace(name="Garden"), actor=Actor.YOU)


async def example_asked(session: AsyncSession) -> ImportPart:
    """With its card, and a space to keep things in."""
    await example_space(session)
    command = ProposePart.model_validate(await example_prepared(session))
    await execute(session, command, actor=Actor.JESS)
    return await get_part(session, command.part_id)
