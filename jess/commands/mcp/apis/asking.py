"""One use of an API's operation (tech §5.8): `jess` names it with its arguments, and `secrets` writes and sends it."""

from dataclasses import dataclass
from http import HTTPStatus
from typing import Any

from mcp_types import CallToolResult, TextContent
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError
from jess.commands.mcp.client import ServerFailedError, ToolRefusedError
from jess.commands.mcp.pins import ListedTool, Pin
from jess.commands.mcp.views import is_usable, read_server_row, tool_rows
from jess.commands.secrets.client import SecretsClient
from jess.db.user import require_user
from shared.api_requests import BadArgumentsError, composed
from shared.forward_contract import ForwardResponse
from shared.mcp_contract import McpUse, mcp_connection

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
        text = _said(answer) if fine else f"HTTP {answer.status}\n{_said(answer)}"
        return CallToolResult(content=[TextContent(type="text", text=text)], is_error=not fine)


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

    ServerRefusedError: its key is refused. NoAnswerError, ServerFailedError: it may work later.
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
    return tuple(listed.values())


def _said(answer: ForwardResponse) -> str:
    kind = next((value for name, value in answer.headers if name.lower() == "content-type"), "")
    if answer.body and not any(each in kind.lower() for each in _TEXTS):
        return f"({kind.partition(';')[0][:100] or 'something that is no text'}, not shown)"
    return answer.body.decode("utf-8", "replace")
