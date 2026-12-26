"""One typed answer of a model, with no tools (tech §4.2, Structured): checked, asked again once, then a typed failure."""

import json
from collections.abc import AsyncIterable, Callable, Sequence
from typing import Any

from pydantic import BaseModel, ValidationError
from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.messages import AgentStreamEvent, UserContent
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings

from jess.ai.failures import InvalidOutputError
from jess.outside.markers import has_marks, unmarked


async def structured[T: BaseModel](  # noqa: PLR0913 - a call's parts
    model: Model,
    instructions: str,
    text: str | Sequence[UserContent],
    output: type[T],
    problem: Callable[[T], str | None] = lambda _: None,
    *,
    settings: ModelSettings | None = None,
) -> T:
    """`problem`: what is wrong with one that fits the type, in words for the model; None: nothing is. `settings`: beside the model's own."""

    def check(answer: T) -> T:
        answer = _without_marks(answer)
        if (wrong := problem(answer)) is not None:
            raise ModelRetry(wrong)
        return answer

    agent = Agent(model, output_type=output, instructions=instructions, retries={"output": 1}, model_settings=settings)
    agent.output_validator(check)
    try:
        # Not `run_stream`, which ends at the first answer and never asks again
        return (await agent.run(text, event_stream_handler=_streamed)).output
    except UnexpectedModelBehavior:
        raise InvalidOutputError from None


def _without_marks[T: BaseModel](answer: T) -> T:
    """The marks around someone else's words are for models alone: one that copies them doesn't keep them."""
    if not has_marks(written := answer.model_dump_json()):
        return answer
    try:
        return type(answer).model_validate(unmarked(json.loads(written)))
    except ValidationError:
        msg = "Leave out the marks around the texts, such as <<outside …>>, and give your answer again"
        raise ModelRetry(msg) from None


async def _streamed(_: RunContext[Any], events: AsyncIterable[AgentStreamEvent]) -> None:
    """Having it makes each request a stream: one cut on the way costs what was written, not the most it could write."""
    async for _event in events:
        pass
