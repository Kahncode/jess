"""What the API answers when a command or an undo is refused: its status, and `{"error": code, "detail": ...}`."""

from fastapi import Request
from starlette.responses import JSONResponse

from jess.commands import CommandError


async def command_refused(_request: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, CommandError):
        raise error
    return JSONResponse({"error": error.code, "detail": str(error), **error.details()}, status_code=error.status)
