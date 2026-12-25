"""What was exchanged with a model, as it is stored and sent again: as it was, so the provider's cache holds."""

from collections.abc import Iterable, Sequence
from dataclasses import replace
from itertools import zip_longest
from typing import Any

from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    RetryPromptPart,
    ToolCallPart,
    ToolReturnPart,
)

from jess.tools.executor import plain


def stored(messages: Iterable[ModelMessage]) -> list[Any]:
    """Without the stable part, which is sent with every request and kept once."""
    bare = [replace(each, instructions=None) if isinstance(each, ModelRequest) else each for each in messages]
    return plain(ModelMessagesTypeAdapter.dump_python(bare, mode="json"))


def restored(steps: Sequence[Any]) -> list[ModelMessage]:
    return ModelMessagesTypeAdapter.validate_python(list(steps))


def settled(messages: list[ModelMessage]) -> list[ModelMessage]:
    """Without what was cut: calls that never got their results, which no provider takes back."""
    following = zip_longest(messages, messages[1:])
    return [each for each, after in following if each is not None and not _cut(each, after)]


def _cut(message: ModelMessage, after: ModelMessage | None) -> bool:
    calls = isinstance(message, ModelResponse) and any(isinstance(part, ToolCallPart) for part in message.parts)
    results = after is not None and any(isinstance(part, ToolReturnPart | RetryPromptPart) for part in after.parts)
    return calls and not results
