"""
A write whose body is a file of any size (tech §4.9): streamed to the disk as it comes, never whole in memory.

`@takes_file`, below the route's decorator, has the guard do it: it checks who asks first, then keeps the body in a file
beside the data repository, where a save only has to move it. The route gets its path with `uploaded`. Its idempotency
key goes with the hash of what came, as any write's. The file is gone once the request is answered.
"""

import asyncio
import errno
import hashlib
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from starlette.requests import Request

from jess.api.captured import HEARD_OUT
from jess.commands.project_files.places import DiskFullError, PlaceFailedError
from jess.data_files import FilesRepo

UPLOAD_STATE = "upload"
_TAKES_FILE = "__jess_takes_file__"
_PIECE = 1024 * 1024
_NO_ROOM = {errno.ENOSPC, errno.EDQUOT}


def takes_file[F: Callable[..., Any]](endpoint: F) -> F:
    setattr(endpoint, _TAKES_FILE, True)
    return endpoint


def is_upload(endpoint: Callable[..., Any] | None) -> bool:
    return getattr(endpoint, _TAKES_FILE, False)


def uploaded(request: Request) -> Path:
    return request.scope["state"][UPLOAD_STATE]


@dataclass(frozen=True)
class Upload:
    path: Path
    # SHA-256 of what came
    digest: bytes


async def receive_file(request: Request, root: Path | None) -> Upload:
    """
    The caller deletes it. `DiskFullError` when it has no room, with nothing of it left.

    What comes after that is heard out, as far as `HEARD_OUT`: a browser cut off while it sends never sees the answer.
    """
    if root is None:
        msg = "there is no data folder"
        raise PlaceFailedError(msg)
    path = await asyncio.to_thread(FilesRepo(root).staged)
    try:
        await asyncio.to_thread(_check_room, path.parent, request.headers.get("content-length", ""))
        return Upload(path, await _written(request, path))
    except DiskFullError:
        await asyncio.to_thread(path.unlink, missing_ok=True)
        await _hear_out(request)
        raise
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def _check_room(folder: Path, told: str) -> None:
    """A file is kept twice, in the project's folder and in git's: with no room for both, it isn't even begun."""
    if told.isdigit() and 2 * int(told) > shutil.disk_usage(folder).free:
        raise DiskFullError


async def _written(request: Request, path: Path) -> bytes:
    digest, piece = hashlib.sha256(), bytearray()
    try:
        with await asyncio.to_thread(path.open, "wb") as out:
            async for chunk in request.stream():
                piece += chunk
                if len(piece) >= _PIECE:
                    await asyncio.to_thread(_write, out, digest, bytes(piece))
                    piece.clear()
            await asyncio.to_thread(_write, out, digest, bytes(piece))
            await asyncio.to_thread(out.flush)
    except OSError as error:
        if error.errno in _NO_ROOM:
            raise DiskFullError from error
        raise
    return digest.digest()


def _write(out: BinaryIO, digest: Any, piece: bytes) -> None:  # noqa: ANN401 - hashlib names no type
    digest.update(piece)
    out.write(piece)


async def _hear_out(request: Request) -> None:
    came = 0
    while came < HEARD_OUT:
        message = await request.receive()
        came += len(message.get("body", b""))
        if message["type"] == "http.disconnect" or not message.get("more_body", False):
            return
