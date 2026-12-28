"""What was decided of a piece, and what it became, with the version it then had (tech §4.8)."""

import uuid
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.imports.versions import KINDS, versions_now
from jess.commands.imports.views import Comparison, Decision, ImportState, PieceNotFoundError
from jess.commands.layer import Command, CommandError, Done
from jess.db.import_models import ImportPiece, ImportRow
from jess.db.user import require_user


class Became(BaseModel):
    """`kind`: one of `versions.KINDS`."""

    kind: str
    id: UUID


class Decided(BaseModel):
    piece_id: UUID
    decision: Decision
    # None: it became nothing, or is still what it was
    became: Became | None = None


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
        refused = len(self.decided) - kept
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


async def decide(session: AsyncSession, decided: list[Decided]) -> None:
    """In the change set of the command that calls it: with what it made of the pieces, undone together."""
    ids = [each.piece_id for each in decided]
    query = select(ImportPiece.id).where(ImportPiece.id.in_(ids), ImportPiece.left_out.is_(False))
    if set((await session.execute(query.with_for_update())).scalars()) != set(ids):
        raise PieceNotFoundError
    now = await database_now(session)
    became = [(each.became.kind, str(each.became.id)) for each in decided if each.became is not None]
    if any(kind not in KINDS for kind, _ in became):
        raise BecameNothingError
    versions = await versions_now(session, became)
    for each in decided:
        values: dict[str, object] = {"decision": each.decision, "decided_at": now}
        if each.became is not None:
            kind, ref = each.became.kind, str(each.became.id)
            if (version := versions.get((kind, ref))) is None:
                raise BecameNothingError
            values |= {"became_kind": kind, "became_ref": ref, "became_version": version}
        await session.execute(update(ImportPiece).where(ImportPiece.id == each.piece_id).values(**values))
