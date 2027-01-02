"""What the run of a part reads beside it (tech §4.8): the page on the whole import, your answers so far, what you have."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import Text, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.interpreting import Known, Named
from jess.commands.captures.knowing import refs
from jess.commands.captures.matching import OpenItem
from jess.commands.decisions.beside import FoundIn
from jess.commands.going_through.knowing import Beside, known_beside
from jess.commands.importing.becoming import BECOMES, CoreBecomes, KeptOption, Outcome, RuleBecomes, TaskBecomes
from jess.commands.importing.looking import clear_words
from jess.commands.importing.moving import parts_of
from jess.commands.importing.proposing import questions_of, things_of
from jess.commands.importing.work import ReminderBecomes
from jess.commands.injection.checked import Verdict
from jess.db.import_models import ImportPiece, ImportRow
from jess.db.models import Change, Item

if TYPE_CHECKING:
    # `jess.ai` and the agents use the commands
    from jess.outside.gate import Gate

_TITLES = 10


@dataclass(frozen=True)
class Came:
    """A task that came from one of these pieces in an earlier import."""

    item: OpenItem
    status: str
    changed_in_jess: bool
    # You had it before: the import only added to it
    yours: bool


async def came_from(session: AsyncSession, pieces: Sequence[ImportPiece]) -> dict[UUID, Came]:
    """By item: those made of an earlier version of a piece, whatever became of them since."""
    earlier = select(ImportPiece.id, ImportPiece.earlier_id).where(ImportPiece.id.in_([each.id for each in pieces]))
    chain = earlier.cte("chain", recursive=True)
    before = select(ImportPiece.id, ImportPiece.earlier_id).join(chain, ImportPiece.id == chain.c.earlier_id)
    chain = chain.union_all(before)
    became = {
        UUID(each.became_ref): each.became_version for each in pieces if each.became_kind == "item" and each.became_ref
    }
    query = select(Item).where(Item.origin_ref.in_(select(chain.c.id)) | Item.id.in_(became))
    items = {each.id: each for each in (await session.execute(query)).scalars()}
    changes = (
        select(Change.row_id, func.min(cast(Change.change_set_id, Text)), func.max(cast(Change.change_set_id, Text)))
        .add_columns(func.max(cast(Change.id, Text)))
        .where(Change.table_name == Item.__tablename__, Change.row_id.in_(items))
        .group_by(Change.row_id)
    )
    found = {}
    for item_id, first, last, version in (await session.execute(changes)).all():
        item = items[item_id]
        changed = version != became[item_id] if item_id in became else first != last
        kept = OpenItem(item.id, item.title, item.preset, item.parent_id, item.space_id, tainted=True)
        found[item_id] = Came(kept, item.status, changed, yours=not item.tainted)
    return found


async def of_table(session: AsyncSession, row: ImportPiece) -> set[UUID]:
    """What the other rows of its table became: two rows are two things, however close their titles."""
    same = (ImportPiece.import_id == row.import_id, ImportPiece.file == row.file)
    pieces = select(ImportPiece.id).where(*same, ImportPiece.table_name.is_not_distinct_from(row.table_name))
    query = select(Item.id).where(Item.origin_ref.in_(pieces), ImportPiece.row_number.is_not(None))
    return set((await session.execute(query.join(ImportPiece, ImportPiece.id == Item.origin_ref))).scalars())


async def answers_so_far(session: AsyncSession, row: ImportRow) -> list[str]:
    """Of each part you answered: your answers to its questions, and what you kept and left out of it."""
    said = []
    for part in await parts_of(session, row.id):
        if part.answer is None:
            continue
        lines = [f'"{part.title}", {part.kind}: you {part.answer} it.']
        for question in await questions_of(session, part.id):
            if question.answer is not None:
                option = KeptOption.model_validate(question.options[question.answer])
                lines.append(f"- {question.title} {option.label}")
        things = [each for each in await things_of(session, part.id) if each.outcome != Outcome.LEFT_OUT]
        kept = [each for each in things if each.outcome == Outcome.PROPOSED]
        skipped = [_title(each.becomes) for each in things if each.outcome == Outcome.SKIPPED]
        lines.append(f"- Kept {len(kept)} of {len(things)}")
        if kept and skipped:
            lines.append(f"- Left out: {'; '.join(skipped[:_TITLES])}")
        said.append("\n".join(lines))
    return said


def _title(becomes: object) -> str:
    read = BECOMES.validate_python(becomes)
    if isinstance(read, TaskBecomes | ReminderBecomes):
        return read.title
    return read.line if isinstance(read, RuleBecomes | CoreBecomes) else read.name


async def beside(gate: Gate, row: ImportRow, now: str) -> str:
    """The page and your answers, checked and marked: they name things in someone else's words."""
    async with gate.held.record.transaction() as session:
        answers = await answers_so_far(session, row)
    parts = [each for each in (row.page or "", *answers) if each]
    known = await clear_words(gate, FoundIn(place="import", id=row.id, name=row.source), parts)
    shown = {each: gate.say(each, known[each]) for each in parts if known[each] is Verdict.CLEAR}
    page = shown.get(row.page or "", "Nothing more is known of it.")
    said = [shown[each] for each in answers if each in shown]
    return "\n\n".join(
        [now, f"# The whole import\n\n{page}", "# What they answered so far", *(said or ["Nothing yet."])]
    )


async def known_tasks(session: AsyncSession, text: str, came: Collection[Came]) -> Beside:
    """What is near in what you have, with those that came from these pieces before, done or not."""
    found = await known_beside(session, text)
    before = [Named(each.item.id, " ".join(each.item.title.split()), outside=True) for each in came]
    ids = {each.id for each in before}
    items = [*before, *(each for each in found.known.items.values() if each.id not in ids)]
    return Beside(Known(projects=found.known.projects, items=refs("I", items)), {}, found.project_of)
