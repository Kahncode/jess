"""
The run that looks at a dump and groups it (tech §1.3, §4.8), once for an import.

An agent, tainted from the start, whose only tools read the dump: no network, no effect and no write. All it does is
answer; code checks that every piece is somewhere, cuts the parts, and says in the chat what was found.
"""

import asyncio
from collections.abc import Callable
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.brain.page import Page
from jess.commands.decisions.views import database_now
from jess.commands.going_through.knowing import about_now
from jess.commands.importing import in_chat
from jess.commands.importing.becoming import GONE_THROUGH, PartKind
from jess.commands.importing.columns import Row, above_each
from jess.commands.importing.failing import failed_with
from jess.commands.importing.grouping import (
    Grouped,
    NewPart,
    columns_said,
    left_out_of,
    parts_of,
    problem,
    table_of,
)
from jess.commands.importing.links import Places, named_in
from jess.commands.importing.looking import to_group, told
from jess.commands.importing.moving import cant_group, held
from jess.commands.importing.notes_files import is_file
from jess.commands.importing.proposing import GroupPieces
from jess.commands.importing.tree import Tree
from jess.commands.imports.content import texts_of
from jess.commands.imports.folder import Dumps
from jess.commands.layer import Actor, execute
from jess.commands.models.roles import Role, model_for
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.parking import Parked
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.fencing import RunStoppedError
from jess.db.import_models import ImportPiece, ImportRow
from jess.db.model_models import ModelPrice
from jess.db.pause import JessIsUpdatingError
from jess.parsing.archives import Sifting
from jess.settings import get_settings

# Of what a run is told beside the part, and how much it writes for what it reads: an estimate, never a limit
_BESIDE_TOKENS, _WRITTEN, _BYTES_A_TOKEN, _TIMES_READ = 4_000, Decimal("0.3"), 3, 2
_CENT = Decimal("0.01")
_WORDS = {
    PartKind.TASKS: ("task part", "task parts"),
    PartKind.RULES: ("part on how to work with you", "parts on how to work with you"),
    PartKind.NOTES: ("part of notes", "parts of notes"),
    PartKind.JOBS: ("part of scheduled jobs", "parts of scheduled jobs"),
    PartKind.SCRIPTS: ("part of scripts", "parts of scripts"),
    PartKind.SKILLS: ("part of skills", "parts of skills"),
}
_TITLES = 20


@agent_job(name="imports.group_run")
async def group_dump(held_run: HeldRun) -> Outcome:
    try:
        return await _group(held_run)
    except RunStoppedError, JessIsUpdatingError:
        raise
    except Exception as error:  # noqa: BLE001 - whatever stops it, the import says so and is tried again
        failure = failed_with(error, held_run.id)
    async with held_run.record.transaction() as session:
        if (row := await _mine(session, held_run)) is not None:
            await held(session, row.id)
            await cant_group(session, row.id, failure)
            await in_chat.end(session, held_run.id)
    return Outcome(result=RunResult.FAILED, output=failure.why)


