"""One typed answer of a model, with no tools (tech §4.2, Structured): checked, asked again once, then a typed failure."""

from collections.abc import AsyncIterable, Callable, Sequence
from typing import Any

from pydantic import BaseModel
from pydantic_ai import Agent, ModelRetry, RunContext
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.messages import AgentStreamEvent, UserContent
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings

from jess.ai.failures import InvalidOutputError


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


async def _streamed(_: RunContext[Any], events: AsyncIterable[AgentStreamEvent]) -> None:
    """Having it makes each request a stream: one cut on the way costs what was written, not the most it could write."""
    async for _event in events:
        pass
