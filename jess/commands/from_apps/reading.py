"""
One use of a tool of an app, while Jess goes through all of it (tech §4.8, §5.2): paced as the app asks.

A tool that isn't marked as reading is refused here, whatever asked for it, and `secrets` refuses it again: no request of
a read carries an effect.
"""

import asyncio
import base64
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from mcp_types import AudioContent, BlobResourceContents, CallToolResult, EmbeddedResource, ImageContent, TextContent

from jess.commands.layer import CommandError
from jess.commands.mcp.using import Usable, opened, usable_tools
from jess.commands.secrets.client import SecretsClient
from jess.db.plain import plain
from jess.jobs import Work

# How long one use waits for an app that asks to be left alone, and how often. After it, the import goes on later
_LONGEST_WAIT, _WAITS = 60, 3
_FIRST_WAIT = 5
_BUSY = re.compile(r"HTTP 429\b|rate.?limit|too many requests", re.IGNORECASE)
# An answer that says it is a failure is short: a long one is what was asked for
_LONGEST_REFUSAL = 2_000
RETRY_AFTER = "jess/retry-after"
pause: Callable[[float], Awaitable[None]] = asyncio.sleep


class NoSuchToolError(CommandError):
    code = "no_such_tool"

    def __init__(self, name: str) -> None:
        super().__init__(f"This app has no tool named {name[:200]} that reads")


class AppBusyError(CommandError):
    """It asks to be left alone for longer than a run waits."""

    code = "app_busy"

    def __init__(self, seconds: int) -> None:
        super().__init__("The app asks me to slow down, so I go on later")
        self.seconds = seconds

    def details(self) -> dict[str, Any]:
        return {"seconds": self.seconds}


@dataclass(frozen=True)
class Given:
    """What a tool gave. `file`: what is no text, such as a picture."""

    text: str
    failed: bool
    file: bytes | None


async def reads_of(work: Work, server_id: UUID) -> dict[str, Usable]:
    """The tools of the app that only read, as you accepted them, by the names it gives them. None when it doesn't work."""
    async with work.transaction() as session:
        tools = await usable_tools(session)
    return {each.name: each for each in tools if each.server_id == server_id and not each.pin.acts}


async def read_app(work: Work, client: SecretsClient, server_id: UUID, name: str, arguments: dict[str, Any]) -> Given:
    if (tool := (await reads_of(work, server_id)).get(name)) is None:
        raise NoSuchToolError(name)
    return given(await paced_use(work, client, tool, arguments))


async def paced_use(work: Work, client: SecretsClient, tool: Usable, arguments: dict[str, Any]) -> CallToolResult:
    """AppBusyError: it still asked to be left alone after a few waits, and did nothing."""
    wait = _FIRST_WAIT
    for left in reversed(range(_WAITS + 1)):
        async with opened(work, client, tool) as server:
            answer = await server.use(tool.name, arguments)
        if (asked := _busy_for(answer)) is None:
            return answer
        wait = asked or wait
        if left == 0 or wait > _LONGEST_WAIT:
            break
        await pause(wait)
        wait *= 2
    raise AppBusyError(wait)


def _busy_for(answer: CallToolResult) -> int | None:
    """In seconds; 0: it doesn't say. None: it isn't busy."""
    if not answer.is_error:
        return None
    text = given(answer).text
    if len(text) > _LONGEST_REFUSAL or _BUSY.search(text) is None:
        return None
    asked = (answer.meta or {}).get(RETRY_AFTER)
    return asked if isinstance(asked, int) else 0


def given(answer: CallToolResult) -> Given:
    texts, file = list[str](), None
    for each in answer.content:
        inside = each.resource if isinstance(each, EmbeddedResource) else each
        if isinstance(inside, TextContent):
            texts.append(inside.text)
        elif isinstance(inside, ImageContent | AudioContent):
            file = file or _decoded(inside.data)
        elif isinstance(inside, BlobResourceContents):
            file = file or _decoded(inside.blob)
        elif isinstance(text := getattr(inside, "text", None), str):
            texts.append(text)
    if not any(texts) and answer.structured_content is not None:
        texts = [json.dumps(answer.structured_content, ensure_ascii=False)]
    return Given(plain("\n\n".join(texts)), answer.is_error is True, file)


def _decoded(data: str) -> bytes | None:
    try:
        return base64.b64decode(data, validate=True)
    except ValueError:
        return None
