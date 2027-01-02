"""What was decided of a piece, and what it became, with the version it then had (tech §4.8)."""

import uuid
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.decisions.views import database_now
from jess.commands.imports.comparing import one_at_a_time
from jess.commands.imports.versions import KINDS, versions_now
from jess.commands.imports.views import Comparison, Decision, ImportState, PieceNotFoundError
from jess.commands.layer import Command, CommandError, Done
from jess.db.import_models import ImportPiece, ImportRow
from jess.db.user import require_user

# The columns it is written in
type _Answer = dict[str, object]


class Became(BaseModel):
    """`kind`: one of `versions.KINDS`."""

    kind: str
    id: UUID


class Decided(BaseModel):
    piece_id: UUID
    decision: Decision
    # None: it became nothing, or is still what it was
    became: Became | None = None
    # Of one left out, and only of one: why
    reason: str | None = None


class BecameNothingError(CommandError):
    code = "became_nothing"

    def __init__(self) -> None:
        super().__init__("What this became isn't there")


class DecidePieces(Command[None]):
    """Your answer about some pieces. Undone, they wait for one again."""

    command = "imports.decide"
    only_yours = True
    decided: Annotated[list[Decided], Field(min_length=1)]

    async def apply(self, session: AsyncSession) -> Done[None]:
        await decide(session, self.decided)
        kept = sum(each.decision is Decision.KEPT for each in self.decided)
        refused = sum(each.decision is Decision.REFUSED for each in self.decided)
        said = [f"{count} {word}" for count, word in ((kept, "kept"), (refused, "refused")) if count]
        return Done(f"Of what you imported: {', '.join(said)}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        user_id, import_id, piece_id = await require_user(session), uuid.uuid7(), uuid.uuid7()
        now = await database_now(session)
        values = {"source": "An old notebook", "state": ImportState.READY, "read_at": now}
        await session.execute(insert(ImportRow).values(id=import_id, user_id=user_id, **values))
        piece = {"file": 1, "path": "ideas.md", "media_type": "text/plain", "readable": True, "sha256": "a" * 64}
        await session.execute(
            insert(ImportPiece).values(
                id=piece_id, user_id=user_id, import_id=import_id, compared=Comparison.NEW, **piece
            )
        )
        return cls(decided=[Decided(piece_id=piece_id, decision=Decision.REFUSED)])


async def decide(session: AsyncSession, decided: list[Decided], *, answers_too: bool = True) -> None:
    """
    In the change set of the command that calls it: with what it made of the pieces, undone together.

    `answers_too`: False notes only what became of pieces answered before, so your answer can still be undone.
    """
    ids = [each.piece_id for each in decided]
    sources = select(ImportRow.source).join(ImportPiece, ImportPiece.import_id == ImportRow.id)
    # Before the rows: a dump being read holds it as it refers to them
    await one_at_a_time(session, *(await session.execute(sources.where(ImportPiece.id.in_(ids)).distinct())).scalars())
    query = select(ImportPiece.id).where(ImportPiece.id.in_(ids), ImportPiece.left_out.is_(False))
    if set((await session.execute(query.with_for_update())).scalars()) != set(ids):
        raise PieceNotFoundError
    now = await database_now(session)
    became = [(each.became.kind, str(each.became.id)) for each in decided if each.became is not None]
    if any(kind not in KINDS for kind, _ in became):
        raise BecameNothingError
    versions = await versions_now(session, became)
    answers: dict[UUID, _Answer] = {}
    for each in decided:
        values: _Answer = {}
        if answers_too:
            values |= {"decision": each.decision, "decided_at": now, "reason": each.reason}
        if each.became is not None:
            kind, ref = each.became.kind, str(each.became.id)
            if (version := versions.get((kind, ref))) is None:
                raise BecameNothingError
            values |= {"became_kind": kind, "became_ref": ref, "became_version": version}
        answers[each.piece_id] = values
    for piece_id, values in (await _in_later_dumps(session, answers) | answers).items():
        await session.execute(update(ImportPiece).where(ImportPiece.id == piece_id).values(**values))


async def _in_later_dumps(session: AsyncSession, answers: dict[UUID, _Answer]) -> dict[UUID, _Answer]:
    """
    The same things in the dumps read since, which the next one is compared with.

    An answer goes on while the content is the same, and what it became always, until one has an answer of its own.
    """
    found: dict[UUID, _Answer] = {}
    earlier, later = aliased(ImportPiece), ImportPiece
    # One that was only carried over from the earlier one isn't its own
    is_open = or_(later.decided_at.is_(None), later.decided_at == earlier.decided_at)
    became_open = or_(later.became_ref.is_(None), later.became_ref == earlier.became_ref)
    query = select(later.id, earlier.id, later.sha256 == earlier.sha256, is_open, became_open).join(
        earlier, later.earlier_id == earlier.id
    )
    going = answers
    while going:
        rows = (await session.execute(query.where(earlier.id.in_(going)))).all()
        next_ones: dict[UUID, _Answer] = {}
        for later_id, earlier_id, same, answer_open, thing_open in rows:
            carried = {
                name: value
                for name, value in going[earlier_id].items()
                if (thing_open if name.startswith("became") else same and answer_open)
            }
            if carried and later_id not in answers:
                next_ones[later_id] = carried
        found |= next_ones
        going = next_ones
    return found
