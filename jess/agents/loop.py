"""
An agent at work (tech §4.1): it asks the model, runs the tools it calls, and asks again, until it has its output.

The output is checked: one that doesn't hold is asked again once, then it is an `InvalidOutputError` (tech §4.2). When a
tool asks you something, the loop ends with `Waiting`: whoever runs it waits, or keeps the state and ends. A run that was
stopped raises `RunStoppedError` at whatever it does next.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pydantic_ai import Agent, ModelRetry
from pydantic_ai.exceptions import UnexpectedModelBehavior, UsageLimitExceeded
from pydantic_ai.messages import (
    ModelMessage,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    ToolCallPart,
    UserContent,
)
from pydantic_ai.models import Model
from pydantic_ai.models.anthropic import AnthropicModelSettings
from pydantic_ai.models.openrouter import OpenRouterModelSettings
from pydantic_ai.run import AgentRun
from pydantic_ai.settings import ModelSettings
from pydantic_ai.tools import DeferredToolRequests, DeferredToolResults
from pydantic_ai.usage import RunUsage, UsageLimits
from pydantic_graph import End

from jess.agents.markers import broken_markers
from jess.agents.toolset import RunTools
from jess.ai.failures import InvalidOutputError, TooManyStepsError
from jess.ai.listed import ListedModel
from jess.commands.runs.leases import HeldRun
from jess.outside.gate import Gate
from jess.tools.executor import call_tool

# Requests to the model in one run: one that goes round in circles ends
MOST_REQUESTS = 50
SCRIPTS_RUN = "scripts_run"
# The boundary of the cache (tech §4.5): after the tools and the stable part; and again after what was said so far. Each
# model reads its own place's settings; OpenAI finds the boundary by itself
_CACHED: ModelSettings = {
    **OpenRouterModelSettings(
        openrouter_cache_tool_definitions=True, openrouter_cache_instructions=True, openrouter_cache_messages=True
    ),
    **AnthropicModelSettings(
        anthropic_cache_tool_definitions=True, anthropic_cache_instructions=True, anthropic_cache_messages=True
    ),
}


class Watcher:
    """What follows the loop: a chat's turn streams it. By itself, it does nothing."""

    async def before_request(self) -> Sequence[UserContent]:
        """What you said since: the next request has it."""
        return ()

    async def said(self, words: str) -> None:
        """More words of the text the model is writing."""

    async def wrote(self) -> None:
        """That text is whole, and stands."""

    async def took_back(self) -> None:
        """That text doesn't hold, and is asked again."""

    async def step(self, messages: list[ModelMessage]) -> None:
        """The tools a request called are done: all that this loop exchanged so far, without the history it was given."""


@dataclass(frozen=True)
class Waiting:
    """The run asked you something. It goes on with your answer as the result of `call_id`, beside the others'."""

    call_id: str
    decision_id: UUID
    title: str
    others: dict[str, Any]
    # A script of the library asked it: what it was run with, and where it was, to go on from there
    script: dict[str, Any] | None = None

    def results(self, answer: dict[str, Any]) -> DeferredToolResults:
        return DeferredToolResults(calls={**self.others, self.call_id: answer})


