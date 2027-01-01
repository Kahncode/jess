"""An import and its pieces as the API shows them (tech §4.8)."""

import asyncio
from collections.abc import Sequence
from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.imports.folder import Dumps
from jess.commands.imports.versions import versions_now
from jess.commands.layer import CommandError, NotFoundError
from jess.db.import_app_models import ImportApp
from jess.db.import_models import ImportFile, ImportPiece, ImportRow
from jess.db.import_part_models import ImportPart

PAGE = 200
_LISTED = 200


class ImportState(StrEnum):
    FETCHING = "fetching"
    UPLOADING = "uploading"
    READING = "reading"
    READY = "ready"
    FAILED = "failed"


class Comparison(StrEnum):
    """Beside the same thing in the earlier dumps of the source."""

    SAME = "same"
    CHANGED = "changed"
    NEW = "new"
    # You refused it, and it is still the same
    REFUSED = "refused"


class Decision(StrEnum):
    KEPT = "kept"
    REFUSED = "refused"
    # By Jess, with a reason
    LEFT_OUT = "left_out"


# The dump itself: `missing` after going back to a time or a restore, which bring back the rows alone
type DumpState = Literal["there", "deleted", "missing"]
MISSING = "file_missing"
SAY_MISSING = "I no longer have what you added. Add it again: I know what we already went through"


class Going(StrEnum):
    GROUPING = "grouping"
    PARTS = "parts"
    PAUSED = "paused"
    STOPPED = "stopped"
    DONE = "done"


class ImportView(BaseModel):
    id: UUID
    chat_id: UUID | None
    source: str
    from_app: bool
    state: ImportState
    # A code and a sentence, when it failed or its dump is missing
    failure: str | None
    why: str | None
    dump: DumpState
    created_at: datetime
    read_at: datetime | None
    deleted_at: datetime | None
    # How many pieces there are of each kind, once read. Those left out hold only secrets
    compared: dict[Comparison, int]
    left_out: int
    # Of the pieces that are asked about, how many wait for an answer
    undecided: int
    # Going through it: `grouping` its pieces, then its `parts`; `paused` and `stopped` by you. None: not started
    going: Going | None
    # Why its last try failed. It is tried again, unless it is paused
    stuck: str | None
    stuck_why: str | None


class FileView(BaseModel):
    number: int
    name: str
    size_bytes: int
    # Go on from here
    received: int


class SecretPlace(BaseModel):
    """Where a secret was taken out, to enter it through a secure field instead. Never the secret."""

    path: str
    # Of a row: its table, when the file has several, and which one it is
    table: str | None
    row: int | None
    # "GitHub", "Password"
    name: str
    # "line 12", or the field
    place: str


class Became(BaseModel):
    kind: str
    ref: str
    # It was changed in Jess since, or is gone
    changed_since: bool


class PieceView(BaseModel):
    id: UUID
    path: str
    table: str | None
    row: int | None
    external_id: str | None
    media_type: str
    readable: bool
    left_out: bool
    compared: Comparison | None
    # Where it was in the earlier dump, when it moved since
    moved_from: str | None
    # The part of the import it is asked about in
    part_id: UUID | None
    decision: Decision | None
    # Why Jess left it out
    reason: str | None
    became: Became | None


class ImportNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such import")


class PieceNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such piece")


class DumpMissingError(CommandError):
    status = 404
    code = MISSING

    def __init__(self) -> None:
        super().__init__(SAY_MISSING)


class DumpDeletedError(CommandError):
    status = 404
    code = "dump_deleted"

    def __init__(self) -> None:
        super().__init__("What you added was deleted: only what became of it is left")


