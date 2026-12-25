"""What was exchanged with a model, as it is stored and sent again: as it was, so the provider's cache holds."""

from collections.abc import Iterable, Sequence
from dataclasses import replace
from typing import Any

from pydantic_ai.messages import ModelMessage, ModelMessagesTypeAdapter, ModelRequest, repair_messages

from jess.tools.executor import plain


def stored(messages: Iterable[ModelMessage]) -> list[Any]:
    """Without the stable part, which is sent with every request and kept once."""
    bare = [replace(each, instructions=None) if isinstance(each, ModelRequest) else each for each in messages]
    return plain(ModelMessagesTypeAdapter.dump_python(bare, mode="json"))


def restored(steps: Sequence[Any]) -> list[ModelMessage]:
    return ModelMessagesTypeAdapter.validate_python(list(steps))


def settled(messages: Sequence[ModelMessage]) -> list[ModelMessage]:
    """With what was cut closed: a call that never got its result gets one that says so, as every provider wants one."""
    return repair_messages(messages)
