"""What a replan tells you (features §7): what moved, what is new, what you had changed in Google and what didn't fit."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.calendars import journal
from jess.commands.planning.following import COMMAND as FOLLOW
from jess.commands.planning.gathering import Gathered
from jess.commands.planning.result import (
    ChangedInGoogle,
    DayOverLimit,
    DidNotFit,
    OfferedException,
    PinnedOnSomething,
    PlannedBlock,
    PlanResult,
    RelaxedRule,
    RemovedBlock,
    WayOutKind,
    WentOver,
    When,
)
from jess.commands.planning.writing import Changes, times
from jess.db.calendar_write_models import CalendarWrite
from jess.db.item_models import Item
from jess.db.models import ChangeSet
from jess.db.planning_models import PlanRun
from jess.providers.writing import EventContent
from jess.solver import Plan
from jess.solver.types import Block, NotPlaced, OverLimit, WhyNot


def result_of(
    gathered: Gathered,
    plan: Plan,
    changes: Changes,
    in_google: tuple[ChangedInGoogle, ...],
    at_risk: tuple[UUID, ...],
) -> PlanResult:
    titles, origins, now = gathered.titles, gathered.origins, gathered.week.now

    def planned(block_id: UUID, block: Block, was: When | None) -> PlannedBlock:
        there = {"item_id": block.task_id, "title": titles[block.task_id], "why": block.why, "late": block.late}
        return PlannedBlock(block_id=block_id, now=_when(block.starts_at, block.ends_at), was=was, **there)

    return PlanResult(
        period=_when(gathered.week.period.starts_at, gathered.week.period.ends_at),
        moved=tuple(planned(old.id, new, _when(old.starts_at, old.ends_at)) for old, _, new in changes.moved),
        added=tuple(planned(to.block_id, new, None) for to, new in changes.added),
        removed=tuple(
            RemovedBlock(item_id=old.item_id, title=titles[old.item_id], was=_when(old.starts_at, old.ends_at))
            for old in changes.removed
        ),
        changed_in_google=in_google,
        did_not_fit=tuple(_did_not_fit(gathered, each) for each in plan.not_placed),
        relaxed=tuple(
            RelaxedRule(
                rule_id=origins[each.rule_id],
                item_ids=tuple(sorted(each.task_ids)),
                starts_at=each.starts_at,
                ends_at=each.ends_at,
            )
            for each in plan.relaxed
            # A day over what you usually get done breaks no rule of yours
            if each.ends_at > now and each.rule_id in origins
        ),
        over_limit=tuple(day_over_limit(gathered, each) for each in plan.over_limit),
        collisions=tuple(
            PinnedOnSomething(
                item_id=each.task_id, title=titles[each.task_id], starts_at=each.starts_at, ends_at=each.ends_at
            )
            for each in dict.fromkeys(collision.pinned for collision in plan.collisions)
            if each.ends_at > now
        ),
        due_at_risk=at_risk,
    )


def _when(starts_at: datetime | None, ends_at: datetime | None) -> When:
    return When.model_validate(dict(times(starts_at, ends_at)))


def day_over_limit(gathered: Gathered, over: OverLimit) -> DayOverLimit:
    tasks = sorted((gathered.wanted[each] for each in over.task_ids), key=lambda each: (each.due or date.max, each.id))
    left = {each.id: each.minutes for each in gathered.week.tasks}
    return DayOverLimit(
        day=over.starts_at.astimezone(gathered.horizon.zone).date(),
        rule_id=gathered.origins[over.rule_id],
        minutes=over.minutes,
        tasks=over.tasks,
        because=tuple(
            WentOver(item_id=each.id, title=each.title, due=each.due, minutes=left.get(each.id)) for each in tasks
        ),
    )


def _did_not_fit(gathered: Gathered, out: NotPlaced) -> DidNotFit:
    wanted = gathered.wanted[out.task_id]
    if out.why is WhyNot.NO_LENGTH:
        ways = [WayOutKind.GIVE_LENGTH]
    elif out.way_out is not None:
        ways = [WayOutKind.ALLOW_EXCEPTION, WayOutKind.NEXT_WEEK]
    else:
        ways = [WayOutKind.NEXT_WEEK]
    # Dropping something with tasks under it drops them too: not a way out of a full week
    ways += [] if wanted.has_tasks else [WayOutKind.DROP]
    exception = None
    if out.way_out is not None:
        rule_id = gathered.origins[out.way_out.rule_id]
        exception = OfferedException(rule_id=rule_id, starts_at=out.way_out.starts_at)
    rules = tuple(dict.fromkeys(gathered.origins[each] for each in out.rules if each in gathered.origins))
    return DidNotFit(
        item_id=wanted.id,
        title=wanted.title,
        due=wanted.due,
        plan_from=wanted.plan_from,
        minutes=out.minutes,
        # The most you allowed in a day of time off is no rule in the list of yours
        why=WhyNot.FULL if out.why is WhyNot.RULES and not rules else out.why,
        waits_for=tuple(sorted(out.waits_for)),
        rules=rules,
        unmet=gathered.unmet.get(wanted.id) if out.why is WhyNot.NOT_ALLOWED else None,
        ways_out=tuple(ways),
        exception=exception,
    )


async def changed_in_google(session: AsyncSession) -> tuple[ChangedInGoogle, ...]:
    """The blocks you moved or deleted there since the last replan: a sync in between may have found them already."""
    undone = aliased(ChangeSet)
    last = select(PlanRun.finished_at).where(PlanRun.kind == "replan", PlanRun.status == "planned")
    since = (await session.execute(last.order_by(PlanRun.finished_at.desc()).limit(1))).scalar_one_or_none()
    query = (
        select(CalendarWrite)
        .join(ChangeSet, ChangeSet.id == CalendarWrite.change_set_id)
        .where(ChangeSet.command == FOLLOW, ChangeSet.undoes.is_(None), ~exists().where(undone.undoes == ChangeSet.id))
        .order_by(CalendarWrite.id)
    )
    if since is not None:
        query = query.where(ChangeSet.created_at > since)
    found: dict[str, tuple[EventContent | None, EventContent | None]] = {}
    for row in (await session.execute(query)).scalars():
        write = journal.noted(row)
        first, _ = found.get(row.event_id, (write.before, None))
        found[row.event_id] = (first, write.after)
    changed = [(was, now, was.item_id) for was, now in found.values() if was is not None and was.item_id is not None]
    named = select(Item.id, Item.title).where(Item.id.in_([item_id for *_, item_id in changed]))
    titles = {row.id: row.title for row in await session.execute(named)}
    return tuple(
        ChangedInGoogle(item_id=item_id, title=titles[item_id], was=_at(was), now=_at(now), deleted=now is None)
        for was, now, item_id in changed
        if item_id in titles and _at(was) != _at(now)
    )


def _at(content: EventContent | None) -> When | None:
    if content is None or content.starts_at is None or content.ends_at is None:
        return None
    return When(starts_at=content.starts_at, ends_at=content.ends_at)
