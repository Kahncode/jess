"""What a piece says, read again from the dump as long as it is there (tech §4.8)."""

import asyncio
from collections import defaultdict
from collections.abc import Collection
from contextlib import nullcontext
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.imports.folder import Dumps
from jess.commands.imports.views import DumpDeletedError, DumpMissingError, PieceNotFoundError, get_import
from jess.commands.layer import CommandError
from jess.db.import_models import ImportPiece
from jess.parsing.archives import Sifting
from jess.parsing.model import Asked, ParseError, WantedRows
from jess.parsing.sifting import CSV


class PieceContent(BaseModel):
    """Without its secrets: all that a model may ever be given of a dump."""

    path: str
    media_type: str
    # None: it has no words that can be read, such as a picture
    text: str | None


class OnlySecretsError(CommandError):
    code = "only_secrets"

    def __init__(self) -> None:
        super().__init__("There is nothing in this one but keys or passwords")


class HasSecretsError(CommandError):
    """Or it is a row, which has no file of its own."""

    code = "text_only"

    def __init__(self) -> None:
        super().__init__("I only show the text of this one, without the keys and passwords in it")


class UnreadablePieceError(CommandError):
    code = "unreadable"


async def read_piece(session: AsyncSession, import_id: UUID, piece_id: UUID) -> PieceContent:
    piece, _ = await _open(session, import_id, piece_id)
    said = PieceContent(path=piece.path, media_type=piece.media_type, text=None)
    if not piece.readable:
        return said
    try:
        return said.model_copy(update={"text": (await texts_of(import_id, [piece]))[piece.id]})
    except ParseError as error:
        raise UnreadablePieceError(str(error)) from None


async def texts_of(
    import_id: UUID, pieces: Collection[ImportPiece], sifting: Sifting | None = None
) -> dict[UUID, str | None]:
    """
    What each says, without its secrets; None: it can't be read. A table is read once for all of its rows.

    `sifting`: the caller's, to ask several times of one process, as starting one is slow.
    `ParseError` when the only one asked for couldn't be read. `DumpMissingError` when its file isn't there.
    """
    dump, together = (
        Dumps.configured().of(import_id),
        defaultdict[tuple[int, str | None, bool], list[ImportPiece]](list),
    )
    for each in pieces:
        together[each.file, each.table_name, each.row_number is not None].append(each)
    said: dict[UUID, str | None] = {each.id: None for each in pieces}
    async with nullcontext(sifting) if sifting else Sifting() as asking:
        for (file, table, is_row), some in together.items():
            if not some[0].readable:
                continue
            if not await asyncio.to_thread(dump.file(file).is_file):
                raise DumpMissingError
            wanted = WantedRows(table=table, rows=tuple(each.row_number or 0 for each in some)) if is_row else None
            asked = Asked(is_csv=some[0].media_type == CSV, text=True, wanted=wanted)
            try:
                sifted = await asking.ask(dump.file(file), asked)
            except ParseError:
                if len(together) == 1:
                    raise
                continue
            texts = sifted.rows if is_row else [sifted.text]
            said |= {each.id: text for each, text in zip(some, texts, strict=True)}
    return said


async def piece_file(session: AsyncSession, import_id: UUID, piece_id: UUID) -> tuple[Path, str]:
    """The file as it was added, for you to save, and its name. Never for a model: one that can't be read may hold any."""
    piece, path = await _open(session, import_id, piece_id)
    if piece.secrets or piece.row_number is not None:
        raise HasSecretsError
    return path, piece.path.rsplit("/", 1)[-1]


async def _open(session: AsyncSession, import_id: UUID, piece_id: UUID) -> tuple[ImportPiece, Path]:
    query = select(ImportPiece).where(ImportPiece.id == piece_id, ImportPiece.import_id == import_id)
    if (piece := (await session.execute(query)).scalar_one_or_none()) is None:
        raise PieceNotFoundError
    if piece.left_out:
        raise OnlySecretsError
    path = Dumps.configured().of(import_id).file(piece.file)
    if not await asyncio.to_thread(path.is_file):
        deleted = (await get_import(session, import_id)).deleted_at is not None
        raise DumpDeletedError if deleted else DumpMissingError
    return piece, path
