"""
The run that sorts a capture (tech §1.3, §3.8): one typed answer of a model, with no tools, which code then carries out.

It may run one command alone: for your own words, the one that sorts them; for anything from outside, the one that
proposes, which adds only what you allowed. The database refuses it any other, whatever the model wrote.
"""

import asyncio
from collections.abc import Collection
from dataclasses import dataclass
from uuid import UUID

from pydantic_ai.models import Model
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.agreement.texts import how_to_work
from jess.commands.brain.core import core_facts
from jess.commands.captures.files import CaptureFiles
from jess.commands.captures.interpreting import Found, Known, problem, resolved
from jess.commands.captures.knowing import Beside, known_for
from jess.commands.captures.matching import maybe_same, open_items
from jess.commands.captures.queueing import HELD_BACK, UNCHECKED, Failure, cant_sort
from jess.commands.captures.reading import Reading, What, as_it_is
from jess.commands.captures.sorting import ProposeThings, SortCapture, lock_sorting
from jess.commands.captures.views import CaptureState
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.beside import FoundIn
from jess.commands.decisions.views import item_space
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.models.roles import Role, model_for
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.capture_models import Capture
from jess.db.fencing import RunStoppedError
from jess.db.model_models import ModelPrice
from jess.db.pause import JessIsUpdatingError
from jess.db.user import require_user
from jess.settings import get_settings
from shared.core.logging import get_logger

# How often it reads again when something close to it was added meanwhile
_ATTEMPTS = 3
_LOST = Failure("picture_lost", "The picture is gone", again=False)
_BLIND = Failure("no_vision", "The model I use for pictures can't see them: pick another in Settings, Tools and models")
# Why the run itself refuses to read one
_KNOWN = {each.code: each for each in (_BLIND, HELD_BACK, UNCHECKED)}
_UNEXPECTED = Failure("unexpected", "Something went wrong on my side")


@dataclass(frozen=True)
class _Asked:
    user: UUID
    capture: Capture
    beside: Beside
    assistant: str
    # How to work with you, for its prompt
    working: str
    sees: bool

    @property
    def role(self) -> Role:
        return Role.VISION if self.capture.media_type else Role.CLASSIFIER


@agent_job(name="captures.sort_run")
async def sort_capture(held: HeldRun) -> Outcome:
    try:
        return await _sort(held)
    except RunStoppedError, JessIsUpdatingError:
        raise
    except FileNotFoundError:
        failure = _LOST
    except CommandError as error:
        failure = _KNOWN.get(error.code) or Failure(error.code, str(error))
    except Exception:  # noqa: BLE001 - whatever stops it, the capture says so and is tried again
        get_logger().exception("What was added could not be sorted", run=str(held.id))
        failure = _UNEXPECTED
    async with held.record.transaction() as session:
        if (capture := await _mine(session, held)) is not None:
            await cant_sort(session, capture.id, failure)
    return Outcome(result=RunResult.FAILED, output=failure.why)


class _BlindError(CommandError):
    code = _BLIND.code


async def _sort(held: HeldRun) -> Outcome:
    close: set[UUID] = set()
    for attempt in range(_ATTEMPTS):
        async with held.record.transaction() as session:
            asked = await _ask(session, held, close)
        if asked is None:
            break
        readings, unsorted = await _read(held, asked)
        command = _command(asked.capture, readings, unsorted=unsorted)
        async with held.work(frozenset({command.command})).transaction() as session:
            await lock_sorting(session)
            if await _mine(session, held) is None:
                break
            if attempt + 1 < _ATTEMPTS:
                stale, unseen = await _is_stale(session, asked, readings)
                if stale:
                    close |= unseen
                    continue
            done = await execute(session, command, actor=Actor.JESS)
        return Outcome(result=RunResult.DELIVER, output=done.summary or "Nothing in it")
    return Outcome(result=RunResult.SILENT, output="It isn't to sort any more")


async def _mine(session: AsyncSession, held: HeldRun) -> Capture | None:
    """The capture this run sorts, unless it is gone, sorted, or another run took it over."""
    query = select(Capture).where(Capture.run_id == held.id, Capture.state == CaptureState.TO_SORT)
    return (await session.execute(query)).scalar_one_or_none()


async def _ask(session: AsyncSession, held: HeldRun, close: Collection[UUID]) -> _Asked | None:
    from jess.tools.loaded import CORE_LOADED, Loaded, record_sources  # noqa: PLC0415 - tools use the commands

    if (capture := await _mine(session, held)) is None:
        return None
    beside = await known_for(session, capture, close)
    core, loaded = await core_facts(session), Loaded(items=set(beside.shown), untrusted=capture.outside)
    loaded.pages |= CORE_LOADED if core else {}
    await record_sources(session, held.id, loaded)
    model = await model_for(session, Role.VISION)
    sees = (await session.execute(select(ModelPrice.sees).where(ModelPrice.model == model))).scalar_one_or_none()
    name = await assistant_name(session, get_settings().data.root)
    space_id = capture.space_id or await item_space(session, capture.item_id or capture.project_id)
    told = (await how_to_work(session, space_id), core)
    working = "\n\n".join(each for each in told if each)
    return _Asked(await require_user(session), capture, beside, name, working, sees=sees is not False)