async def _mine(session: AsyncSession, held_run: HeldRun) -> ImportRow | None:
    query = select(ImportRow).where(ImportRow.go_run_id == held_run.id)
    return (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()


async def _group(held_run: HeldRun) -> Outcome:
    from jess.agents.background import AgentTask, attempt  # noqa: PLC0415 - the agents use the commands
    from jess.agents.prompts import prompt  # noqa: PLC0415
    from jess.outside.gate import Gate  # noqa: PLC0415

    async with held_run.record.transaction() as session:
        if (row := await _mine(session, held_run)) is None:
            return Outcome(result=RunResult.SILENT, output="It isn't to go through any more")
        pieces = await to_group(session, row.id)
        now = await about_now(session, await database_now(session))
        name = await assistant_name(session, get_settings().data.root)
    tree = Tree(pieces)
    shown, columns = await told(Gate(held_run), row, tree)
    task = AgentTask(
        Role.RESEARCH,
        prompt("group-import", name),
        f"{now}\n\n{shown}",
        Grouped,
        lambda _: Outcome(result=RunResult.DELIVER, output="Grouped"),
        problem=lambda said: problem(tree, columns, said),
    )
    said = await attempt(held_run, task)
    # It has no tool that asks
    assert not isinstance(said, Parked)  # noqa: S101 - for the type
    size_of = await asyncio.to_thread(_sizes, row.id, pieces)
    above = await _steps(row.id, tree, said) | await _shown_in(row.id, tree, said, pieces)
    command = GroupPieces(
        import_id=row.id,
        run_id=held_run.id,
        page=said.page,
        parts=tuple(parts_of(tree, said, size_of, above)),
        left_out=tuple(left_out_of(tree, said, above)),
    )
    async with held_run.work(frozenset({command.command})).transaction() as session:
        await execute(session, command, actor=Actor.JESS)
        if row.chat_id is not None and await in_chat.hold(session, row.id) is not None:
            text = await _found(session, command, {each.id: size_of(each) for each in pieces})
            await in_chat.say(session, row.chat_id, held_run.id, text)
    return Outcome(result=RunResult.DELIVER, output=f"Parts: {len(command.parts)}")


async def _steps(import_id: UUID, tree: Tree, said: Grouped) -> dict[UUID, UUID]:
    """The row each step is of, in the tables that have some: they stay in one part."""
    found, explained = dict[UUID, UUID](), columns_said(tree, said)
    async with Sifting() as sifting:
        for table in tree.tables:
            columns = explained.get(table_of(table.pieces[0]))
            if columns is None or columns.step_of is None:
                continue
            texts = await texts_of(import_id, table.pieces, sifting)
            rows = [
                Row(piece_id=each.id, external_id=each.external_id, text=text)
                for each in table.pieces
                if (text := texts[each.id])
            ]
            found |= above_each(columns, rows)
    return found


async def _shown_in(import_id: UUID, tree: Tree, said: Grouped, pieces: list[ImportPiece]) -> dict[UUID, UUID]:
    """The first note that shows each file: it goes where that note does."""
    files = Places.of({each.path: each.id for each in pieces if is_file(each)})
    groups = tree.chosen(*(each.of for each in said.parts), *(each.of for each in said.left_out))
    notes = [
        each
        for part, some in zip(said.parts, groups, strict=False)
        if part.kind is PartKind.NOTES
        for each in some
        if each.row_number is None and not is_file(each)
    ]
    found = dict[UUID, UUID]()
    if not files or not notes:
        return found
    texts = await texts_of(import_id, notes)
    for each in notes:
        for name in named_in(Page.of(texts[each.id] or "")):
            if (file_id := files.find(name, each.path)) is not None:
                found.setdefault(file_id, each.id)
    return found


def _sizes(import_id: UUID, pieces: list[ImportPiece]) -> Callable[[ImportPiece], int]:
    """How long each is, about: a row's share of its table's file."""
    dump = Dumps.configured().of(import_id)
    of_file: dict[int, int] = {}
    count: dict[int, int] = {}
    for each in pieces:
        count[each.file] = count.get(each.file, 0) + 1
    for number in count:
        path = dump.file(number)
        of_file[number] = path.stat().st_size if path.is_file() else 0
    return lambda piece: of_file[piece.file] // count[piece.file]


async def _found(session: AsyncSession, said: GroupPieces, sizes: dict[UUID, int]) -> str:
    """What was found, how many parts, and about what the rest costs (features §4b). In code's words, but the titles."""
    if not said.parts:
        return "I looked at it all and found nothing to bring over. What I left out, and why, is with the import."
    counts = {kind: [each for each in said.parts if each.kind is kind] for kind in PartKind}
    lines = []
    for kind, parts in counts.items():
        if parts:
            titles = ", ".join(dict.fromkeys(each.title for each in parts[:_TITLES]))
            lines.append(f"- {len(parts)} {_WORDS[kind][len(parts) > 1]}: {titles}")
    now = [each for each in said.parts if each.kind in GONE_THROUGH]
    parts = "1 part" if len(said.parts) == 1 else f"{len(said.parts)} parts"
    text = [f"I looked at everything and grouped it in {parts}:", "\n".join(lines)]
    if left := sum(len(pieces) for _, pieces in said.left_out):
        text.append(f"I left out {left} of the things there, each with a reason.")
    if now:
        cost = await _cost(session, now, sizes)
        about = "" if cost is None else f" Going through them costs about {cost}."
        text.append(f"I start now, one part at a time.{about} Each one comes to your Inbox, 3 at most at once.")
    if len(now) < len(said.parts):
        text.append("I can't bring over jobs, scripts and skills yet, so those parts wait.")
    return "\n\n".join(text)


async def _cost(session: AsyncSession, parts: list[NewPart], sizes: dict[UUID, int]) -> str | None:
    query = select(ModelPrice).where(ModelPrice.model == await model_for(session, Role.CLASSIFIER))
    if (price := (await session.execute(query)).scalar_one_or_none()) is None:
        return None
    total = Decimal()
    for each in parts:
        own = Decimal(sum(sizes[piece] for piece in each.piece_ids)) / _BYTES_A_TOKEN
        # Once for orders to Jess, once to go through it. The rows of a table are read by code
        read = own if each.columns is not None else own * _TIMES_READ + _BESIDE_TOKENS
        written = Decimal() if each.columns is not None else own * _WRITTEN
        total += read * price.read_price + written * price.written_price
    return f"{{{{amount:{max(total, _CENT).quantize(_CENT)} USD}}}}"
