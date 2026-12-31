"""
A planning rule in your own words whose script broke (tech §3.6, D171): its plan waits, and the current one stays.

A run mends it, asks it the same again, and has the rule follow its mended script: the one change of a rule's script
that waits for no other yes (D189). Then what waited is planned. After 3 tries, one card.

A repair may end before it knew: no model could be asked, the sandbox was away, its process was cut. Its script is then
ahead of the rule, and the next one starts there (`given["named"]`, and the row's version), so a rule is never left broken.
"""

import re
from datetime import UTC, datetime
from typing import Self
from uuid import UUID, uuid7

from sqlalchemy import ColumnElement, exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.ai.failures import ModelCallError
from jess.commands.decisions.views import DecisionState
from jess.commands.layer import Actor, Command, Done, execute, record_entry
from jess.commands.library.changing import look_over
from jess.commands.library.decided import is_locked
from jess.commands.library.recorded import Library
from jess.commands.planning import arriving, own_answers
from jess.commands.planning.own_words import Asked, OwnRule
from jess.commands.planning.result import WhyRefused
from jess.commands.planning.runs import PlanningNowError, PlanRunKind, find_run
from jess.commands.repairs.cards import raise_stuck
from jess.commands.repairs.kept import Work as Given
from jess.commands.repairs.kept import begin, end, note_version
from jess.commands.repairs.mending import Mended, mend
from jess.commands.repairs.trouble import Trouble, trouble_of
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.scheduling.kinds import OwnWordsRule
from jess.commands.scheduling.rules import list_rules
from jess.db.library_models import LibraryFile
from jess.db.models import Decision, Run
from jess.db.planning_models import PlanRun
from jess.db.repair_models import ScriptRepair
from jess.db.scheduling_models import SchedulingRule
from jess.jobs import Work
from jess.library.bench import Bench
from jess.library.crashes import Broke, Crash, crash_of
from jess.library.described import description_of
from jess.library.tree import script_path
from jess.sandbox.running import NoSandboxError
from jess.solver.types import Strength as SolverStrength

# What a rule that met its own limits did, by the code of its run. The others are the sandbox's, not the rule's
_DID = {
    "time": "It didn't answer in time, for all of its tasks together",
    "memory": "It needed too much memory",
    "other": "It said something else than times",
    "tasks": "It didn't answer for every task",
}
_RAISED = re.compile(
    r"(?P<error>[A-Za-z_]+Error|[A-Za-z_]+Exception|InvalidOperation|StopIteration)(, line (?P<line>\d{1,5}))?"
)


