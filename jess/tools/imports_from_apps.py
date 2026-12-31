"""The tools of a chat for an app the user connected (features §4b): bring over what is in it, then clean up there."""

from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from jess.commands.effects.requesting import RequestEffect
from jess.commands.from_apps.cleaning_asked import clean_up
from jess.commands.from_apps.starting import start_reading
from jess.commands.importing.starting import NotGoingError
from jess.commands.imports.views import read_import
from jess.commands.layer import CommandError
from jess.tools.effects import EffectResult, run_effect
from jess.tools.imports import ImportsNow, import_now, of_chat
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


class CleanUpWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    import_id: UUID
    # The app's own name for the action, as import_look lists it: one that archives, best, or that deletes
    tool: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    # Which kind of thing, as import_look counts them. Null when there is only one
    kind: Annotated[str, StringConstraints(max_length=40)] | None = None
    # What the action takes, with "{id}" where each thing's own id goes: {"task_id": "{id}"}
    arguments: dict[str, Any]


@tool(
    "import_clean_up",
    "Archive or delete, in the app it was read from, what this import brought over and the user kept, with the app's own"
    " action. One card asks for all of it, whatever they allowed. Only once every part is answered, and when they ask"
    " for it. What it did is said in this chat. Read the skill `import` first.",
    CleanUpWanted,
    given_to=CHAT_ONLY,
    answers=EffectResult,
    commands=(RequestEffect,),
)
async def tidy(call: Call, wanted: CleanUpWanted) -> Result:
    usable = [each.usable for each in await service_tools(call.held) if each.usable is not None]
    async with call.transaction() as session:
        if wanted.import_id not in {each.id for each in await of_chat(call, session)}:
            raise NotGoingError
        effect = await clean_up(session, wanted.import_id, usable, wanted.tool, wanted.kind, wanted.arguments)
    return await run_effect(call, effect)
