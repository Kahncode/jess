"""What was exchanged with a model, as it is stored and sent again: as it was, so the provider's cache holds."""

import re
from collections.abc import Iterable, Sequence
from dataclasses import replace
from typing import Any
from uuid import UUID

from pydantic_ai.messages import (
    BinaryContent,
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelRequestPart,
    UserPromptPart,
    repair_messages,
)

from jess.tools.executor import plain

_MARK = re.compile(r"\[picture ([0-9a-f-]{36})\]")


def picture_mark(picture_id: UUID) -> str:
    return f"[picture {picture_id}]"


def picture_in(content: object) -> UUID | None:
    """The picture a mark stands for."""
    found = _MARK.fullmatch(content) if isinstance(content, str) else None
    try:
        return None if found is None else UUID(found[1])
    except ValueError:
        return None


def stored(messages: Iterable[ModelMessage]) -> list[Any]:
    """Without the stable part, which is sent with every request and kept once, and a mark for each picture."""
    bare = [
        replace(each, instructions=None, parts=[_marked(part) for part in each.parts])
        if isinstance(each, ModelRequest)
        else each
        for each in messages
    ]
    return plain(ModelMessagesTypeAdapter.dump_python(bare, mode="json"))


def _marked(part: ModelRequestPart) -> ModelRequestPart:
    if not isinstance(part, UserPromptPart) or isinstance(part.content, str):
        return part
    said = [f"[picture {each.identifier}]" if isinstance(each, BinaryContent) else each for each in part.content]
    return replace(part, content=said)


def restored(steps: Sequence[Any]) -> list[ModelMessage]:
    return ModelMessagesTypeAdapter.validate_python(list(steps))


def settled(messages: Sequence[ModelMessage]) -> list[ModelMessage]:
    """With what was cut closed: a call that never got its result gets one that says so, as every provider wants one."""
    return repair_messages(messages)
