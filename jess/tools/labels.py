"""The tools on labels: life areas such as home or health (features §4)."""

from pydantic import BaseModel, ConfigDict

from jess.commands.items.labels import (
    CreateLabel,
    LabelItem,
    LabelListed,
    LabelView,
    RenameLabel,
    UnlabelItem,
    list_labels,
)
from jess.commands.spaces import SpaceListed, list_spaces
from jess.tools.registry import Call, Nothing, Result, command_tool, tool


class NoArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Labels(BaseModel):
    labels: list[LabelListed]


class Spaces(BaseModel):
    spaces: list[SpaceListed]


@tool("labels_list", "List every label, with how many items carry it.", NoArguments, answers=Labels)
async def read_labels(call: Call, _: NoArguments) -> Result:
    async with call.transaction() as session:
        labels = await list_labels(session)
    return Result(f"Read {len(labels)} labels", Labels(labels=labels))


@tool("spaces_list", "List the spaces, such as work and personal: a new item goes in one.", NoArguments, answers=Spaces)
async def read_spaces(call: Call, _: NoArguments) -> Result:
    async with call.transaction() as session:
        spaces = await list_spaces(session)
    return Result(f"Read {len(spaces)} spaces", Spaces(spaces=spaces))


command_tool(CreateLabel, "labels_create", "Add a label. One of that name already there is taken.", answers=LabelView)
command_tool(RenameLabel, "labels_rename", "Rename a label.", answers=LabelView)
command_tool(
    LabelItem, "labels_add_to_item", "Put a label on an item, by its id, or by a name, new or not.", answers=LabelView
)
command_tool(UnlabelItem, "labels_remove_from_item", "Take a label off an item.", answers=Nothing)
