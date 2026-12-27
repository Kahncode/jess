"""`/api/captures`: what you add, typed, spoken or shared, and the review of each once sorted (features §5, tech §1.16)."""

from http import HTTPStatus
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, Field

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.items import REFUSED
from jess.api.written import Written
from jess.commands.captures.adding import MAX_LABELS, NewFile, NewText, Said, add_any_file, add_file, add_text
from jess.commands.captures.changing import delete_capture, send_text, try_now
from jess.commands.captures.files import TYPES, CaptureFiles
from jess.commands.captures.views import CaptureView, Source, list_captures, read_capture
from jess.commands.items.common import Priority
from jess.commands.sources.adding import FileName

router = APIRouter(prefix="/captures", tags=["captures"])
_FILE_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.REQUEST_ENTITY_TOO_LARGE: {"description": "`too_large`"},
    HTTPStatus.UNSUPPORTED_MEDIA_TYPE: {
        "description": "`wrong_type`: not a recording or a picture, or not what it says. Never for the source `file`"
    },
    HTTPStatus.SERVICE_UNAVAILABLE: {
        "description": "`no_captures_folder`, `no_sources_folder`: Jess has nowhere to keep files"
    },
}
_FILE_BODY = {
    "requestBody": {
        "required": True,
        "content": {
            each: {"schema": {"type": "string", "format": "binary"}}
            for each in (*(kind.media_type for kind in TYPES), "application/octet-stream")
        },
    }
}


class TextIn(NewText):
    source: Literal[Source.TYPED, Source.PASTED, Source.SHARED]


class Corrected(BaseModel):
    text: Said


@router.post("")
@unlogged
async def add(session: Session, body: TextIn) -> Written[CaptureView]:
    """
    Add a text, under the id the device gave it: sent again, it answers what is there and adds nothing.

    A line you typed is a candidate item in the answer (`item_id`). What was said beside it and no longer exists, such
    as a project removed since, is left out.
    """
    new = NewText(**body.model_dump(exclude={"source"}))
    return Written.of(await add_text(session, new, body.source))


@router.post("/{capture_id}/file", responses=_FILE_REFUSED, openapi_extra=_FILE_BODY)
@unlogged
async def add_a_file(  # noqa: PLR0913 - what is said beside it
    request: Request,
    session: Session,
    capture_id: UUID,
    *,
    source: Literal[Source.VOICE, Source.PICTURE, Source.SHARED, Source.FILE],
    name: Annotated[FileName, Query(description="What the file is called, for the source `file`")] = "File",
    read_first: Annotated[bool, Query(description="Wait for you to read the text, once there")] = False,
    space_id: UUID | None = None,
    project_id: UUID | None = None,
    priority: Priority | None = None,
    label_id: Annotated[list[UUID], Query(), Field(max_length=MAX_LABELS)] = [],  # noqa: B006 - never changed
) -> Written[CaptureView]:
    """
    Add a recording, a picture or, as `file`, a file of any kind, its content as the body. Sent again, it adds nothing.

    A `file` is kept as it is, as a source (`source_id`), which Jess reads by itself. The same content is one source.
    """
    new = NewFile(
        id=capture_id,
        source=source,
        media_type=request.headers.get("content-type", ""),
        read_first=read_first,
        space_id=space_id,
        project_id=project_id,
        priority=priority,
        label_ids=label_id,
    )
    if source is Source.FILE:
        return Written(change_set_id=None, value=await add_any_file(session, new, name, await request.body()))
    files = CaptureFiles(request.app.state.settings.captures.root)
    return Written(change_set_id=None, value=await add_file(session, files, new, await request.body()))


@router.get("")
@unlogged
async def get_captures(session: Session) -> list[CaptureView]:
    """What isn't sorted, or not any more since you undid it, the newest first."""
    return await list_captures(session)


@router.get("/{capture_id}", responses=REFUSED)
@unlogged
async def get_one(session: Session, capture_id: UUID) -> CaptureView:
    return await read_capture(session, capture_id)


@router.put("/{capture_id}/text", responses=REFUSED)
@unlogged
async def send_corrected(session: Session, capture_id: UUID, body: Corrected) -> Written[CaptureView]:
    """The text you read first, as you corrected it. Refused with 409 `not_to_read` unless it waits for you."""
    return Written(change_set_id=None, value=await send_text(session, capture_id, body.text))


@router.post("/{capture_id}/try", responses=REFUSED)
@unlogged
async def try_again(session: Session, capture_id: UUID) -> Written[CaptureView]:
    """Transcribe or sort it now. Refused with 409 `nothing_to_try` unless that failed, or you undid it."""
    return Written(change_set_id=None, value=await try_now(session, capture_id))


@router.delete("/{capture_id}", responses=REFUSED)
async def delete(session: Session, capture_id: UUID) -> Written[None]:
    """For good, with its file. Refused with 409 `became_item` once it is an item, or sorted."""
    await delete_capture(session, capture_id)
    return Written(change_set_id=None, value=None)
