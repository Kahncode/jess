"""
The models of a pick as one (tech §4.3, D212): the first that can answer does, and the next goes on when it can't.

Each request tries the list from its start, and passes over what rests (`jess.commands.models.rests`). The next takes over
only for what `ModelCallError.passes_on` says: a limit, a place that is down or refuses its key, a model that is gone;
never for a poor answer, nor a request refused for what it says. It gets the same messages, which are Jess's own. An
answer cut in the middle starts again with the next: `restarts` hears that what was said so far doesn't hold.
"""

from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, override
from uuid import UUID

from pydantic_ai import RunContext
from pydantic_ai.exceptions import ModelAPIError, UnexpectedModelBehavior
from pydantic_ai.messages import (
    BinaryContent,
    ImageUrl,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ModelResponseStreamEvent,
    UserPromptPart,
)
from pydantic_ai.models import Model, ModelRequestParameters, StreamedResponse
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import RequestUsage

from jess.ai.failures import (
    AnswerCutError,
    ModelBusyError,
    ModelCallError,
    ModelDownError,
    ModelGoneError,
    ModelKeyRefusedError,
    ModelsRestError,
    NoCreditError,
    failure_of,
)
from jess.commands.models.picks import Pick
from jess.commands.models.places import ABOUT
from jess.commands.models.rests import Rest, Rests, answered, read_rests, rest
from jess.commands.runs.cards import when
from jess.db.database import Database
from shared.core.logging import get_logger

# What ends by itself: the others wait for you, and are told as they are
_FOR_A_WHILE = (ModelBusyError, ModelDownError)
_FOR_YOU = {each.code: each for each in (ModelKeyRefusedError, NoCreditError, ModelGoneError)}


@dataclass(frozen=True)
class Listed:
    pick: Pick
    model: Model
    # It takes pictures
    sees: bool


class ListedModel(FallbackModel):
    def __init__(self, database: Database, user_id: UUID, listed: Sequence[Listed]) -> None:
        super().__init__(*(each.model for each in listed))
        self.database, self.user_id, self.listed = database, user_id, listed
        self.restarts: Callable[[], Awaitable[None]] | None = None

    @override
    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        tries = _Tries(self, _has_pictures(messages))
        while True:
            model = (await tries.next()).model
            try:
                prepared = model.prepare_messages(messages, model_request_parameters)
                response = await model.request(prepared, model_settings, model_request_parameters)
            except ModelCallError as error:
                await tries.failed(error)
            else:
                await tries.answered()
                return response

    @override
    @asynccontextmanager
    async def request_stream(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
        run_context: RunContext[Any] | None = None,
    ) -> AsyncIterator[StreamedResponse]:
        def begin(model: Model) -> Any:  # noqa: ANN401 - what opens a stream
            prepared = model.prepare_messages(messages, model_request_parameters)
            return model.request_stream(prepared, model_settings, model_request_parameters, run_context)

        streamed = _Streamed(model_request_parameters, self, _Tries(self, _has_pictures(messages)), begin)
        try:
            await streamed.open()
            yield streamed
        finally:
            await streamed.release()


@dataclass
class _Tries:
    """One request's way down the list."""

    of: ListedModel
    pictures: bool
    _done: set[int] = field(default_factory=set)
    _failed: list[ModelCallError] = field(default_factory=list)
    _rests: Rests | None = None
    _now: int = 0

    async def next(self) -> Listed:
        """The next that can be asked. Raises what stopped them when there is none."""
        async with self.of.database.transaction(user_id=self.of.user_id) as session:
            self._rests = await read_rests(session)
            resting: list[Rest] = []
            for number, each in enumerate(self.of.listed):
                if (rests := self._rests.of(each.pick)) is not None:
                    self._note(resting, rests, number, each.pick)
                # One that can't see them would refuse the whole request
                elif number not in self._done and (each.sees or not self.pictures or number == 0):
                    self._now = number
                    return each
            back = min((each.until for each in resting), default=None)
            at = None if back is None else await when(session, back)
        raise self._why(back, at)

    def _note(self, resting: list[Rest], rests: Rest, number: int, pick: Pick) -> None:
        if (for_you := _FOR_YOU.get(rests.why)) is None:
            resting.append(rests)
        elif number not in self._done:
            self._done.add(number)
            self._failed.append(for_you(ABOUT[pick.place].label))

    def _why(self, back: datetime | None, at: str | None) -> ModelCallError:
        """A cut answer may be asked again at once; then, when the first is back; then, what only you can change."""
        if (cut := next((each for each in self._failed if isinstance(each, AnswerCutError)), None)) is not None:
            return cut
        if back is not None and at is not None:
            return ModelsRestError(back, at)
        return self._failed[0]

    @property
    def current(self) -> Pick:
        return self.of.listed[self._now].pick

    async def failed(self, error: ModelCallError) -> None:
        """Go to the next one, or raise it when no other would do better."""
        if error.passes_on is None:
            raise error
        pick = self.current
        self._done.add(self._now)
        self._failed.append(error)
        get_logger().warning("A model could not answer", place=pick.place, model=pick.model, error=error.code)
        if error.passes_on != "nothing":
            async with self.of.database.transaction(user_id=self.of.user_id) as session:
                await rest(session, pick, error.code, error.reset, whole_place=error.passes_on == "place")

    async def answered(self) -> None:
        pick = self.current
        if self._rests is not None and self._rests.marks(pick):
            async with self.of.database.transaction(user_id=self.of.user_id) as session:
                await answered(session, pick)