async def _read(held: HeldRun, asked: _Asked) -> tuple[list[Reading], bool]:
    """The readings, and whether they are only your words, kept because the model's answer didn't hold twice."""
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.ai.failures import InvalidOutputError  # noqa: PLC0415

    capture, known = asked.capture, asked.beside.known
    if capture.media_type and not asked.sees:
        raise _BlindError(_BLIND.why)
    instructions = prompt("sort", asked.assistant)
    if capture.outside:
        instructions += "\n\n" + prompt("sort-outside", asked.assistant)
    if asked.working:
        instructions += f"\n\n{asked.working}"
    purpose = Purpose(
        asked.role, space_id=capture.space_id, project_id=capture.project_id, item_id=capture.item_id, run_id=held.id
    )
    model = await ModelCalls(held.record.database, held.client).model(asked.user, purpose)

    try:
        if capture.outside:
            found = await _read_outside(held, model, instructions, asked)
        else:
            found = await read_yours(model, instructions, known, capture.text or "")
    except InvalidOutputError:
        if capture.text is None:
            raise
        return [as_it_is(capture.text)], True
    readings = [resolved(each, known) for each in found.things]
    if not capture.outside and all(each.what is What.NOTHING for each in readings):
        # What you added yourself never just goes
        return [as_it_is(capture.text or "")], True
    return readings, False


async def read_yours(model: Model, instructions: str, known: Known, words: str) -> Found:
    """What is in your own words. `InvalidOutputError`: the model's answer didn't hold, twice."""
    from jess.agents.structured import structured  # noqa: PLC0415 - `jess.ai` and the agents use the commands

    def wrong(answer: Found) -> str | None:
        return problem(answer, known, whole=True)

    return await structured(model, instructions, [known.told(), f"Their words:\n{words}"], Found, wrong)


async def _read_outside(held: HeldRun, model: Model, instructions: str, asked: _Asked) -> Found:
    """By the reader: the words are checked first, and marked, as are the titles beside them that came from outside."""
    from pydantic_ai.messages import BinaryContent  # noqa: PLC0415 - `jess.ai` and the agents use the commands

    from jess.outside.gate import Gate  # noqa: PLC0415
    from jess.outside.reader import Material, read_outside  # noqa: PLC0415

    capture, known = asked.capture, asked.beside.known
    found_in = FoundIn(place="capture", id=capture.id, name=capture.source)
    if capture.media_type:
        picture = await asyncio.to_thread(CaptureFiles.configured().path(capture.id).read_bytes)
        shown = BinaryContent(picture, media_type=capture.media_type)
        material = Material(found_in, "The picture they added", shown)
    else:
        material = Material(found_in, "What they shared", capture.text or "")
    told = (*known.projects.values(), *known.items.values(), *known.labels.values())
    titles = {each.id: each.name for each in told if each.outside}
    beside = known.told(await Gate(held).titles(titles))

    def wrong(answer: Found) -> str | None:
        return problem(answer, known, whole=False)

    return await read_outside(held, model, instructions, material, Found, beside=beside, problem=wrong)


def _command(capture: Capture, readings: list[Reading], *, unsorted: bool) -> SortCapture | ProposeThings:
    if not capture.outside:
        return SortCapture(capture_id=capture.id, readings=tuple(readings), unsorted=unsorted)
    yours = tuple(each.never_jess() for each in readings)
    return ProposeThings(capture_id=capture.id, readings=yours)


async def _is_stale(session: AsyncSession, asked: _Asked, readings: list[Reading]) -> tuple[bool, set[UUID]]:
    """
    Whether something it may be was added, or what it is was finished, while the model read.

    With all that comes close and it wasn't shown, for when it reads again. An old one alone is no reason to.
    """
    capture, beside = asked.capture, asked.beside
    items = await open_items(session, without=() if capture.item_id is None else (capture.item_id,))
    there = {each.id for each in items}
    hidden = [each for each in items if each.id not in beside.shown and (capture.outside or not each.tainted)]
    found = [each for each in readings if each.what is not What.NOTHING]
    unseen = {close.id for each in found if each.same_as is None for close in maybe_same(each.title, hidden)}
    finished = any(each.same_as is not None and each.same_as not in there for each in found)
    return finished or not unseen <= beside.there, unseen
