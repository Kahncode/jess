"""What a chat's turns changed, task by task, and what they ask your yes for: what the app shows beside the chat."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, TypeAdapter
from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.chat.runs_of import of_chat
from jess.commands.changes import RecordedChange, read_changes
from jess.commands.decisions.templates import Template
from jess.commands.decisions.views import DecisionState, DecisionView, read_decision
from jess.db.models import ChangeSet, Decision, Item
from jess.db.planning_models import PlannedBlock
from jess.db.run_models import ToolCall
from jess.db.time_models import Run

# The turns looked at, the last ones, and the tasks shown
_TURNS, _TASKS = 20, 50
# A block's time, or its day alone when it has no hour
type Planned = datetime | date
_PLANNED: TypeAdapter[Planned] = TypeAdapter(datetime | date)


class ChangedTask(BaseModel):
    item_id: UUID
    title: str
    kind: Literal["added", "changed", "moved"]
    # When it was planned before the chat, and after it. None: it had no time
    was: Planned | None
    now: Planned | None


def not_undone() -> Any:  # noqa: ANN401 - a condition
    """The run's change set is there, and you didn't undo it."""
    undo = aliased(ChangeSet)
    return exists().where(ChangeSet.id == Run.change_set_id) & ~exists().where(undo.undoes == Run.change_set_id)


def approvals_of(chat_id: UUID) -> Any:  # noqa: ANN401 - a query
    """The approvals the chat's turns, and the work they handed over, raised, and those asked again since, by the job that found their target changed."""
    raised = select(ToolCall.decision_id).join(Run, Run.id == ToolCall.run_id).where(of_chat(chat_id))
    approve = Decision.payload["template"].astext == Template.APPROVE.value
    again = Decision.action["arguments"]["chat_id"].astext == str(chat_id)
    return select(Decision.id).where(or_(Decision.id.in_(raised), again), approve)


async def read_approvals(session: AsyncSession, chat_id: UUID) -> list[DecisionView]:
    """Also those answered since, which say what you answered."""
    ids = (await session.execute(approvals_of(chat_id).order_by(Decision.id))).scalars().all()
    return [await read_decision(session, each) for each in ids]


async def needs_yes(session: AsyncSession, chat_id: UUID) -> bool:
    waiting = approvals_of(chat_id).where(Decision.state == DecisionState.OPEN)
    views = [await read_decision(session, each) for each in (await session.execute(waiting)).scalars().all()]
    # One past its time reads as expired before the job that closes it ran
    return any(each.state is DecisionState.OPEN for each in views)


async def read_changed(session: AsyncSession, chat_id: UUID) -> list[ChangedTask]:
    """In the order they were first changed. What you undid isn't there."""
    turns = select(Run.change_set_id).where(of_chat(chat_id), not_undone()).order_by(Run.id.desc())
    ids = {each for each in (await session.execute(turns.limit(_TURNS))).scalars() if each is not None}
    recorded = await read_changes(session, sorted(ids))
    changes = [each for turn in sorted(ids) for each in recorded.get(turn, [])]
    blocks = await _by_item(session, [each for each in changes if each.table_name == "blocks"])
    items = {each.row_id: each for each in reversed(changes) if each.table_name == "items"}
    touched = dict.fromkeys([*blocks, *(each.row_id for each in changes if each.table_name == "items")])
    titles = await _titles(session, touched)
    found = []
    for item_id in [each for each in touched if each in titles][:_TASKS]:
        was, now = _times(blocks.get(item_id, []))
        kind = "added" if (first := items.get(item_id)) and first.before is None else "moved" if was != now else None
        if kind is None and first is None:
            continue  # its block was written again where it was
        found.append(ChangedTask(item_id=item_id, title=titles[item_id], kind=kind or "changed", was=was, now=now))
    return found


async def _titles(session: AsyncSession, ids: Iterable[UUID]) -> dict[UUID, str]:
    query = select(Item.id, Item.title).where(Item.id.in_(list(ids)))
    return {row[0]: row[1] for row in (await session.execute(query)).all()}


async def _by_item(session: AsyncSession, changes: list[RecordedChange]) -> dict[UUID, list[RecordedChange]]:
    """A change of a block names its item only when the block was added or removed: the others' are read."""
    query = select(PlannedBlock.id, PlannedBlock.item_id).where(PlannedBlock.id.in_([each.row_id for each in changes]))
    owners = {row[0]: row[1] for row in (await session.execute(query)).all()}
    for each in changes:
        if (named := (each.before or {}).get("item_id") or (each.after or {}).get("item_id")) is not None:
            owners[each.row_id] = UUID(named)
    found: dict[UUID, list[RecordedChange]] = defaultdict(list)
    for each in changes:
        if each.row_id in owners:
            found[owners[each.row_id]].append(each)
    return found


def _times(changes: list[RecordedChange]) -> tuple[Planned | None, Planned | None]:
    """The first of its times before, and after: each block from its first change to its last."""
    first: dict[UUID, Planned | None] = {}
    last: dict[UUID, Planned | None] = {}
    for each in changes:
        first.setdefault(each.row_id, _time(each.before))
        last[each.row_id] = _time(each.after)
    return _earliest(first.values()), _earliest(last.values())


def _time(values: dict[str, Any] | None) -> Planned | None:
    said = (values or {}).get("starts_at") or (values or {}).get("on_date")
    return None if said is None else _PLANNED.validate_python(said)


def _earliest(times: Iterable[Planned | None]) -> Planned | None:
    return min((each for each in times if each is not None), key=lambda each: each.isoformat(), default=None)
