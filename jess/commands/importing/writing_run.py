"""
The run that writes a script or a skill you kept (tech §4.6, §4.8): one typed answer of a model at a time, with no tool.

It gets what your card said the thing does, the old text, checked for orders and marked, and what the library has. Never
your data: what it writes may reach the web. The old text is only ever read. What it writes is checked in the sandbox
as any script is, or by its recorded example, and is then a change that waits (`jess.commands.library.drafts`), as all
that comes from someone else's words. After three tries it says what is missing.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.beside import FoundIn
from jess.commands.importing import in_chat
from jess.commands.importing.becoming import BECOMES
from jess.commands.importing.failing import failed_with
from jess.commands.importing.looking import clear_words
from jess.commands.importing.making import ToMake, cant_make, cant_write, kept_work, one_to_make, written
from jess.commands.importing.moving import held, queue_next
from jess.commands.importing.work import RoutineBecomes, ScriptBecomes
from jess.commands.importing.written import MissingSaid, ScriptWritten, SkillWritten, script_problem, skill_problem
from jess.commands.imports.content import texts_of
from jess.commands.injection.checked import Verdict
from jess.commands.layer import Actor, execute
from jess.commands.library.changing import checked, look_over
from jess.commands.library.drafts import DraftKind, KeepDraft
from jess.commands.library.listing import offered
from jess.commands.library.recorded import Library
from jess.commands.models.roles import Role
from jess.commands.routines.spec import ScriptPart, SkillPart
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.skills import recorded as skills
from jess.commands.skills.relying import SkillNotReadyError, check
from jess.db.fencing import RunStoppedError
from jess.db.import_models import ImportPiece
from jess.db.import_part_models import ImportMaking
from jess.db.pause import JessIsUpdatingError
from jess.library.bench import Bench
from jess.library.toolbox import function_of
from jess.library.tree import SHARED, is_module, is_script, is_test, script_name, script_path, test_of
from jess.settings import get_settings
from jess.skills.written import Content

TRIES = 3
_COMMANDS = frozenset({KeepDraft.command})
_NO_ANSWER = "The answer was cut, or didn't fit its type. Write less"
_WHY = "You kept it from what you brought from elsewhere"
_GIVES_ORDERS = "What it was made from seems to give me orders, so I don't use it"


@dataclass(frozen=True)
class _Old:
    """What there is to write it from: the old texts, checked, and all that the model is told."""

    texts: list[str]
    told: str
    library: Library


@dataclass(frozen=True)
class _Failed:
    why: str
    said: ScriptWritten | SkillWritten | None = None


@agent_job(name="imports.write_run")
async def write_kept(held_run: HeldRun) -> Outcome:
    async with held_run.record.transaction() as session:
        one = await _mine(session, held_run)
    if one is None:
        return Outcome(result=RunResult.SILENT, output="It isn't to be written any more")
    try:
        return await _end(held_run, one, await _in_tries(held_run, one))
    except RunStoppedError, JessIsUpdatingError:
        raise
    except Exception as error:  # noqa: BLE001 - whatever stops it, it is tried again, or you are asked
        failure = failed_with(error, held_run.id)
        async with held_run.record.transaction() as session:
            if (now := await _still(session, held_run, one)) is not None:
                await cant_write(session, now, failure)
        return Outcome(result=RunResult.FAILED, output=failure.why)


async def _mine(session: AsyncSession, held_run: HeldRun) -> ToMake | None:
    query = select(ImportMaking.thing_id).where(ImportMaking.run_id == held_run.id)
    thing_id = (await session.execute(query)).scalar_one_or_none()
    return None if thing_id is None else await one_to_make(session, thing_id)


async def _still(session: AsyncSession, held_run: HeldRun, one: ToMake) -> ToMake | None:
    """The import held, as it is moved on. None: you took your yes back meanwhile."""
    await held(session, one.import_id)
    await in_chat.end(session, held_run.id)
    return await _mine(session, held_run)


async def _end(held_run: HeldRun, one: ToMake, made: dict[str, str] | str) -> Outcome:
    """The change that waits, or what is missing."""
    name = one.becomes.name
    if isinstance(made, str):
        async with held_run.record.transaction() as session:
            if (now := await _still(session, held_run, one)) is not None:
                await cant_make(session, now, made)
                await queue_next(session, one.import_id)
        return Outcome(result=RunResult.FAILED, output=f"Couldn't write {name}: {made}")
    kind = DraftKind.SCRIPT if isinstance(one.becomes, ScriptBecomes) else DraftKind.SKILL
    before = "As it was before" if one.becomes.update else "Nothing here does this"
    draft = KeepDraft.model_validate(
        {"kind": kind, "files": made, "why": _WHY, "different": one.becomes.does}
        | {"before": before, "after": one.becomes.does}
    )
    async with held_run.work(_COMMANDS).transaction() as session:
        if (now := await _still(session, held_run, one)) is None:
            return Outcome(result=RunResult.SILENT, output="It isn't to be written any more")
        kept = await execute(session, draft, actor=Actor.JESS)
        await written(session, now, kept.value.id)
    return Outcome(result=RunResult.DELIVER, output=f"Wrote {name}")


async def _in_tries(held_run: HeldRun, one: ToMake) -> dict[str, str] | str:
    """What each file holds, checked; or what is missing, in words about the task."""
    old = await _old(held_run, one)
    if old is None:
        return _GIVES_ORDERS
    failed = _Failed("")
    for number in range(TRIES):
        told = old.told if not number else f"{old.told}\n\n{_again(failed)}"
        tried = await _try(held_run, one, old, told)
        if isinstance(tried, dict):
            return tried
        failed = tried
    return await _missing(held_run, one, failed)


async def _try(held_run: HeldRun, one: ToMake, old: _Old, told: str) -> dict[str, str] | _Failed:
    from jess.ai.failures import AnswerCutError, InvalidOutputError, ModelCallError  # noqa: PLC0415 - as below

    name, library = one.becomes.name, old.library
    try:
        if isinstance(one.becomes, ScriptBecomes):
            script = await _ask(
                held_run,
                "write-imported-script",
                told,
                ScriptWritten,
                lambda said: script_problem(said, name, library.with_files(_encoded(said.files(name))), old.texts),
            )
            result = await checked(Bench.of(held_run), library, _encoded(script.files(name)), tidy=True)
            if not result.passed:
                return _Failed("\n\n".join(result.problems), script)
            return {path: result.tree[path].decode() for path in script.files(name)}
        there = {script_name(each) for each in library.in_use if is_script(each)}
        skill = await _ask(
            held_run,
            "write-imported-skill",
            told,
            SkillWritten,
            lambda said: skill_problem(said, name, there, old.texts),
        )
    except AnswerCutError, InvalidOutputError:
        return _Failed(_NO_ANSWER)
    try:
        await check(held_run, name, skill.content)
    except SkillNotReadyError as error:
        if isinstance(error.__cause__, ModelCallError):
            # Nobody knows whether it is right
            raise error.__cause__ from None
        return _Failed("Its example doesn't come out as it must when a model follows the skill on it", skill)
    return skill.files(name)


def _encoded(files: dict[str, str]) -> dict[str, bytes | None]:
    return {path: text.encode() for path, text in files.items()}


async def _ask[T: BaseModel](held_run: HeldRun, prompt_name: str, told: str, output: type[T], problem: Any) -> T:  # noqa: ANN401
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415

    async with held_run.record.transaction() as session:
        name = await assistant_name(session, get_settings().data.root)
    user_id = held_run.record.user_id
    assert user_id is not None  # noqa: S101 - a run is someone's
    purpose = Purpose(Role.RESEARCH, run_id=held_run.id)
    model = await ModelCalls(held_run.record.database, held_run.client).model(user_id, purpose)
    return await structured(model, prompt(prompt_name, name), told, output, problem)


async def _missing(held_run: HeldRun, one: ToMake, failed: _Failed) -> str:
    """In words about the task, never about code (D171). Without an answer, in code's own."""
    from jess.ai.failures import InvalidOutputError  # noqa: PLC0415 - as above

    try:
        told = f"What it was to do: {one.becomes.does}\n\n{_again(failed)}"
        return (await _ask(held_run, "say-what-is-missing", told, MissingSaid, lambda _: None)).missing
    except InvalidOutputError:
        return "I tried three times, and what I wrote didn't do this reliably"


