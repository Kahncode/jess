"""Which tasks of a part you have already (features §4b): by where they came from, then by title, then by the thing."""

from collections.abc import Sequence
from itertools import batched
from uuid import UUID

from jess.commands.captures.matching import OpenItem, alike, maybe_same, open_items
from jess.commands.costs.ledger import Purpose
from jess.commands.importing.becoming import (
    MOST_QUESTIONS,
    ChangeThings,
    KeptOption,
    NewQuestion,
    NewThing,
    Outcome,
    TaskBecomes,
    left_out,
)
from jess.commands.importing.reading import Came, of_table
from jess.commands.importing.said import SameSaid, pairs_problem
from jess.commands.items.common import OPEN_STATUSES, Preset
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun
from jess.commands.wording import key_of
from jess.db.import_models import ImportPiece
from jess.outside.gate import Gate
from jess.outside.markers import marked

_EXACT, _TITLE, _PAIRS = 2.0, 60, 100
_HAVE, _WHY = "You have this one already", 450
_ADDS = "I only add what it lacks"


def settled(things: Sequence[NewThing], pieces: Sequence[ImportPiece], came: dict[UUID, Came]) -> list[NewThing]:
    """
    Those that came over in an earlier import: brought up to date, or left as you made them in Jess since.

    One you finished in Jess isn't added again.
    """
    of_piece = {each.id: UUID(each.became_ref) for each in pieces if each.became_kind == "item" and each.became_ref}
    found = []
    for thing in things:
        if not isinstance(becomes := thing.becomes, TaskBecomes):
            found.append(thing)
            continue
        if thing.outcome == Outcome.LEFT_OUT:
            # One that came over already isn't there to take back: it would be made twice
            found.append(left_out(thing.piece_ids, thing.why) if thing.piece_ids[0] in of_piece else thing)
            continue
        item_id = becomes.same_as
        if item_id is None and (of_row := of_piece.get(thing.piece_ids[0])) in came and _is_row(thing, pieces):
            item_id = of_row
        if item_id is None or (before := came.get(item_id)) is None:
            found.append(thing if item_id is None else _same(thing, item_id, thing.why))
        elif before.status not in OPEN_STATUSES:
            found.append(left_out(thing.piece_ids, "You finished this in Jess, or dropped it"))
        elif before.yours:
            found.append(_same(thing, item_id, thing.why))
        else:
            update = {"same_as": item_id, "update": True, "changed_in_jess": before.changed_in_jess}
            given: dict[str, object] = {"becomes": becomes.model_copy(update=update)}
            if before.changed_in_jess:
                given |= {"outcome": Outcome.SKIPPED, "why": "You changed this in Jess, and it changed there too"}
            found.append(thing.model_copy(update=given))
    return found


def _is_row(thing: NewThing, pieces: Sequence[ImportPiece]) -> bool:
    """One row is one task; a file may hold several, and the model says which one it is."""
    return any(each.id == thing.piece_ids[0] and each.row_number is not None for each in pieces)


async def with_same(
    held: HeldRun, gate: Gate, name: str, things: list[NewThing], row: ImportPiece
) -> tuple[list[NewThing], list[NewQuestion]]:
    """`row`: one of the table. Titles that are the same, by code; one call says of those that are only close. What it can't tell, you are asked."""
    async with held.record.transaction() as session:
        items = await open_items(session, without=await of_table(session, row))
    projects = {each.id: key_of(each.title) for each in items if each.preset == Preset.PROJECT}
    tasks = [each for each in items if each.preset != Preset.PROJECT]
    close: list[tuple[int, OpenItem]] = []
    for at, thing in enumerate(things):
        task = None if thing.outcome == Outcome.LEFT_OUT else thing.becomes
        if not isinstance(task, TaskBecomes) or task.same_as is not None:
            continue
        maybe = maybe_same(task.title, tasks)
        if (exact := next((each for each in maybe if _is_exact(task, each, projects)), None)) is not None:
            things[at] = _same(thing, exact.id, _HAVE)
        elif maybe:
            close.append((at, maybe[0]))
    if not close:
        return things, []
    answers, questions = list[bool | None](), list[NewQuestion]()
    for some in batched(close, _PAIRS, strict=False):
        said = await _told_apart(held, gate, name, things, some)
        answers += [said[number] for number in range(len(some))]
    for (at, item), same in zip(close, answers, strict=True):
        if same is False:
            things[at] = _another(things[at], things[at].why)
        elif same is None and len(questions) == MOST_QUESTIONS:
            # Never guessed: you can skip it, and nothing of yours is touched
            why = f'{things[at].why}. It may be your task "{_short(item.title)}": skip it if it is'
            things[at] = _another(things[at], why)
        else:
            things[at] = _same(things[at], item.id, _HAVE)
            questions += [_question(at, things[at], item)] if same is None else []
    return things, questions


def _is_exact(task: TaskBecomes, item: OpenItem, projects: dict[UUID, str]) -> bool:
    """The same title, and no other project."""
    above = projects.get(item.parent_id) if item.parent_id else None
    here = task.project is None or above is None or above == key_of(task.project)
    return here and alike(task.title, item.title) == _EXACT


def _same(thing: NewThing, item_id: UUID, why: str) -> NewThing:
    assert isinstance(thing.becomes, TaskBecomes)  # noqa: S101 - for the type
    becomes = thing.becomes.model_copy(update={"same_as": item_id})
    return thing.model_copy(update={"becomes": becomes, "why": f"{why.rstrip('.')[:_WHY]}. {_ADDS}"})


def _another(thing: NewThing, why: str) -> NewThing:
    assert isinstance(thing.becomes, TaskBecomes)  # noqa: S101 - for the type
    becomes = thing.becomes.model_copy(update={"another": True})
    return thing.model_copy(update={"becomes": becomes, "why": why})


def _question(at: int, thing: NewThing, item: OpenItem) -> NewQuestion:
    assert isinstance(thing.becomes, TaskBecomes)  # noqa: S101 - for the type
    title = f'Is "{_short(thing.becomes.title)}" your task "{_short(item.title)}"?'[:120]
    another = KeptOption(label="No, add it", changes=(ChangeThings(things=(at,), another=True),))
    return NewQuestion(title=title, options=(KeptOption(label="Yes, the same"), another))


def _short(title: str) -> str:
    title = " ".join(title.split())
    return title if len(title) <= _TITLE // 2 + 10 else f"{title[: _TITLE // 2 + 9].rstrip()}…"


async def _told_apart(
    held: HeldRun, gate: Gate, name: str, things: Sequence[NewThing], close: Sequence[tuple[int, OpenItem]]
) -> dict[int, bool | None]:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415

    shown = await gate.titles({item.id: item.title for _, item in close})
    lines = []
    for number, (at, item) in enumerate(close):
        task = things[at].becomes
        assert isinstance(task, TaskBecomes)  # noqa: S101 - for the type
        lines.append(f"{number}. Theirs: {marked(task.title, held.mark)}\n   Yours: {shown[item.id]}")
    user_id = held.record.user_id
    assert user_id is not None  # noqa: S101 - a run is someone's
    model = await ModelCalls(held.record.database, held.client).model(user_id, Purpose(Role.CLASSIFIER, run_id=held.id))
    said = await structured(
        model, prompt("import-same", name), "\n".join(lines), SameSaid, lambda each: pairs_problem(each, len(close))
    )
    return {each.number: each.same for each in said.pairs}
