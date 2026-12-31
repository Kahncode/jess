"""What there is to clean up in the app an import came from, and the effect that asks you for it (`cleaning`)."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.from_apps.cleaning import ID, CameOver, CleanUp, holds_id
from jess.commands.imports.versions import versions_now
from jess.commands.imports.views import Decision
from jess.commands.layer import CommandError
from jess.commands.mcp.using import Usable
from jess.db.import_app_models import ImportApp
from jess.db.import_models import ImportPiece, ImportRow
from jess.db.item_models import Item
from shared.effect_contract import MOST_USES

# Of one card: you can still read it
MOST = MOST_USES
_NAME = 120


class CantCleanUpError(CommandError):
    code = "cant_clean_up"


async def clean_up(  # noqa: PLR0913, PLR0917 - what is asked
    session: AsyncSession,
    import_id: UUID,
    usable: Sequence[Usable],
    tool: str,
    kind: str | None,
    arguments: dict[str, Any],
) -> CleanUp:
    """The effect for all that is to clean up now, `MOST` at a time. CantCleanUpError: why there is none."""
    row, app = await session.get(ImportRow, import_id), await session.get(ImportApp, import_id)
    if row is None or app is None or app.server_id is None:
        msg = "This import wasn't read from an app that is still connected"
        raise CantCleanUpError(msg)
    if row.going != "done":
        msg = "Not every part of this import is answered yet: only then can its app be cleaned up"
        raise CantCleanUpError(msg)
    kinds = sorted(each["kind"] for each in app.counts or [])
    if kind not in kinds and (kind is not None or len(kinds) > 1):
        msg = f"Say which kind of thing, as each has its own action: {', '.join(kinds)}"
        raise CantCleanUpError(msg)
    found = next(
        (each for each in usable if (each.server_id, each.name) == (app.server_id, tool) and each.pin.acts), None
    )
    if found is None:
        msg = "This app has no such action that the user turned on: import_look lists them"
        raise CantCleanUpError(msg)
    is_number = _id_is_number(found, arguments)
    things = [
        each for each in await _to_clean(session, import_id, kind) if not is_number or each.external_id.isdecimal()
    ]
    if not things:
        msg = "Nothing of it is left to clean up: only what was kept in Jess is, once"
        raise CantCleanUpError(msg)
    return CleanUp(
        import_id=import_id,
        server_id=found.server_id,
        space_id=found.space_id,
        tool_id=found.tool_id,
        service=found.service,
        tool=found.name,
        tool_title=found.pin.title,
        pin=found.pin.digest(),
        arguments=arguments,
        is_number=is_number,
        things=tuple(things[:MOST]),
    )


async def _to_clean(session: AsyncSession, import_id: UUID, kind: str | None) -> list[CameOver]:
    """Kept, still in Jess, and not cleaned up before. An id once, whatever it became."""
    piece = ImportPiece
    query = select(piece).where(piece.import_id == import_id, piece.decision == Decision.KEPT)
    query = query.where(piece.external_id.is_not(None), piece.became_kind.is_not(None), piece.cleaned_at.is_(None))
    if kind is not None:
        query = query.where(or_(piece.path == f"{kind}.json", piece.path.startswith(f"{kind}/", autoescape=True)))
    pieces = (await session.scalars(query.order_by(piece.id))).all()
    there = await versions_now(session, [(str(each.became_kind), str(each.became_ref)) for each in pieces])
    items = [UUID(each.became_ref) for each in pieces if each.became_kind == "item"]
    titles = {
        str(each.id): each.title
        for each in await session.execute(select(Item.id, Item.title).where(Item.id.in_(items)))
    }
    found: dict[str, CameOver] = {}
    for each in pieces:
        if each.external_id and (str(each.became_kind), str(each.became_ref)) in there:
            name = " ".join(titles.get(str(each.became_ref), each.path).split())[:_NAME]
            found.setdefault(each.external_id, CameOver(piece_id=each.id, external_id=each.external_id, name=name))
    return list(found.values())


def _id_is_number(tool: Usable, arguments: dict[str, Any]) -> bool:
    """Of the one argument that holds the id. CantCleanUpError: none does, or several."""
    holding = [name for name, value in arguments.items() if holds_id(value)]
    if len(holding) != 1:
        msg = f"Give the action's arguments with {ID} once, where each thing's own id goes, alone or in a list"
        raise CantCleanUpError(msg)
    schema = tool.pin.input.get("properties", {}).get(holding[0], {})
    kind = schema.get("items", {}).get("type") if isinstance(arguments[holding[0]], list) else schema.get("type")
    # JSON Schema takes one type or a list of them
    kinds = {kind} if isinstance(kind, str) else set(kind or ())
    return "string" not in kinds and not kinds.isdisjoint({"integer", "number"})
