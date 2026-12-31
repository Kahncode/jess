"""Where each piece of an answered part ends (tech §4.8): kept, refused by you, or left out by Jess, and what it became."""

from collections.abc import Mapping, Sequence
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.importing.becoming import Outcome
from jess.commands.imports.deciding import Became, Decided, decide
from jess.commands.imports.views import Decision
from jess.db.import_part_models import ImportPart, ImportThing


async def settle_pieces(
    session: AsyncSession, part: ImportPart, things: Sequence[ImportThing], became: Mapping[UUID, Sequence[UUID]]
) -> None:
    """
    `became`: of each thing made, the item of each of its pieces.

    A file with more in it than one card holds is on several: it is decided with the last of them, by them all.
    """
    mine = {piece_id for each in things for piece_id in each.piece_ids}
    query = (
        select(ImportThing, ImportPart.answer)
        .join(ImportPart, ImportPart.id == ImportThing.part_id)
        .where(ImportPart.import_id == part.import_id, ImportPart.id != part.id, ImportThing.piece_ids.overlap(mine))
    )
    elsewhere = (await session.execute(query.execution_options(populate_existing=True))).all()
    waiting = {piece_id for thing, answer in elsewhere if answer is None for piece_id in thing.piece_ids}
    decided = _decided([*things, *(thing for thing, _ in elsewhere)], became)
    if now := [each for each in decided if each.piece_id in mine - waiting]:
        await decide(session, now)


def _decided(things: Sequence[ImportThing], became: Mapping[UUID, Sequence[UUID]]) -> list[Decided]:
    """Of each piece, once: kept when anything of it was, else refused by you, else left out by Jess."""
    found: dict[UUID, Decided] = {}
    rank = {Outcome.PROPOSED: 2, Outcome.SKIPPED: 1, Outcome.LEFT_OUT: 0}
    for each in sorted(things, key=lambda thing: -rank[Outcome(thing.outcome)]):
        item_of = dict(zip(each.piece_ids, became.get(each.id, ()), strict=False))
        for piece_id in each.piece_ids:
            if piece_id in found:
                continue
            if each.outcome == Outcome.LEFT_OUT:
                found[piece_id] = Decided(piece_id=piece_id, decision=Decision.LEFT_OUT, reason=each.why)
            elif each.outcome == Outcome.SKIPPED:
                found[piece_id] = Decided(piece_id=piece_id, decision=Decision.REFUSED)
            else:
                item = Became(kind="item", id=item_of[piece_id]) if piece_id in item_of else None
                found[piece_id] = Decided(piece_id=piece_id, decision=Decision.KEPT, became=item)
    return list(found.values())
