"""`/api/labels`, the labels on an item, and `/api/links` between items (features §3, §4)."""

from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.items import REFUSED, run
from jess.api.written import Written
from jess.commands.items.labels import (
    CreateLabel,
    LabelItem,
    LabelListed,
    LabelName,
    LabelView,
    MergeLabels,
    RemoveLabel,
    RenameLabel,
    UnlabelItem,
    list_labels,
)
from jess.commands.items.links import Link, LinkView, Unlink

router = APIRouter(tags=["labels"])


class Name(BaseModel):
    name: LabelName


class ItemLabelIn(BaseModel):
    # A label there is, or a name: the label of that name whatever its case, or a new one
    label_id: UUID | None = None
    name: LabelName | None = None


class Merge(BaseModel):
    into_label_id: UUID


@router.get("/labels")
async def get_labels(session: Session) -> list[LabelListed]:
    """Every label, in use, suggested or declined, by name, with how many items carry it."""
    return await list_labels(session)


@router.post("/labels", responses=REFUSED)
async def create_label(session: Session, body: Name) -> Written[LabelView]:
    return await run(session, CreateLabel(name=body.name))


@router.patch("/labels/{label_id}", responses=REFUSED)
async def rename_label(session: Session, label_id: UUID, body: Name) -> Written[LabelView]:
    """Refused with 409 `label_name_taken` when another label has that name, whatever its case."""
    return await run(session, RenameLabel(label_id=label_id, name=body.name))


@router.post("/labels/{label_id}/merge", responses=REFUSED)
async def merge_labels(session: Session, label_id: UUID, body: Merge) -> Written[LabelView]:
    return await run(session, MergeLabels(label_id=label_id, into_label_id=body.into_label_id))


@router.delete("/labels/{label_id}", responses=REFUSED)
async def remove_label(session: Session, label_id: UUID) -> Written[None]:
    """Its items stay, without it."""
    return await run(session, RemoveLabel(label_id=label_id))


@router.post("/items/{item_id}/labels", responses=REFUSED)
async def label_item(session: Session, item_id: UUID, body: ItemLabelIn) -> Written[LabelView]:
    return await run(session, LabelItem(item_id=item_id, label_id=body.label_id, name=body.name))


@router.delete("/items/{item_id}/labels/{label_id}", responses=REFUSED)
async def unlabel_item(session: Session, item_id: UUID, label_id: UUID) -> Written[None]:
    return await run(session, UnlabelItem(item_id=item_id, label_id=label_id))


@router.post("/links", responses=REFUSED)
async def link(session: Session, body: Link) -> Written[LinkView]:
    """
    Refused with 409 `blocks_loop` when the items would block each other, even through others or what they are in.

    `chain` says through which: each waits for the next, or is in it (`is_in_next`).

    And with 409 `blocks_what_is_in_it` when the one that waits is in the other.
    """
    return await run(session, body)


@router.delete("/links/{link_id}", responses=REFUSED)
async def unlink(session: Session, link_id: UUID) -> Written[None]:
    return await run(session, Unlink(link_id=link_id))
