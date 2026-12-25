"""
How a streamed answer crosses from `secrets` to `jess` (tech §1.5): one line, then the service's body as it arrives.

The line is a `StreamHead` in JSON: the service's own status and headers, which a refusal of `secrets` never has. The
connection ends early when the service's did, so an answer cut short is never taken for a whole one.
"""

from shared.secrets_contract import Data

STREAM_PATH = "/forward/stream"
STREAM_MEDIA_TYPE = "application/octet-stream"
# Room for any service's headers
MAX_HEAD_BYTES = 256 * 1024


class StreamHead(Data):
    status: int
    headers: list[tuple[str, str]]
