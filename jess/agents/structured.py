"""One typed answer of a model, with no tools (tech §4.2, Structured): checked, asked again once, then a typed failure."""

from collections.abc import Callable

from pydantic import BaseModel
from pydantic_ai import Agent, ModelRetry
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.models import Model

from jess.ai.failures import InvalidOutputError


async def structured[T: BaseModel](
    model: Model, instructions: str, text: str, output: type[T], problem: Callable[[T], str | None] = lambda _: None
) -> T:
    """`problem`: what is wrong with one that fits the type, in words for the model; None: nothing is."""

    def check(answer: T) -> T:
        if (wrong := problem(answer)) is not None:
            raise ModelRetry(wrong)
        return answer

    agent = Agent(model, output_type=output, instructions=instructions, retries={"output": 1})
    agent.output_validator(check)
    try:
        # Streamed, so that one cut on the way costs what was written, not the most it could write
        async with agent.run_stream(text) as answer:
            return await answer.get_output()
    except UnexpectedModelBehavior:
        raise InvalidOutputError from None
