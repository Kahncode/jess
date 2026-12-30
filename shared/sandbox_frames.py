"""
What Jess and the `sandbox` container say to each other over the connection Jess opens for a run (tech §1.6).

Jess asks `POST /runs` with its token, and the connection then carries frames both ways: a kind, a length and the
content. Closing it is Stop: a run never outlives it. The standard library alone, as the sandbox's image has no other.

1. Jess: `START`, a JSON object. The sandbox: `STARTED` once there is room, or `REFUSED` with the reason.
2. Jess: the run's files as a tar, in `FILES` frames, the last one empty. Then the program starts.
3. The sandbox: `OUT` and `ERR` as the program writes them; either side: `MESSAGE`, one line of the run's channel.
4. The sandbox: the files as the program left them, in `FILES` frames, when it ended by itself; then `ENDED`, a JSON object.

Jess sends `ALIVE` every few seconds: a run whose Jess is silent for `LEASE_SECONDS` ends.
"""

import asyncio
import struct
from enum import IntEnum, StrEnum

PATH = "/runs"
PROTOCOL = "jess-run"
LEASE_SECONDS = 20
ALIVE_SECONDS = 5
# Of one frame, so also of one message
MOST_BYTES = 1024 * 1024
_HEADER = struct.Struct(">BI")


class Kind(IntEnum):
    START = 1
    FILES = 2
    MESSAGE = 3
    ALIVE = 4
    STARTED = 5
    REFUSED = 6
    OUT = 7
    ERR = 8
    ENDED = 9


class Reason(StrEnum):
    """Why a run ended (`ENDED`): by itself, or by the limit it met."""

    FINISHED = "finished"
    TIME = "time"
    MEMORY = "memory"
    OUTPUT = "output"
    # What it left is more than its folders may hold
    FILES = "files"
    # A message too long, or too many it doesn't read
    MESSAGES = "messages"
    # Jess said something it may not at that point
    PROTOCOL = "protocol"


class FrameError(Exception):
    """The other side doesn't speak this protocol."""


def frame(kind: Kind, content: bytes = b"") -> bytes:
    if len(content) > MOST_BYTES:
        msg = f"A frame of {len(content)} bytes, over {MOST_BYTES}"
        raise FrameError(msg)
    return _HEADER.pack(kind, len(content)) + content


async def read_frame(reader: asyncio.StreamReader) -> tuple[Kind, bytes] | None:
    """The next frame, or None once the other side closed."""
    try:
        number, length = _HEADER.unpack(await reader.readexactly(_HEADER.size))
        if length > MOST_BYTES or number not in set(Kind):
            msg = "Not a frame"
            raise FrameError(msg)
        return Kind(number), await reader.readexactly(length)
    except asyncio.IncompleteReadError, ConnectionError:
        return None