async def _old(held_run: HeldRun, one: ToMake) -> _Old | None:
    """None: its text seems to give orders. It was clear when its part was gone through, and is read again now."""
    from jess.outside.gate import Gate  # noqa: PLC0415 - `jess.ai` and the agents use the commands

    async with held_run.record.transaction() as session:
        query = select(ImportPiece).where(ImportPiece.id.in_(one.thing.piece_ids)).order_by(ImportPiece.id)
        pieces = list((await session.execute(query)).scalars())
        settings = await _settings_of(session, one)
        skill = (await skills.settle(session)).in_use(one.becomes.name)
    texts = [text for text in (await texts_of(one.import_id, pieces)).values() if text]
    gate = Gate(held_run)
    known = await clear_words(gate, FoundIn(place="import", id=one.import_id, name=pieces[0].path), texts)
    if any(known[each] is not Verdict.CLEAR for each in texts):
        return None
    library = await look_over(Bench.of(held_run), to_run=False)
    does = gate.say(one.becomes.does, Verdict.CLEAR)
    parts = [f"Write the {one.becomes.kind} {one.becomes.name}. What it does, as the user agreed to it:\n{does}"]
    if settings:
        said = gate.say(json.dumps(settings, ensure_ascii=False), Verdict.CLEAR)
        parts.append(f"The routine that uses it gives it these settings:\n{said}")
    parts += ["The old one, to read and never to copy:", *(gate.say(each, Verdict.CLEAR) for each in texts)]
    parts += _there_now(one, library, skill)
    return _Old(texts, "\n\n".join(parts), library)