# What a stream says of itself as it goes, in fields the library reads
_SAID = (
    "final_result_event",
    "provider_response_id",
    "provider_details",
    "canonical_system",
    "pricing_provider",
    "finish_reason",
    "state",
    "metadata",
)


@dataclass
class _Streamed(StreamedResponse):
    """The answer of the first model that gives one whole. What a cut one said is left behind."""

    of: ListedModel
    tries: _Tries
    begin: Callable[[Model], Any]
    _stack: AsyncExitStack = field(default_factory=AsyncExitStack, init=False)
    _inner: StreamedResponse | None = field(default=None, init=False)

    async def open(self) -> None:
        while True:
            model = (await self.tries.next()).model
            try:
                self._inner = await self._stack.enter_async_context(self.begin(model))
            except ModelCallError as error:
                await self._left(error)
            else:
                return

    async def _left(self, error: ModelCallError) -> None:
        await self.release()
        await self.tries.failed(error)

    async def release(self) -> None:
        stack, self._stack = self._stack, AsyncExitStack()
        await stack.aclose()

    @override
    def __aiter__(self) -> AsyncIterator[ModelResponseStreamEvent]:
        if self._event_iterator is None:
            self._event_iterator = self._get_event_iterator()
        return self._event_iterator

    @override
    async def _get_event_iterator(self) -> AsyncIterator[ModelResponseStreamEvent]:
        while True:
            said = False
            try:
                async for event in self.inner:
                    self._copy()
                    said = True
                    yield event
            except (ModelCallError, ModelAPIError, UnexpectedModelBehavior) as error:
                if self.cancelled:
                    raise
                failed = error if isinstance(error, ModelCallError) else failure_of(error, self._label)
                if not isinstance(failed, ModelCallError):
                    raise failed from None
                await self._left(failed)
                await self._again(said=said)
            else:
                self._copy()
                self._finished = not self.cancelled
                await self.tries.answered()
                return

    async def _again(self, *, said: bool) -> None:
        """The next one, from the start. When none is left, what was said still doesn't hold if others were asked."""
        if said and self.of.restarts is not None and len(self.of.listed) > 1:
            await self.of.restarts()
        await self.open()
        self.final_result_event = None

    def _copy(self) -> None:
        for name in _SAID:
            setattr(self, name, getattr(self.inner, name))

    @property
    def inner(self) -> StreamedResponse:
        assert self._inner is not None  # noqa: S101 - `open` comes first
        return self._inner

    @property
    def _label(self) -> str:
        return ABOUT[self.tries.current.place].label

    @override
    def get(self) -> ModelResponse:
        return self.inner.get()

    @override
    async def close_stream(self) -> None:
        await self.inner.cancel()

    @property
    @override
    def usage(self) -> RequestUsage:
        return self.inner.usage

    @property
    @override
    def model_name(self) -> str:
        return self.inner.model_name

    @property
    @override
    def provider_name(self) -> str | None:
        return self.inner.provider_name

    @property
    @override
    def provider_url(self) -> str | None:
        return self.inner.provider_url

    @property
    @override
    def timestamp(self) -> datetime:
        return self.inner.timestamp


def _has_pictures(messages: Sequence[ModelMessage]) -> bool:
    parts = [part for each in messages if isinstance(each, ModelRequest) for part in each.parts]
    given = [part.content for part in parts if isinstance(part, UserPromptPart) and not isinstance(part.content, str)]
    return any(isinstance(each, ImageUrl | BinaryContent) for content in given for each in content)
