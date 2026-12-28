"""
`POST /api/reading`: a part of a text, read aloud by the voice picked, its sound as it comes (features §22, tech §6.5).

The app sends the words as they are said, with its own formats, and one part after the other of a long text. Neither the
words nor the sound is kept or logged: the route is `@streamed`, so nothing of it is stored for a repeat.
"""

from http import HTTPStatus
from typing import Annotated, Any, override
from uuid import UUID

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, StringConstraints
from starlette.types import Receive, Scope, Send

from jess.ai.reading import ReadingCalls, Spoken
from jess.api.guard import USER_STATE, streamed, unlogged
from jess.commands.models.voices import PART_CHARACTERS

router = APIRouter(prefix="/reading", tags=["reading"])
RATE_HEADER = "X-Jess-Rate"
_ANSWERS: dict[int | str, dict[str, Any]] = {
    HTTPStatus.OK: {
        "content": {"audio/pcm": {}},
        "description": f"16-bit little-endian PCM of one channel, at the rate `{RATE_HEADER}` says",
    },
    HTTPStatus.CONFLICT: {
        "description": "`over_limit`: a spending limit leaves no room; `no_voice_model`: none was picked; `model_gone`: "
        "OpenRouter no longer offers it; `no_model_key`"
    },
    HTTPStatus.BAD_GATEWAY: {"description": "The model gave no sound: `model_down`, `model_busy`, `no_credit`…"},
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "`vault_unreachable`"},
}


class Part(BaseModel):
    """What to say, in at most this many characters: a longer text is asked for in parts."""

    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=PART_CHARACTERS)]


class _Sound(StreamingResponse):
    """The sound, which ends the call and settles it however the answer ends: whole, cut, or the app gone."""

    def __init__(self, spoken: Spoken) -> None:
        self._spoken = spoken
        headers = {RATE_HEADER: str(spoken.rate), "Cache-Control": "no-store", "X-Accel-Buffering": "no"}
        super().__init__(spoken.chunks(), media_type="audio/pcm", headers=headers)

    @override
    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self._spoken.aclose()


@router.post("", response_class=StreamingResponse, responses=_ANSWERS)
@streamed
@unlogged
async def read_aloud(request: Request, part: Part) -> StreamingResponse:
    """Say it, by the model and the voice picked. Leaving before the end stops the call, and only what was used is paid."""
    user_id: UUID = request.scope["state"][USER_STATE]
    calls = ReadingCalls(request.app.state.database, request.app.state.secrets)
    return _Sound(await calls.read(user_id, part.text))
