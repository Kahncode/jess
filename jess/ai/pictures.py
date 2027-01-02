"""Whether a request has pictures, which not every model takes."""

from collections.abc import Sequence

from pydantic_ai.messages import BinaryContent, ImageUrl, ModelMessage, ModelRequest, UserPromptPart


def has_pictures(messages: Sequence[ModelMessage]) -> bool:
    parts = [part for each in messages if isinstance(each, ModelRequest) for part in each.parts]
    given = [part.content for part in parts if isinstance(part, UserPromptPart) and not isinstance(part.content, str)]
    return any(isinstance(each, ImageUrl | BinaryContent) for content in given for each in content)