class FollowMended(Command[None]):
    """Your rules follow the script they stand on, once it was mended: with nothing it could reach before or since."""

    command = "rules.follow_mended"
    script: str
    old: str
    new: str

    async def apply(self, session: AsyncSession) -> Done[None]:
        follows = update(SchedulingRule).where(SchedulingRule.script == self.script, SchedulingRule.version == self.old)
        await session.execute(follows.values(version=self.new, revision=SchedulingRule.revision + 1))
        return Done("Mended how I read one of your planning rules", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        rule = await _example_rule(session)
        return cls(script=rule.script, old=rule.version, new="b" * 40)


async def broke(work: Work, asked: Asked, why: str) -> None:
    """In the plan that asked it. Nothing for a card's rule, one you changed since or locked, or one being mended or that its card asks about."""
    if why not in _DID and _RAISED.fullmatch(why) is None:
        return
    said = asked.rule.said
    async with work.outside_run().transaction() as session:
        rule = await _followed(session, asked.rule.id)
        if rule != said or await is_locked(session, said.script) or await _is_known(session, said):
            return
        in_use = select(LibraryFile.in_use).where(LibraryFile.path == script_path(said.script))
        version = (await session.execute(in_use)).scalar_one_or_none()
        if version is None or (version != said.version and not await _is_left(session, said, version)):
            return
        given = {"week": asked.week, "tasks": list(asked.tasks.values()), "why": why, "named": said.version}
        await _queue(session, asked.rule.id, said.script, version, given)


async def _followed(session: AsyncSession, rule_id: UUID) -> OwnWordsRule | None:
    """What the rule says now. None: it is off or gone."""
    for each in await list_rules(session, rule_id):
        if each.is_on and isinstance(each.parameters, OwnWordsRule):
            return each.parameters
    return None


async def _is_known(session: AsyncSession, said: OwnWordsRule) -> bool:
    """It is being mended, or its card waits for you. Once you answered or dismissed that, it is mended again when it breaks."""
    under_way = exists().where(Run.id == ScriptRepair.run_id, Run.status == "running")
    asks = exists().where(Decision.id == ScriptRepair.decision_id, Decision.state == DecisionState.OPEN.value)
    known = ((ScriptRepair.state == "mending") & under_way) | asks
    return (await session.execute(select(ScriptRepair.id).where(_of(said), known).limit(1))).first() is not None


async def _is_left(session: AsyncSession, said: OwnWordsRule, version: str) -> bool:
    """The script in use is what a repair of this one left, and no change of yours."""
    left = select(ScriptRepair.id).where(_of(said), ScriptRepair.version == version)
    return (await session.execute(left.limit(1))).first() is not None


def _of(said: OwnWordsRule) -> ColumnElement[bool]:
    """The repairs of the version the rule names, wherever they took the script."""
    return (ScriptRepair.script == said.script) & (ScriptRepair.given["named"].astext == said.version)


async def _queue(session: AsyncSession, rule_id: UUID, script: str, version: str, given: dict[str, object]) -> None:
    repair_id = uuid7()
    new = NewRun(RunKind.MODEL, "background", state={"repair_id": str(repair_id)})
    run_id = await queue_run(session, mend_rule, new)
    work = Given(script, version, given)
    await begin(session, work, run_id, repair_id=repair_id, rule_id=rule_id, kept=given)
    await record_entry(session, actor=Actor.JESS, summary="One of your planning rules broke. I'm fixing it")


async def queue_again(session: AsyncSession, repair_id: UUID) -> None:
    """You said to try again: from the script as the last try left it. Nothing for a rule that is off or gone."""
    row = await session.get_one(ScriptRepair, repair_id)
    if row.rule_id is None or (said := await _followed(session, row.rule_id)) is None:
        return
    if not await _is_known(session, said):
        await _queue(session, row.rule_id, row.script, row.version, row.given or {})


@agent_job(name="scripts.mend_rule")
async def mend_rule(held: HeldRun) -> Outcome:
    repair_id = UUID((held.state or {})["repair_id"])
    async with held.record.transaction() as session:
        row = await session.get_one(ScriptRepair, repair_id)
        said = await _followed(session, row.rule_id) if row.rule_id else None
        session.expunge(row)
    library = await look_over(Bench.of(held))
    named = (row.given or {})["named"]
    if said is None or said.version != named or library.version(script_path(row.script)) != row.version:
        await _end(held, repair_id)
        return Outcome(result=RunResult.PROGRESS, output="You changed the rule since")
    asking = _Asking(held, row, said)
    try:
        done = await _mended(held, asking, library)
    except (ModelCallError, NoSandboxError) as error:
        await _end(held, repair_id)
        return Outcome(result=RunResult.FAILED, output=str(error))
    except Exception:
        await _end(held, repair_id)
        raise
    version = done.library.version(script_path(row.script)) or row.version
    async with held.record.transaction() as session:
        if done.works:
            follow = FollowMended(script=row.script, old=said.version, new=version)
            await execute(session, follow, actor=Actor.JESS)
            await end(session, repair_id, "mended", tries=done.tries, version=version)
        else:
            does = description_of(done.library.in_use[script_path(row.script)])
            title = f"I can't plan with your rule “{said.words}”"
            card = await raise_stuck(session, "rule", str(row.rule_id), repair_id, title, does=does)
            await end(session, repair_id, "stuck", tries=done.tries, version=version, decision_id=card)
            return Outcome(result=RunResult.FAILED, output="Didn't mend the rule in 3 tries: asked the user")
    async with held.record.transaction() as session:
        await _plan_again(session, row.rule_id)
    return Outcome(result=RunResult.DELIVER, output=f"Mended the rule, try {done.tries}")


async def _mended(held: HeldRun, asking: _Asking, library: Library) -> Mended:
    """One that a repair changed already is asked first: that fix may do, and where it breaks may have moved."""
    if asking.row.version == asking.given["named"]:
        trouble = asking.trouble(asking.given["why"], library)
    elif (trouble := await asking.again(library)) is None:
        return Mended(works=True, tries=0, library=library)
    return await mend(held, asking.row.id, library, trouble, asking.again)


async def _end(held: HeldRun, repair_id: UUID) -> None:
    async with held.record.transaction() as session:
        await end(session, repair_id, "ended")


class _Asking:
    """The rule asked again what it broke on, on the script as it is by then."""

    def __init__(self, held: HeldRun, row: ScriptRepair, said: OwnWordsRule) -> None:
        self.held, self.row, self.said, self.given = held, row, said, row.given or {}

    def trouble(self, why: str, library: Library) -> Trouble:
        return trouble_of(self.row.script, _crash(why, self.row.script, library), self._data, library)

    async def again(self, library: Library) -> Trouble | None:
        version = library.version(script_path(self.row.script)) or self.row.version
        # Before it is asked: whatever ends this repair, the next one starts from here
        async with self.held.record.transaction() as session:
            await note_version(session, self.row.id, version)
        rule = OwnRule(
            self.row.rule_id or self.row.id,
            self.said.model_copy(update={"version": version}),
            SolverStrength.WHEN_POSSIBLE,
            frozenset(),
        )
        tasks = {str(number): each for number, each in enumerate(self.given["tasks"])}
        said = await own_answers.run_rules(self.held.record, [Asked(rule, self.given["week"], "", tasks)])
        return self.trouble(said.why, library) if not said.answers else None

    @property
    def _data(self) -> dict[str, object]:
        return {"week": self.given["week"], "tasks": self.given["tasks"]}


def _crash(why: str, script: str, library: Library) -> Crash:
    if (raised := _RAISED.fullmatch(why)) is None:
        return Crash(_DID.get(why, "It failed"))
    places = [(script_path(script), int(raised["line"]))] if raised["line"] else []
    crash = crash_of(Broke(error=raised["error"], places=places, reached=False), script, library.in_use)
    return crash or Crash("It raised an error")


async def _plan_again(session: AsyncSession, rule_id: UUID | None) -> None:
    """The plan that waited, as it was asked for. One that Jess keeps up by itself looks at everything again."""
    from jess.commands.planning.starting import (  # noqa: PLC0415 - which plans, and asks the rules
        allow_exception,
        keep_plan_shown,
        preview_plan,
        start_replan,
    )

    last = await find_run(session, select(PlanRun).order_by(PlanRun.id.desc()).limit(1))
    waits = last is not None and last.refusal is not None and last.refusal.why is WhyRefused.RULE_UNANSWERED
    if last is None or not waits or last.refusal is None or getattr(last.refusal.rule, "rule_id", None) != rule_id:
        await arriving.queue(session)
        return
    try:
        if last.kind is PlanRunKind.REPLAN:
            await start_replan(session, last.week)
        elif last.keeps is not None:
            await keep_plan_shown(session, last.keeps)
        elif last.kind is PlanRunKind.PREVIEW:
            await preview_plan(session, datetime.now(UTC))
        elif last.item_id and last.rule_id and last.place_at:
            await allow_exception(session, last.item_id, last.rule_id, last.place_at)
    except PlanningNowError:
        # Another one started since, with the rule as it is now or not: this one looks after it
        await arriving.queue(session)


async def _example_rule(session: AsyncSession) -> OwnWordsRule:
    from jess.commands.proposals.own_words import KeepOwnWords  # noqa: PLC0415 - its card asks the rules

    rule = OwnWordsRule(words="No calls on Friday afternoons", script="no_friday_calls", version="a" * 40)
    await execute(session, KeepOwnWords(parameters=rule), actor=Actor.YOU)
    return rule
