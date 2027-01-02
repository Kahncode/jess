"""`/api/views`: the views you keep beside the list (features §19b)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, Field

from jess.api.dependencies import Session
from jess.api.items import REFUSED, run
from jess.api.written import Written
from jess.commands.items.filters import ViewFilter
from jess.commands.kept_views import (
    Asked,
    ChangeView,
    DeleteView,
    KeepView,
    KeptViewOut,
    MoveView,
    ViewKind,
    ViewName,
    list_views,
)

router = APIRouter(prefix="/views", tags=["views"])


class NewView(BaseModel):
    name: ViewName
    kind: ViewKind
    filter: ViewFilter
    asked: Asked | None = None


class ViewChanges(BaseModel):
    """What changes; left out, it stays. A filter replaces the whole of the one there was."""

    name: ViewName | None = None
    filter: ViewFilter | None = None


class ViewPlace(BaseModel):
    # Among the others: 0 is the first
    to: Annotated[int, Field(ge=0)]


@router.get("")
async def get_views(session: Session) -> list[KeptViewOut]:
    """Every view you keep, in your order."""
    return await list_views(session)


@router.post("", responses=REFUSED)
async def keep_view(session: Session, body: NewView) -> Written[KeptViewOut]:
    """Refused with 409 `view_name_taken` when another view has that name, whatever its case."""
    return await run(session, KeepView(**dict(body)))


@router.patch("/{view_id}", responses=REFUSED)
async def change_view(session: Session, view_id: UUID, body: ViewChanges) -> Written[KeptViewOut]:
    return await run(session, ChangeView(view_id=view_id, **dict(body)))


@router.post("/{view_id}/move", responses=REFUSED)
async def move_view(session: Session, view_id: UUID, body: ViewPlace) -> Written[None]:
    return await run(session, MoveView(view_id=view_id, to=body.to))


@router.delete("/{view_id}", responses=REFUSED)
async def delete_view(session: Session, view_id: UUID) -> Written[None]:
    return await run(session, DeleteView(view_id=view_id))