@dataclass
class AgentLoop[T]:
    held: HeldRun
    model: Model
    # The stable part of the prompt
    stable: str
    output: type[T]
    watcher: Watcher = field(default_factory=Watcher)
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    # What words from outside go through, for a turn whose checks no spending limit stops
    gate: Gate | None = None
    most_requests: int = field(default_factory=lambda: MOST_REQUESTS)
    # What is wrong with an output that fits the type, in words for the model; None: nothing is
    problem: Callable[[T], str | None] = lambda _: None
    # All that was exchanged, once it ended, or was stopped by a failure
    messages: list[ModelMessage] = field(default_factory=list, init=False)
    # Of these, what its passes added. Never found by the history's length: Pydantic AI joins requests in a row
    _new: list[ModelMessage] = field(default_factory=list, init=False)
    _tools: RunTools = field(init=False)
    # One count for all its passes, or each question would start it again
    _usage: RunUsage = field(default_factory=RunUsage, init=False)

    async def run(
        self,
        prompt: str | Sequence[UserContent] | None,
        history: Sequence[ModelMessage] = (),
        results: DeferredToolResults | None = None,
    ) -> T | Waiting:
        """Its output, or what it asked. `results`: what the calls at the end of `history` wait for."""
        said, messages = prompt, list(history)
        try:
            while True:
                output = await self._pass(said, messages, results)
                if not isinstance(output, DeferredToolRequests):
                    return output
                asked = await self._ask(output.calls)
                if isinstance(asked, Waiting):
                    return asked
                # None could be asked: the model hears why, and goes on
                said, messages, results = None, self.messages, DeferredToolResults(calls=asked)
        except UsageLimitExceeded:
            raise TooManyStepsError from None
        except UnexpectedModelBehavior:
            raise InvalidOutputError from None

    async def go_on(self, asked: Waiting, answer: dict[str, Any], history: Sequence[ModelMessage]) -> T | Waiting:
        """
        Its output once you answered, or what it asks next. `history`: all that was exchanged before.

        A script that asked goes on first, and what it gives is the result of the call that ran it.
        """
        self.messages = list(history)
        if asked.script is not None:
            ended = await script_goes_on(self.held, asked, answer, self.clock, self.gate)
            if isinstance(ended, Waiting):
                return ended
            answer = ended
        return await self.run(None, self.messages, asked.results(answer))

    async def _pass(
        self,
        prompt: str | Sequence[UserContent] | None,
        history: list[ModelMessage],
        results: DeferredToolResults | None,
    ) -> T | DeferredToolRequests:
        self._tools = RunTools(self.held, self.clock, self.gate)
        if isinstance(self.model, ListedModel):
            # An answer cut in the middle starts again with the next model: what it said doesn't hold
            self.model.restarts = self.watcher.took_back
        # Its deps are none: the tools' own hold the run
        agent: Agent[None, Any] = Agent(
            self.model,
            deps_type=type(None),
            output_type=[self.output, DeferredToolRequests],
            instructions=self.stable,
            toolsets=[self._tools],
            retries={"tools": 1, "output": 1},
            model_settings=_CACHED,
        )
        agent.output_validator(checked)
        agent.output_validator(self._holds)
        limits = UsageLimits(request_limit=self.most_requests)
        async with agent.iter(
            prompt, message_history=history, deferred_tool_results=results, usage_limits=limits, usage=self._usage
        ) as run:
            try:
                await self._follow(run)
            finally:
                self.messages = run.all_messages()
            self._new += run.new_messages()
            assert run.result is not None  # noqa: S101 - it ended
            return run.result.output

    def _holds(self, output: Any) -> Any:  # noqa: ANN401 - its output, or the calls it waits for
        if not isinstance(output, DeferredToolRequests) and (wrong := self.problem(output)) is not None:
            raise ModelRetry(wrong)
        return output

    async def _follow(self, run: AgentRun[None, Any]) -> None:
        node = run.next_node
        while not isinstance(node, End):
            if Agent.is_model_request_node(node):
                run.enqueue(*await self.watcher.before_request())
                async with node.stream(run.ctx) as stream:
                    async for event in stream:
                        if words := _words(event):
                            await self.watcher.said(words)
            wrote = node.model_response if Agent.is_call_tools_node(node) else None
            node = await run.next(node)
            if wrote is None:
                continue
            if any(isinstance(part, ToolCallPart) for part in wrote.parts) or isinstance(node, End):
                await self.watcher.wrote()
                # With what the tools answered, which the next request holds
                results = [node.request] if Agent.is_model_request_node(node) else []
                await self.watcher.step([*self._new, *run.new_messages(), *results])
            else:
                # It called nothing, and yet it is asked again
                await self.watcher.took_back()

    async def _ask(self, calls: list[ToolCallPart]) -> Waiting | dict[str, Any]:
        """Raise the card of the first call that can be: one question at a time."""
        waiting: Waiting | None = None
        results: dict[str, Any] = {}
        # The scripts first: theirs is raised already
        for call in sorted(calls, key=lambda each: each.tool_call_id not in self._tools.stopped):
            if waiting is None and (stopped := self._tools.stopped.get(call.tool_call_id)) is not None:
                script = {"arguments": call.args_as_dict(), "state": stopped.state}
                waiting = Waiting(call.tool_call_id, stopped.decision_id, stopped.title, results, script)
                continue
            if waiting is not None:
                results[call.tool_call_id] = {"error": "one_at_a_time", "detail": "Ask one question at a time"}
                continue
            arguments = call.args_as_dict()
            answered = await call_tool(self.held, call.tool_name, arguments, self.clock, self.gate)
            if answered.status == "done":
                title = str(arguments.get("card", {}).get("title", ""))
                waiting = Waiting(call.tool_call_id, UUID(answered.content["decision_id"]), title, results)
            else:
                results[call.tool_call_id] = answered.content
        return results if waiting is None else waiting


async def script_goes_on(
    held: HeldRun, asked: Waiting, answer: dict[str, Any], clock: Callable[[], datetime], gate: Gate | None
) -> Waiting | dict[str, Any]:
    """Run the script that asked, from where it was, with your answer: what it gives, or what it asks next."""
    assert asked.script is not None  # noqa: S101 - whoever calls looked
    state = {**asked.script["state"], "answer": answer}
    ran = await call_tool(held, SCRIPTS_RUN, asked.script["arguments"], clock, gate, goes_on=state)
    if (again := ran.stopped) is None:
        return ran.content
    script = {**asked.script, "state": again.state}
    return replace(asked, decision_id=again.decision_id, title=again.title, script=script)


def _words(event: object) -> str:
    if isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
        return event.part.content
    if isinstance(event, PartDeltaEvent) and isinstance(event.delta, TextPartDelta):
        return event.delta.content_delta
    return ""


def checked[T](output: T) -> T:
    """The text a chat shows, or any other output. `ModelRetry`: a marker in it can't be read."""
    if isinstance(output, str) and (broken := broken_markers(output)):
        msg = f"These markers can't be read: {', '.join(broken)}. Write the whole answer again, with each one as asked"
        raise ModelRetry(msg)
    return output