async def get_import(session: AsyncSession, import_id: UUID, *, lock: bool = False) -> ImportRow:
    query = select(ImportRow).where(ImportRow.id == import_id).execution_options(populate_existing=True)
    row = (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if row is None:
        raise ImportNotFoundError
    return row


async def dump_state(row: ImportRow) -> DumpState:
    if row.deleted_at is not None:
        return "deleted"
    # Nothing came yet: the first piece makes the folder
    is_coming = row.state in {ImportState.UPLOADING, ImportState.FETCHING}
    return "there" if is_coming or await asyncio.to_thread(Dumps.configured().of(row.id).is_there) else "missing"


async def read_import(session: AsyncSession, import_id: UUID) -> ImportView:
    return (await _views(session, [await get_import(session, import_id)]))[0]


async def list_imports(session: AsyncSession, chat_id: UUID | None) -> list[ImportView]:
    """The newest first."""
    query = select(ImportRow).order_by(ImportRow.id.desc()).limit(_LISTED)
    if chat_id is not None:
        query = query.where(ImportRow.chat_id == chat_id)
    return await _views(session, (await session.execute(query)).scalars().all())


async def _views(session: AsyncSession, rows: Sequence[ImportRow]) -> list[ImportView]:
    piece, part, ids = ImportPiece, ImportPart, [row.id for row in rows]
    query = (
        select(piece.import_id, piece.compared, piece.left_out, piece.decision.is_(None), func.count())
        .where(piece.import_id.in_(ids))
        .group_by(piece.import_id, piece.compared, piece.left_out, piece.decision.is_(None))
    )
    counts = [(this, kind, out, waits, n) for this, kind, out, waits, n in await session.execute(query)]
    failed = select(part.import_id, part.failure, part.why).where(part.import_id.in_(ids), part.failure.is_not(None))
    stuck = {this: (failure, why) for this, failure, why in await session.execute(failed)}
    apps = set(await session.scalars(select(ImportApp.import_id).where(ImportApp.import_id.in_(ids))))
    views = []
    for row in rows:
        of_this = [(kind, out, waits, n) for this, kind, out, waits, n in counts if this == row.id]
        dump = await dump_state(row)
        compared = {each: sum(n for kind, _, _, n in of_this if kind == each) for each in Comparison}
        views.append(
            ImportView(
                id=row.id,
                chat_id=row.chat_id,
                source=row.source,
                from_app=row.id in apps,
                state=ImportState(row.state),
                failure=MISSING if dump == "missing" else row.failure,
                why=SAY_MISSING if dump == "missing" else row.why,
                dump=dump,
                created_at=row.created_at,
                read_at=row.read_at,
                deleted_at=row.deleted_at,
                compared=compared,
                left_out=sum(n for _, out, _, n in of_this if out),
                undecided=sum(n for _, out, waits, n in of_this if waits and not out),
                going=Going(row.going) if row.going else None,
                stuck=row.stuck or stuck.get(row.id, (None, None))[0],
                stuck_why=row.stuck_why or stuck.get(row.id, (None, None))[1],
            )
        )
    return views


async def list_files(session: AsyncSession, import_id: UUID) -> list[FileView]:
    """The files you add, and how much of each is there. Once the dump is read, all of it."""
    row = await get_import(session, import_id)
    query = select(ImportFile).where(ImportFile.import_id == import_id).order_by(ImportFile.number)
    files = (await session.execute(query)).scalars().all()
    if row.state == ImportState.UPLOADING:
        dump = Dumps.configured().of(import_id)
        received = await asyncio.to_thread(lambda: [dump.received(each.number) for each in files])
    else:
        received = [each.size_bytes for each in files]
    return [
        FileView(number=each.number, name=each.name, size_bytes=each.size_bytes, received=there)
        for each, there in zip(files, received, strict=True)
    ]


async def list_pieces(session: AsyncSession, import_id: UUID, after: UUID | None = None) -> list[PieceView]:
    """In the order of the dump, `PAGE` at a time."""
    await get_import(session, import_id)
    query = select(ImportPiece).where(ImportPiece.import_id == import_id).order_by(ImportPiece.id).limit(PAGE)
    if after is not None:
        query = query.where(ImportPiece.id > after)
    pieces = (await session.execute(query)).scalars().all()
    earlier_ids = [each.earlier_id for each in pieces if each.earlier_id is not None]
    query = select(ImportPiece.id, ImportPiece.path).where(ImportPiece.id.in_(earlier_ids))
    was_at = {each.id: each.path for each in await session.execute(query)}
    became = [(each.became_kind, each.became_ref) for each in pieces if each.became_kind and each.became_ref]
    versions = await versions_now(session, became)
    return [_piece(each, was_at, versions) for each in pieces]


def _piece(piece: ImportPiece, was_at: dict[UUID, str], versions: dict[tuple[str, str], str]) -> PieceView:
    became = None
    if piece.became_kind and piece.became_ref:
        now = versions.get((piece.became_kind, piece.became_ref))
        became = Became(kind=piece.became_kind, ref=piece.became_ref, changed_since=now != piece.became_version)
    earlier_path = was_at.get(piece.earlier_id) if piece.earlier_id else None
    return PieceView(
        id=piece.id,
        path=piece.path,
        table=piece.table_name,
        row=piece.row_number,
        external_id=piece.external_id,
        media_type=piece.media_type,
        readable=piece.readable,
        left_out=piece.left_out,
        compared=Comparison(piece.compared) if piece.compared else None,
        moved_from=earlier_path if earlier_path != piece.path else None,
        part_id=piece.part_id,
        decision=Decision(piece.decision) if piece.decision else None,
        reason=piece.reason,
        became=became,
    )


async def list_secrets(session: AsyncSession, import_id: UUID) -> list[SecretPlace]:
    """Where each was, in the order of the dump."""
    await get_import(session, import_id)
    piece = ImportPiece
    query = (
        select(piece.path, piece.table_name, piece.row_number, piece.secrets)
        .where(piece.import_id == import_id, func.jsonb_array_length(piece.secrets) > 0)
        .order_by(piece.id)
    )
    return [
        SecretPlace(path=path, table=table, row=row, **secret)
        for path, table, row, secrets in await session.execute(query)
        for secret in secrets
    ]