async def _settings_of(session: AsyncSession, one: ToMake) -> dict[str, Any]:
    """What the routines you kept give it."""
    found: dict[str, Any] = {}
    for each in await kept_work(session, one.import_id):
        if isinstance(routine := BECOMES.validate_python(each.becomes), RoutineBecomes):
            for part in routine.parts:
                named = (
                    part.script if isinstance(part, ScriptPart) else part.skill if isinstance(part, SkillPart) else ""
                )
                if (part.type, named) == (one.becomes.kind, one.becomes.name) and part.type != "own":
                    found |= part.settings  # pyright: ignore[reportAttributeAccessIssue] - no part of your own
    return found


def _there_now(one: ToMake, library: Library, skill: Content) -> list[str]:
    """What the library has to build on, and the one it takes the place of."""
    tree = library.in_use
    if not isinstance(one.becomes, ScriptBecomes):
        scripts = [f"- {script_name(each)}" for each in sorted(tree) if is_script(each)]
        now = [f"The skill as it is now, to change:\n{skill.text}"] if one.becomes.update and skill.text else []
        return ["The scripts it may call:", "\n".join(scripts) or "None.", *now]
    shared = [each for each in sorted(tree) if is_module(each) and each.startswith(SHARED) and not is_test(each)]
    offers = [f"- {path}: {'; '.join(said)}" for path in shared if (said := offered(tree[path]))]
    found = ["What library/shared/ offers. Use it rather than writing it again:", "\n".join(offers)]
    found += [f"How it calls {each}:\n{code}" for each in one.becomes.tools if (code := function_of(each))]
    path = script_path(one.becomes.name)
    if one.becomes.update and path in tree:
        found += ["The script and its tests as they are now, to change:"]
        found += [tree[each].decode() for each in (path, test_of(path)) if each in tree]
    return found


def _again(failed: _Failed) -> str:
    said: Sequence[str] = ["The last try didn't work.", failed.why]
    if failed.said is not None:
        said = [*said, "It was:", *(str(each) for each in failed.said.model_dump().values())]
    return "\n\n".join(said)
