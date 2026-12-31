"""The tool of a chat that brings over what is in an app the user connected, without an export (features §4b)."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from jess.commands.from_apps.starting import start_reading
from jess.commands.imports.views import read_import
from jess.commands.layer import CommandError
from jess.tools.imports import ImportsNow, import_now
from jess.tools.registry import CHAT_ONLY, Call, Result, tool
from jess.tools.services import service_tools


class NoSuchAppError(CommandError):
    code = "no_such_app"

    def __init__(self) -> None:
        super().__init__("No app the user connected here has this id and can be read: import_look lists them")


class FromAppWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # As import_look has it
    service_id: UUID
    # The part of it they asked for, in their own words, as they wrote them in this chat. Null: all of it
    bring: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1_000)] | None = None


@tool(
    "import_from_app",
    "Read an app the user connected, all of it or the part they asked for, as an import of this chat. It only reads. It"
    " goes on in the background, and is then gone through as any import: end your reply without waiting. Read the skill"
    " `import` first.",
    FromAppWanted,
    given_to=CHAT_ONLY,
    answers=ImportsNow,
)
async def from_app(call: Call, wanted: FromAppWanted) -> Result:
    tools = [each.usable for each in await service_tools(call.held)]
    service = next((each for each in tools if each and each.server_id == wanted.service_id and not each.pin.acts), None)
    if service is None or call.held.chat_id is None:
        raise NoSuchAppError
    async with call.transaction() as session:
        import_id = await start_reading(session, call.held.chat_id, service.server_id, service.service, wanted.bring)
        now = await import_now(session, await read_import(session, import_id))
    return Result(f"Started to read {service.service}", ImportsNow(imports=[now]))
