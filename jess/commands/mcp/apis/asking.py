"""One use of an API's operation (tech §5.8): `jess` names it with its arguments, and `secrets` writes and sends it."""

import base64
from dataclasses import dataclass
from http import HTTPStatus
from typing import Any

from mcp_types import BlobResourceContents, CallToolResult, EmbeddedResource, TextContent
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError
from jess.commands.mcp.client import ServerFailedError, ToolRefusedError
from jess.commands.mcp.pins import ListedTool, Pin
from jess.commands.mcp.views import is_usable, read_server_row, tool_rows
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.recording import record_secret_events
from jess.commands.secrets.refusals import ServerRefusedError
from jess.db.mcp_models import McpServerRow, ServerProblem
from jess.db.secret_models import SecretRow
from jess.db.user import require_user
from shared.api_requests import BadArgumentsError, composed
from shared.forward_contract import ForwardResponse
from shared.mcp_contract import McpRefusal, McpUse, Way, mcp_connection
from shared.secrets_contract import Kind

_TEXTS = ("json", "text/", "xml", "yaml", "javascript", "x-www-form-urlencoded")


class BadUseError(ToolRefusedError):
    """In code's words: which argument is wrong."""

    def __init__(self, why: str) -> None:
        CommandError.__init__(self, why)


class NeedsKeyError(CommandError):
    code = "needs_key"

    def __init__(self) -> None:
        super().__init__("This API wants a key, and its description says none: connect it again, and say where it goes")


@dataclass(frozen=True)
class ApiSession:
    """At work on one of its operations, as you accepted it: an API lists nothing itself."""

    client: SecretsClient
    use_of: McpUse
    tool: ListedTool

    async def tools(self) -> tuple[ListedTool, ...]:
        return (self.tool,)

    async def use(self, name: str, arguments: dict[str, Any]) -> CallToolResult:
        """BadUseError: nothing was sent. ServerFailedError: it broke, and may have done it all the same."""
        check_arguments(self.tool.pin, arguments)
        answer = await self.client.use_api(self.use_of.model_copy(update={"name": name, "arguments": arguments}))
        if answer.status >= HTTPStatus.INTERNAL_SERVER_ERROR:
            raise ServerFailedError
        fine = HTTPStatus.OK <= answer.status < HTTPStatus.MULTIPLE_CHOICES
        if fine and answer.body and (kind := _type_of(answer)) and not _is_text(kind):
            file = BlobResourceContents(
                uri=f"api:{name}", mime_type=kind[:100], blob=base64.b64encode(answer.body).decode()
            )
            return CallToolResult(content=[EmbeddedResource(type="resource", resource=file)], is_error=False)
        text = _said(answer) if fine else f"HTTP {answer.status}\n{_said(answer)}"
        # When it says how long to leave it alone (`jess.commands.from_apps.reading`)
        wait = next((value for header, value in answer.headers if header.lower() == "retry-after"), "")
        meta = {"jess/retry-after": int(wait)} if wait.isdecimal() else None
        return CallToolResult(content=[TextContent(type="text", text=text)], is_error=not fine, _meta=meta)


def check_arguments(pin: Pin, arguments: dict[str, Any]) -> None:
    """
    BadUseError: an API's operation can't be made with these. A server checks its own tools'.

    Said before you are asked, and before `secrets` refuses it, which alone knows what else is at that address.
    """
    if pin.request is None:
        return
    try:
        composed(pin.request, arguments, ())
    except BadArgumentsError as error:
        raise BadUseError(str(error)) from None


async def try_operation(session: AsyncSession, client: SecretsClient, server_id: Any) -> tuple[ListedTool, ...]:  # noqa: ANN401
    """
    A test call: a picked read that needs nothing, if there is one. All its operations, which stay as you accepted them.

    ServerRefusedError: its key is refused, or not given yet. NoAnswerError, ServerFailedError: it may work later.
    """
    row, user_id = await read_server_row(session, server_id), await require_user(session)
    tools = [each for each in await tool_rows(session, server_id) if each.pin]
    listed = {each.id: ListedTool(name=each.name, pin=Pin.model_validate(each.pin)) for each in tools}
    reads = [listed[each.id] for each in tools if is_usable(each) and not each.acts]
    simple = [each for each in reads if not each.pin.input.get("required")]
    if simple:
        chosen = min(simple, key=lambda each: (len(each.pin.request.path) if each.pin.request else 0, each.name))
        use = McpUse(user=user_id, connection=mcp_connection(row.id), name=chosen.name, arguments={})
        answer = await client.use_api(use)
        if answer.status == HTTPStatus.UNAUTHORIZED:
            raise NeedsKeyError
        if answer.status >= HTTPStatus.INTERNAL_SERVER_ERROR:
            raise ServerFailedError
    elif row.way == Way.KEY:
        await _check_untried_key(session, client, row)
    return tuple(listed.values())


async def _check_untried_key(session: AsyncSession, client: SecretsClient, row: McpServerRow) -> None:
    """
    Nothing can be tried: it takes a key that `secrets` holds, and that wasn't refused.

    ServerRefusedError: there is none, or it is still the refused one.
    """
    connection = mcp_connection(row.id)
    await record_secret_events(session, client)
    held = {each.id for each in await client.held(row.user_id)}
    its = select(SecretRow.saved_at, SecretRow.last_used_at).where(
        SecretRow.connection == connection, SecretRow.kind == Kind.API_KEY, SecretRow.id.in_(held)
    )
    key = (await session.execute(its)).first()
    if key is None:
        raise ServerRefusedError(McpRefusal.NOT_SIGNED_IN, connection)
    if row.problem == ServerProblem.KEY_REFUSED and key.last_used_at is not None and key.last_used_at >= key.saved_at:
        raise ServerRefusedError(McpRefusal.KEY_REFUSED, connection)


def _said(answer: ForwardResponse) -> str:
    kind = _type_of(answer)
    if answer.body and not _is_text(kind):
        return f"({kind[:100] or 'something that is no text'}, not shown)"
    return answer.body.decode("utf-8", "replace")


def _type_of(answer: ForwardResponse) -> str:
    kind = next((value for name, value in answer.headers if name.lower() == "content-type"), "")
    return kind.partition(";")[0]


def _is_text(kind: str) -> bool:
    return any(each in kind.lower() for each in _TEXTS)
