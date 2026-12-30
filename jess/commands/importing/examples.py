"""An import at each step, for the examples of its commands."""

import uuid
from typing import Any
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.importing.becoming import (
    ChangeThings,
    KeptOption,
    NewQuestion,
    NewThing,
    Outcome,
    PartKind,
    TaskBecomes,
)
from jess.commands.importing.moving import note
from jess.commands.importing.proposing import ProposePart, get_part
from jess.commands.imports.deciding import DecidePieces
from jess.commands.layer import Actor, execute
from jess.commands.reviews.examples import example_run
from jess.db.import_models import ImportPiece
from jess.db.import_part_models import ImportPart
from jess.db.user import require_user


async def _piece(session: AsyncSession) -> ImportPiece:
    asked = await DecidePieces.example(session)
    query = select(ImportPiece).where(ImportPiece.id == asked.decided[0].piece_id)
    return (await session.execute(query)).scalar_one()


async def example_grouping(session: AsyncSession) -> dict[str, Any]:
    piece, run_id = await _piece(session), await example_run(session)
    await note(session, piece.import_id, going="grouping", go_run_id=run_id)
    part = {"kind": PartKind.TASKS, "title": "Garden", "piece_ids": [piece.id]}
    return {"import_id": piece.import_id, "run_id": run_id, "page": "A list for the garden", "parts": [part]}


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
    return {"part_id": values["id"], "run_id": run_id, "things": (thing,), "questions": (question,)}


async def example_to_ask(session: AsyncSession) -> UUID:
    part = await example_asked(session, ask=False)
    return part.id


async def example_asked(session: AsyncSession, *, ask: bool = True) -> ImportPart:
    """`ask`: with its card. Else it waits for one."""
    command = ProposePart.model_validate(await example_prepared(session))
    await execute(session, command, actor=Actor.JESS)
    if not ask:
        await session.execute(update(ImportPart).where(ImportPart.id == command.part_id).values(state="prepared"))
    return await get_part(session, command.part_id)
