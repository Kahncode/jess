"""
The run of one part of an import (tech §1.3, §4.8): the reader, tainted, with no tools and no grant.

It is given its part and nothing else of the dump. The rows of a table are read by code, by what was said once of its
columns. What seems to give Jess orders is left out, and has a card of its own. It ends with one command, which proposes.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.agreement.texts import WorkingText, how_to_work, read_text
from jess.commands.captures.interpreting import Known
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.beside import FoundIn
from jess.commands.decisions.views import database_now
from jess.commands.going_through.knowing import about_now
from jess.commands.importing import in_chat
from jess.commands.importing.becoming import NewQuestion, NewThing, PartKind, left_out
from jess.commands.importing.columns import Columns, Row, tasks_of
from jess.commands.importing.dealing import dealt, moved
from jess.commands.importing.failing import failed_with
from jess.commands.importing.looking import clear_words
from jess.commands.importing.matching import settled, with_same
from jess.commands.importing.moving import cant_prepare, held
from jess.commands.importing.proposing import ProposePart, get_part, pieces_of
from jess.commands.importing.reading import Came, beside, came_from, known_tasks
from jess.commands.importing.said import (
    RulesSaid,
    TasksSaid,
    rules_as_things,
    rules_problem,
    tasks_as_things,
    tasks_problem,
)
from jess.commands.imports.content import texts_of
from jess.commands.imports.views import get_import
from jess.commands.injection.checked import Verdict
from jess.commands.layer import Actor, execute
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.agreement_models import WORKING_CAP
from jess.db.fencing import RunStoppedError
from jess.db.import_models import ImportPiece, ImportRow
from jess.db.import_part_models import ImportPart
from jess.db.pause import JessIsUpdatingError
from jess.db.user import require_user
from jess.settings import get_settings

# In characters: one call's, and the longest file gone through
_AT_ONCE, _LONGEST = 40_000, 400_000
# Of a job, a script or a skill, which is never read in parts
_LONGEST_WORK = 100_000
# One whose answer is too long is read again in halves, down to these
_SMALLEST = 2_000
_HELD = "This seems to give me orders, so I took nothing from it. It has a card of its own"
_UNREAD = "I can't read any words in this file"
_TOO_LONG = "This is too long for me to go through"


@dataclass
class _Found:
    things: list[NewThing] = field(default_factory=list)
    questions: list[NewQuestion] = field(default_factory=list)


@dataclass(frozen=True)
class _Part:
    held: HeldRun
    row: ImportRow
    part: ImportPart
    pieces: list[ImportPiece]
    came: dict[UUID, Came]
    now: str
    at: datetime
    name: str
    working: WorkingText
    told: str

    def found_in(self, piece: ImportPiece) -> FoundIn:
        return FoundIn(place="import", id=self.row.id, name=piece.path)


@agent_job(name="imports.part_run")
async def go_through_part(held_run: HeldRun) -> Outcome:
    try:
        return await _go(held_run)
    except RunStoppedError, JessIsUpdatingError:
        raise
    except Exception as error:  # noqa: BLE001 - whatever stops it, the part says so and is tried again
        failure = failed_with(error, held_run.id)
    async with held_run.record.transaction() as session:
        if (part := await _mine(session, held_run)) is not None:
            await held(session, part.import_id)
            await cant_prepare(session, part, failure)
            await in_chat.end(session, held_run.id)
    return Outcome(result=RunResult.FAILED, output=failure.why)


async def _mine(session: AsyncSession, held_run: HeldRun) -> ImportPart | None:
    query = select(ImportPart.id).where(ImportPart.run_id == held_run.id)
    part_id = (await session.execute(query)).scalar_one_or_none()
    return None if part_id is None else await get_part(session, part_id)


async def _go(held_run: HeldRun) -> Outcome:
    async with held_run.record.transaction() as session:
        if (part := await _mine(session, held_run)) is None:
            return Outcome(result=RunResult.SILENT, output="It isn't to go through any more")
        pieces, at = await pieces_of(session, part.id), await database_now(session)
        this = _Part(
            held_run,
            await get_import(session, part.import_id),
            part,
            pieces,
            await came_from(session, pieces),
            await about_now(session, at),
            at,
            await assistant_name(session, get_settings().data.root),
            await read_text(session, None),
            await how_to_work(session, None),
        )
    texts = await texts_of(this.row.id, pieces)
    if part.kind == PartKind.WORK:
        found = await _work(this, texts)
    elif part.columns is not None:
        found = await _rows(this, Columns.model_validate(part.columns), texts)
    else:
        found = await _files(this, texts)
    command = ProposePart(part_id=part.id, run_id=held_run.id, cards=tuple(dealt(found.things, found.questions)))
    async with held_run.work(frozenset({command.command})).transaction() as session:
        await execute(session, command, actor=Actor.JESS)
    return Outcome(result=RunResult.DELIVER, output=f"Things: {len(found.things)}")


async def _work(this: _Part, texts: dict[UUID, str | None]) -> _Found:
    """All in one call: what works together is seen together."""
    from jess.commands.importing.work_run import work_things  # noqa: PLC0415 - tools use the commands

    readable = {each: text for each, text in texts.items() if text and len(text) <= _LONGEST_WORK}
    out = [
        left_out([each.id], _TOO_LONG if texts[each.id] else _UNREAD) for each in this.pieces if each.id not in readable
    ]
    now = (this.now, this.at)
    return _Found([*await work_things(this.held, this.row, this.pieces, readable, now, this.name), *out])


async def _rows(this: _Part, columns: Columns, texts: dict[UUID, str | None]) -> _Found:
    """One call at most, for the titles that are close to those of tasks there are."""
    from jess.outside.gate import Gate  # noqa: PLC0415 - `jess.ai` and the agents use the commands

    gate, clear, out = Gate(this.held), list[Row](), list[NewThing]()
    told = [text for text in texts.values() if text]
    known = await clear_words(gate, this.found_in(this.pieces[0]), told)
    for each in this.pieces:
        if not (text := texts[each.id]):
            out.append(left_out([each.id], _UNREAD))
        elif known[text] is not Verdict.CLEAR:
            out.append(left_out([each.id], _HELD))
        else:
            clear.append(Row(piece_id=each.id, external_id=each.external_id, text=text))
    things = settled(tasks_of(columns, clear), this.pieces, this.came)
    things, questions = await with_same(this.held, gate, this.name, things, this.pieces[0])
    return _Found([*things, *out], questions)


async def _files(this: _Part, texts: dict[UUID, str | None]) -> _Found:
    found, batches, now, size = _Found(), list[list[tuple[UUID, str]]](), list[tuple[UUID, str]](), 0
    for each in this.pieces:
        text = texts[each.id]
        if not text or len(text) > _LONGEST:
            found.things.append(left_out([each.id], _TOO_LONG if text else _UNREAD))
            continue
        for some in _chunks(text):
            if (now and size + len(some) > _AT_ONCE) or any(piece_id == each.id for piece_id, _ in now):
                batches.append(now)
                now, size = [], 0
            now.append((each.id, some))
            size += len(some)
    if now:
        batches.append(now)
    for some in batches:
        await _read_all(this, some, found)
    return _once(found, this)


def _once(found: _Found, this: _Part) -> _Found:
    """A file read in several goes: left out only when nothing came of any."""
    made = {piece_id for each in found.things if each.becomes is not None for piece_id in each.piece_ids}
    seen: set[UUID] = set()
    kept: list[NewThing] = []
    for each in found.things:
        if each.becomes is None and (each.piece_ids[0] in made or each.piece_ids[0] in seen):
            continue
        seen |= set(each.piece_ids)
        kept.append(each)
    # What was made comes first, as the questions count it
    kept.sort(key=lambda each: each.becomes is None)
    return _Found(settled(kept, this.pieces, this.came), found.questions)


def _chunks(text: str) -> list[str]:
    """Cut at the end of a line, where there is one."""
    found = []
    while len(text) > _AT_ONCE:
        at = text.rfind("\n", 1, _AT_ONCE)
        at = at if at > 0 else _AT_ONCE
        found.append(text[:at])
        text = text[at:]
    return [*found, text]


async def _read_all(this: _Part, some: Sequence[tuple[UUID, str]], found: _Found) -> None:
    """In one call, or in several when there is more in them than one answer holds."""
    from jess.ai.failures import AnswerCutError, InvalidOutputError  # noqa: PLC0415 - `jess.ai` uses the commands

    try:
        await _read(this, some, found)
    except AnswerCutError, InvalidOutputError:
        # Too small for its length to be why
        if sum(len(text) for _, text in some) <= _SMALLEST:
            raise
        for half in _halves(some):
            await _read_all(this, half, found)


def _halves(some: Sequence[tuple[UUID, str]]) -> list[Sequence[tuple[UUID, str]]]:
    if len(some) > 1:
        return [some[: len(some) // 2], some[len(some) // 2 :]]
    ((piece_id, text),) = some
    at = text.rfind("\n", 1, len(text) // 2)
    at = at if at > 0 else len(text) // 2
    return [[(piece_id, text[:at])], [(piece_id, text[at:])]]


async def _read(this: _Part, some: Sequence[tuple[UUID, str]], found: _Found) -> None:
    """One call of the reader about these texts."""
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.outside.gate import Gate  # noqa: PLC0415
    from jess.outside.reader import Material, UncheckedError, read_several  # noqa: PLC0415
    from jess.tools.loaded import Loaded, record_sources  # noqa: PLC0415 - tools use the commands

    piece_of, gate = {each.id: each for each in this.pieces}, Gate(this.held)
    materials = [Material(this.found_in(piece_of[piece_id]), piece_of[piece_id].path, text) for piece_id, text in some]
    rules, known, told = this.part.kind == PartKind.RULES, Known(), await beside(gate, this.row, this.now)
    if not rules:
        async with this.held.record.transaction() as session:
            near = await known_tasks(session, "\n".join(text for _, text in some), this.came.values())
            await record_sources(session, this.held.id, Loaded(items=near.items, untrusted=True))
        known, told = near.known, f"{told}\n\n{await near.told(gate)}"
    room = (
        WORKING_CAP
        - len(this.working.together)
        - len(this.working.judging)
        - sum(len(line) + 1 for line in _lines(found.things))
    )
    if rules:
        told += f"\n\nThere is room for {max(room, 0)} more characters on their page."
    async with this.held.record.transaction() as session:
        user_id = await require_user(session)
    model = await ModelCalls(this.held.record.database, this.held.client).model(
        user_id, Purpose(Role.CLASSIFIER, run_id=this.held.id)
    )
    instructions = "\n\n".join(
        each for each in (prompt("import-rules" if rules else "import-tasks", this.name), this.told) if each
    )

    def wrong(said: TasksSaid | RulesSaid, numbers: Collection[int]) -> str | None:
        if isinstance(said, RulesSaid):
            return rules_problem(said, numbers, max(room, 0))
        return tasks_problem(said, numbers, known)

    output: type[TasksSaid | RulesSaid] = RulesSaid if rules else TasksSaid
    said, verdicts = await read_several(this.held, model, instructions, materials, output, beside=told, problem=wrong)
    if Verdict.UNCHECKED in verdicts:
        raise UncheckedError
    held_back = [piece_id for (piece_id, _), each in zip(some, verdicts, strict=True) if each is Verdict.HELD]
    pieces = {number: piece_id for number, (piece_id, _) in enumerate(some)}
    if isinstance(said, RulesSaid):
        found.things += rules_as_things(said, pieces)
    elif said is not None:
        things, questions = tasks_as_things(said, pieces, known)
        # The answers count the tasks from the first of this call
        before = sum(each.becomes is not None for each in found.things)
        found.questions += [moved(each, lambda at: at + before) for each in questions]
        found.things += things
    found.things += [left_out([each], _HELD) for each in held_back]


def _lines(things: Sequence[NewThing]) -> list[str]:
    return [each.becomes.line for each in things if each.becomes is not None and each.becomes.kind == "rule"]
