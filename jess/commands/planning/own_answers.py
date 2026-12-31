"""
Asking your rules in your own words (tech §3.6), all in one run of the sandbox, before the solver, and what they said kept.

A rule that crashes, says something else than times, or doesn't answer in time stops the plan that asked, whatever its
strength: the current one stays, and it says which rule. Jess mends it (D171, `jess.commands.repairs.rules`). Nothing of it reaches the solver, nor any other rule.
"""

import json
import re
from collections.abc import Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager, nullcontext
from datetime import timedelta
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.library.files import in_files, library_files
from jess.commands.planning.own_words import Asked, UnansweredError
from jess.commands.planning.result import Refusal, RefusedError, UnansweredRule, WhyRefused
from jess.commands.refused import CommandError
from jess.db.scheduling_models import RuleAnswer
from jess.db.user import require_user
from jess.jobs import Work
from jess.library.checks import command
from jess.library.planning import Times
from jess.library.ruling import PATH, contract
from jess.library.tree import SCRIPTS
from jess.sandbox.client import Ended, Limits, Program
from jess.sandbox.running import run_program
from shared.sandbox_frames import Reason

# What one rule has for all of its tasks, and what starting the run may take
SECONDS, _START = 10, 20
LIMITS = Limits(memory_mb=768, output_kb=64, files_mb=64)
# How often it asks again when something changes meanwhile
_TRIES = 4
# Weeks go by, and calendars change: an answer nobody asks for any more goes
_KEPT = timedelta(days=30)
_WHY = {
    "time": "It didn't answer in time",
    "memory": "It needed too much memory",
    "limit": "It met a limit",
    "run": "It couldn't be run",
    "other": "It said something else than times",
    "tasks": "It didn't answer for every task",
}
# An error's type and line. Nothing else a run says of one is repeated: it may be an event's, in someone else's words
_ERROR = re.compile(r"[A-Za-z_]{1,60}(, line \d{1,5})?")


class Said(BaseModel):
    """What the run left: the rules' answers in their order, and why the next one has none."""

    answers: list[list[Times]]
    why: str


async def answered[T](work: Work | AsyncSession, read: Callable[[], Awaitable[T]], *, for_chat: bool = False) -> T:
    """What `read` gives, with each rule it needs asked first. `RefusedError` when one doesn't answer."""
    for _ in range(_TRIES):
        try:
            return await read()
        except UnansweredError as error:
            await ask(work, error.asked, for_chat=for_chat)
    raise RefusedError(Refusal(why=WhyRefused.KEPT_CHANGING))


async def ask(work: Work | AsyncSession, asked: Sequence[Asked], *, for_chat: bool = False) -> None:
    """In a job, no transaction is open while they run, and what is kept is no part of any run's change set."""
    said = await run_rules(work, asked, for_chat=for_chat)
    async with _step(work) as session:
        for each, times in zip(asked, said.answers, strict=False):
            await _keep(session, each, times)
    if len(said.answers) < len(asked):
        wrong = asked[len(said.answers)]
        if isinstance(work, Work):
            from jess.commands.repairs.rules import broke  # noqa: PLC0415 - which plans again

            await broke(work, wrong, said.why)
        raise _refused(wrong, _why(said.why))


async def run_rules(work: Work | AsyncSession, asked: Sequence[Asked], *, for_chat: bool = False) -> Said:
    """One run of the sandbox, and nothing of it kept."""
    async with _step(work) as session:
        files = await _files(session, asked)
    limits = Limits(**(vars(LIMITS) | {"seconds": SECONDS * len(asked) + _START}))
    try:
        ended = await run_program(Program(command("rules"), files, limits=limits), for_chat=for_chat)
    except CommandError as error:
        raise _refused(asked[0], str(error)) from error
    return _read(asked, ended)


def _step(work: Work | AsyncSession) -> AbstractAsyncContextManager[AsyncSession]:
    return work.outside_run().transaction() if isinstance(work, Work) else nullcontext(work)


def _why(code: str) -> str:
    return _WHY.get(code) or (code if _ERROR.fullmatch(code) else "It failed")


def _refused(asked: Asked, why: str) -> RefusedError:
    rule = UnansweredRule(rule_id=asked.rule.id, words=asked.rule.said.words)
    return RefusedError(Refusal(why=WhyRefused.RULE_UNANSWERED, rule=rule, detail=why))


async def _files(session: AsyncSession, asked: Sequence[Asked]) -> dict[str, bytes]:
    """The version of each rule you said yes to, whatever its script became since, and what they are asked."""
    versions = sorted({each.rule.said.version for each in asked})
    repo = library_files(session).repo
    try:
        held = await in_files(lambda: repo.contents(versions))
    except CommandError as error:
        raise _refused(asked[0], str(error)) from error
    if gone := next((each for each in asked if each.rule.said.version not in held), None):
        raise _refused(gone, "Its script isn't there any more")
    rules = [{"name": _name(each), "week": each.week, "tasks": list(each.tasks.values())} for each in asked]
    empty = {"library/__init__.py": b"", f"{SCRIPTS}__init__.py": b""}
    scripts = {f"{SCRIPTS}{_name(each)}.py": held[each.rule.said.version] for each in asked}
    return {
        **empty,
        PATH: contract(),
        **scripts,
        "rules.json": json.dumps({"rules": rules, "seconds": SECONDS}).encode(),
    }


def _name(asked: Asked) -> str:
    return f"rule_{asked.rule.said.version}"


def _read(asked: Sequence[Asked], ended: Ended) -> Said:
    """Written by code nobody believes: read as times, or not at all."""
    if ended.reason is not Reason.FINISHED:
        return Said(answers=[], why="limit")
    if ended.exit_code != 0:
        return Said(answers=[], why="run")
    try:
        said = Said.model_validate_json(ended.files.get("answers.json", b""))
    except ValidationError:
        return Said(answers=[], why="other")
    for index, (each, times) in enumerate(zip(asked, said.answers, strict=False)):
        if len(times) != len(each.tasks):
            return Said(answers=said.answers[:index], why="tasks")
    return said


async def _keep(session: AsyncSession, asked: Asked, times: Sequence[Times]) -> None:
    said: dict[str, Any] = {name: each.model_dump(mode="json") for name, each in zip(asked.tasks, times, strict=True)}
    new = insert(RuleAnswer).values(user_id=await require_user(session), digest=asked.digest, answers=said)
    both = {"answers": RuleAnswer.answers.op("||")(new.excluded.answers), "created_at": func.now()}
    await session.execute(new.on_conflict_do_update(index_elements=["user_id", "digest"], set_=both))
    await session.execute(delete(RuleAnswer).where(RuleAnswer.created_at < func.now() - _KEPT))
