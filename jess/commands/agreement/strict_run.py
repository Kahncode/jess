"""
The run that reads the lines you changed (tech §1.3, §4.2): one typed answer of a model, with no tools.

It says which are strict, and which built-in rule each would be. All it may do with that is ask you: the database
refuses it any other command, whatever the model wrote.
"""

from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.agreement.docs import find_doc
from jess.commands.agreement.strict import offer
from jess.commands.agreement.strict_job import changed_lines, look_again
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.items.common import Mode
from jess.commands.layer import CommandError
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.scheduling.kinds import HoursRule, Parameters
from jess.commands.scheduling.rules import NewRule
from jess.commands.scheduling.scope import Scope
from jess.commands.scheduling.windows import list_windows
from jess.db.user import require_user
from jess.settings import get_settings


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Its number among the lines given, from 1
    line: Annotated[int, Field(ge=1)]
    rule: Parameters
    # The kind of work it is about; null: everything
    mode: Mode | None = None


class _Found(BaseModel):
    model_config = ConfigDict(extra="forbid")
    strict: Annotated[list[_Strict], Field(max_length=100)]


@dataclass(frozen=True)
class _Asked:
    user: UUID
    space_id: UUID | None
    since: UUID | None
    lines: list[str]
    windows: dict[UUID, str]
    assistant: str

    def told(self) -> str:
        windows = "\n".join(f"- {window_id}: {name}" for window_id, name in self.windows.items()) or "None"
        lines = "\n".join(f"{number}. {line}" for number, line in enumerate(self.lines, start=1))
        about = "These lines are about one space of theirs alone.\n\n" if self.space_id else ""
        return f"{about}Times of the week they named:\n{windows}\n\nLines:\n{lines}"

    def problem(self, found: _Found) -> str | None:
        wrong = [f"there is no line {each.line}" for each in found.strict if each.line > len(self.lines)]
        named = {each for one in found.strict if isinstance(one.rule, HoursRule) for each in one.rule.windows}
        wrong += [f"no time of the week {each} was given" for each in sorted(named - self.windows.keys())]
        return "; ".join(wrong[:10]) or None

    def rules(self, found: _Found) -> dict[str, NewRule]:
        """One for each line, the first given. In a space, a rule on a kind of work would reach the other spaces."""
        rules: dict[str, NewRule] = {}
        for each in found.strict:
            if self.space_id is None or each.mode is None:
                scope = Scope(space_id=self.space_id, mode=each.mode)
                rules.setdefault(self.lines[each.line - 1], NewRule(parameters=each.rule, applies_to=scope))
        return rules


@agent_job(name="agreement.read_strict")
async def read_strict(held: HeldRun) -> Outcome:
    from jess.ai.failures import InvalidOutputError  # noqa: PLC0415 - `jess.ai` uses the commands

    async with held.record.transaction() as session:
        asked = await _ask(session, held)
    if not asked.lines:
        return Outcome(result=RunResult.SILENT, output="Nothing changed any more")
    try:
        rules = asked.rules(await _read(held, asked))
    except CommandError as error:
        if not isinstance(error, InvalidOutputError):
            async with held.record.transaction() as session:
                await look_again(session, asked.space_id, asked.since, (held.state or {})["tries"])
        return Outcome(result=RunResult.FAILED, output=str(error))
    async with held.work(frozenset({RaiseDecision.command})).transaction() as session:
        # Locked, so that no save takes a line away while it is offered
        await find_doc(session, "working", asked.space_id, lock=True)
        for line in await changed_lines(session, asked.space_id, asked.since):
            if line in rules:
                await offer(session, asked.space_id, line, rules[line])
    return Outcome(result=RunResult.SILENT, output=f"Lines read: {len(asked.lines)}, strict: {len(rules)}")


async def _ask(session: AsyncSession, held: HeldRun) -> _Asked:
    state = held.state or {}
    space_id, since = (UUID(state[name]) if state[name] else None for name in ("space_id", "since"))
    return _Asked(
        await require_user(session),
        space_id,
        since,
        await changed_lines(session, space_id, since),
        {each.id: each.name for each in await list_windows(session)},
        await assistant_name(session, get_settings().data.root),
    )


async def _read(held: HeldRun, asked: _Asked) -> _Found:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415

    purpose = Purpose(Role.CLASSIFIER, space_id=asked.space_id, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(asked.user, purpose)
    return await structured(model, prompt("strict", asked.assistant), asked.told(), _Found, asked.problem)
