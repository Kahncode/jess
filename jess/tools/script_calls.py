"""
What a script says to Jess while it runs, and what it gets back (tech §1.4, §4.6; D166): one JSON object a line, each way.

- `tool`: one of Jess's tools, by the executor of the run that started the script: its grants, fence, taint, change set,
  trust rules and record. Refused unless the script declares it.
- `decide`: one narrow typed decision by a model (`deciding`).
- `once` and `did`: something the script did itself, not to be done again.

A question to you ends the program. With your answer the script starts again from the beginning, and each call it made
before gets the answer it got then, from the journal, without being made: nothing is done twice. One that then calls
something else is stopped. As a request to a service isn't in the journal, none may come before a question but in `once`.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError

from jess.commands.refused import CommandError
from jess.db.plain import plain
from jess.outside.markers import unmarked
from jess.tools.deciding import Decide, decided
from jess.tools.executor import call_tool
from jess.tools.registry import TOOLS, Call, Stopped
from shared.sandbox_frames import MOST_BYTES

# In one run of a script: one that goes round in circles ends
MOST_CALLS = 1_000


class AskedYou(Exception):  # noqa: N818 - no error: the script waits
    """The script asked you something: its program ends here."""

    def __init__(self, stopped: Stopped) -> None:
        super().__init__(stopped.title)
        self.stopped = stopped


class WentAnotherWayError(CommandError):
    code = "went_another_way"

    def __init__(self) -> None:
        super().__init__(
            "After the answer, the script did something else than before the question, so it was stopped: nothing was"
            " done twice. Have it take the time from now(), and do what changes from one run to the next in once()"
        )


class _Said(BaseModel):
    """One line of a script: exactly one of the four."""

    model_config = ConfigDict(extra="forbid")
    tool: str | None = None
    arguments: dict[str, Any] = {}
    decide: Decide | None = None
    once: str | None = None
    did: str | None = None
    value: Any = None
    # It may have reached a service since it started, outside `once`
    reached: bool = False


@dataclass
class ScriptCalls:
    call: Call
    # The tools it declares
    tools: frozenset[str]
    # The texts written out in its code, which a question to a model is one of
    written: frozenset[str]
    # It has a way out
    reaches: bool
    # Each call that was answered, with its answer: those of before your answer first
    journal: list[dict[str, Any]] = field(default_factory=list)
    most_calls: int = MOST_CALLS
    # Off for a script that can ask nothing: it never starts again from here, and its answers may be a whole app
    keeps_journal: bool = True
    _before: list[dict[str, Any]] = field(default_factory=list, init=False)
    _made: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        self._before = list(self.journal)

    async def __call__(self, line: bytes) -> bytes:
        try:
            # As PostgreSQL can keep it
            message = plain(json.loads(line))
            said = _Said.model_validate(message)
        except ValueError, ValidationError:
            return _line(_error("not_understood", "Call Jess with the functions of library.jess"))
        self._made += 1
        if self._made > self.most_calls:
            return _line(_error("too_many_calls", f"A script makes {self.most_calls} calls at most in one run"))
        message.pop("reached", None)
        asked = {"once": said.did} if said.did is not None else message
        for number, each in enumerate(self._before):
            if each["asked"] == asked:
                return _line(self._before.pop(number)["answer"])
        if self._before:
            raise WentAnotherWayError
        if said.once is not None:
            return _line({"content": {"new": True}})
        answer = await self._answer(said, message)
        if len(_line(answer)) > MOST_BYTES:
            answer = _error("too_long", "The answer is too long: ask for less at a time")
        if self.keeps_journal:
            self.journal.append({"asked": asked, "answer": answer})
        return _line(answer)

    async def _answer(self, said: _Said, message: dict[str, Any]) -> dict[str, Any]:
        if said.did is not None:
            return {"content": {"done": said.value}}
        if said.decide is not None:
            try:
                return {"content": await decided(self.call, said.decide, self.written)}
            except CommandError as error:
                return _error(error.code, str(error))
        if said.tool is not None:
            return await self._tool(said.tool, said, message)
        return _error("not_understood", "Call Jess with the functions of library.jess")

    async def _tool(self, name: str, said: _Said, message: dict[str, Any]) -> dict[str, Any]:
        asks = name in TOOLS and TOOLS[name].waits
        if asks and self.reaches and said.reached:
            return _error(
                "ask_first", "Ask before you reach a service, or reach it inside once(): it would be done again"
            )
        held, clock, gate = self.call.held, self.call.clock, self.call.gate
        answered = await call_tool(held, name, said.arguments, clock, gate, only=self.tools)
        if answered.status != "done":
            return unmarked(answered.content)
        if asks:
            title = str(said.arguments.get("card", {}).get("title", ""))
            state = {"journal": self.journal, "asked": message}
            raise AskedYou(Stopped(UUID(answered.content["decision_id"]), title, state))
        # The marks around someone else's words are for models: the run is tainted, and what the script gives is marked
        return {"content": unmarked(answered.content)}


def with_answer(state: Mapping[str, Any]) -> list[dict[str, Any]]:
    """The journal of a script that asked you something, once you answered."""
    return [*state["journal"], {"asked": state["asked"], "answer": {"content": state["answer"]}}]


def _error(code: str, detail: str) -> dict[str, Any]:
    return {"error": code, "detail": detail}


def _line(answer: Mapping[str, Any]) -> bytes:
    return json.dumps(answer).encode()
