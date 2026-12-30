"""A request read whole, and its answer kept, for a guard that commits only once it knows what the route answered."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Message, Receive, Scope

from jess.commands.captures.files import MEGABYTE

# The most of a body too large that is read all the same: the largest `sources.max_file_mb` there is, and some more
_HEARD_OUT = 210 * MEGABYTE


@dataclass
class Captured:
    status_code: int = 500
    headers: list[tuple[bytes, bytes]] = field(default_factory=list)
    body: bytearray = field(default_factory=bytearray)

    def content_type(self) -> str | None:
        return next((v.decode("latin-1") for k, v in self.headers if k.lower() == b"content-type"), None)

    def response(self) -> Response:
        response = Response(bytes(self.body), status_code=self.status_code)
        response.raw_headers = self.headers
        return response


async def run_captured(app: ASGIApp, scope: Scope, receive: Receive) -> Captured:
    """Run the route, keeping its answer until the transaction commits."""
    captured = Captured()

    async def keep(message: Message) -> None:
        if message["type"] == "http.response.start":
            captured.status_code = message["status"]
            captured.headers = list(message.get("headers", []))
        elif message["type"] == "http.response.body":
            captured.body.extend(message.get("body", b""))

    await app(scope, receive, keep)
    return captured


async def read_body(request: Request, limit: int) -> bytes | None:
    """
    The request's body; None when it is too large, which is known without holding it all.

    What is over is heard out and thrown away, as far as any file may go: a browser cut off while it sends sees a
    network that failed, never the 413, and would send it again.
    """
    body, came = bytearray(), 0
    async for chunk in request.stream():
        came += len(chunk)
        if came <= limit:
            body += chunk
        elif came > _HEARD_OUT:
            break
        else:
            body.clear()
    return bytes(body) if came <= limit else None


def replay(body: bytes, receive: Receive) -> Callable[[], Awaitable[Message]]:
    """The request's body, already read, then the client's messages, such as a disconnect."""
    sent = False

    async def again() -> Message:
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return await receive()

    return again
