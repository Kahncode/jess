"""
Automations (features §9): everything Jess does by itself, in one list, each in one group.

Routines (registered in code, on or not yet), conditions, follow-ups and the reminders you set, each with its kind, its
space, its next time and its last result, and for a routine its last runs. Your own repeating tasks aren't here: they
are in your lists. A reminder on a follow-up is the follow-up itself, listed once.

Each one is in the first of these groups that fits it: running now; paused (by itself, its space, "Pause Jess
here" on its task, or your time off); failed (its last run failed, or was blocked); not on yet; today or later, by its next time; and
when something happens, with no time. The list is in the groups' order, then by next time.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.words import WaitsFor, waiting
from jess.commands.costs.views import routine_costs
from jess.commands.items.common import Preset, Status
from jess.commands.library.used_by import Used, used_by_routines
from jess.commands.mail_follow_ups.views import list_followed
from jess.commands.money import Dollars
from jess.commands.pauses import PauseView
from jess.commands.repairs.of_routines import RepairView, repairs_of_routines
from jess.commands.routines.rows import list_routines
from jess.commands.routines.saying import what_starts_it
from jess.commands.runs.holds import Holds, Pause, pause_of, routine_holds
from jess.commands.runs.read import RunView, last_runs
from jess.commands.runs.registry import RunResult, every_routine
from jess.commands.runs.routines import label
from jess.commands.secrets.accounts import account_label
from jess.commands.series import clock
from jess.commands.zones import zone_or_utc
from jess.db.connection_models import Connection
from jess.db.models import Item, Space
from jess.db.reminder_models import Condition, Reminder
from jess.db.time_models import Routine as RoutineRow
from jess.db.time_models import Wake
from jess.providers.problems import Problem
from shared.sign_in_contract import Provider, connection_name

_CLOSED = (Status.DONE.value, Status.DROPPED.value)


class Kind(StrEnum):
    ROUTINE = "routine"
    CONDITION = "condition"
    FOLLOW_UP = "follow_up"
    REMINDER = "reminder"


class Group(StrEnum):
    """The groups, in the order the list shows them."""

    RUNNING_NOW = "running_now"
    FAILED = "failed"
    TODAY = "today"
    LATER = "later"
    WHEN_SOMETHING_HAPPENS = "when_something_happens"
    NOT_ON_YET = "not_on_yet"
    PAUSED = "paused"


_ORDER = {group: index for index, group in enumerate(Group)}
type LastResult = RunResult | Literal["interrupted", "skipped", "blocked", "missed", "stopped"]


class BrokenAccount(BaseModel):
    """The account a routine needs, and why it can't be read: signing in again is what lets the routine run."""

    id: UUID
    name: str
    problem: Problem


class AutomationView(BaseModel):
    kind: Kind
    group: Group
    # In plain words: "The invoice check", or the task of a follow-up or a reminder
    name: str
    # What each command takes: a routine's name; a condition's or a follow-up's condition; a reminder
    routine: str | None = None
    condition_id: UUID | None = None
    reminder_id: UUID | None = None
    # A thread Jess follows by itself, or what a task waits on: stopped by its label, its task or its space
    follow_id: UUID | None = None
    item_id: UUID | None = None
    # None: every space
    space_id: UUID | None = None
    # When it runs, is checked by, or comes next; None while running, paused until resumed, or with no time
    next_at: datetime | None = None
    # How its last run ended, for a routine
    last_result: LastResult | None = None
    paused: PauseView | None = None
    # What a condition, or what is on one, waits for; None once it fired
    waits: WaitsFor | None = None
    # What it failed or was blocked for, when that is an account
    account: BrokenAccount | None = None
    # What a routine cost this month; only a routine is charged by its name
    cost: Dollars = Decimal(0)
    # What starts a routine that no time does, in words: "A meeting with Northwind ends"
    starts_on: str | None = None
    # A routine's last runs, the latest first
    runs: list[RunView] = []
    # The scripts that broke in it, the latest first
    repairs: list[RepairView] = []
    # The scripts and the skills in use that its parts name or its runs used
    uses: list[Used] = []


def _by_time(next_at: datetime | None, today_ends: datetime, *, timeless: Group) -> Group:
    if next_at is None:
        return timeless
    return Group.TODAY if next_at < today_ends else Group.LATER


def _paused(now: datetime, own: Pause, space: Pause, off: Pause | None = None) -> PauseView | None:
    if own.covers(now):
        return PauseView(until=own.until, by="itself")
    if space.covers(now):
        return PauseView(until=space.until, by="space")
    return None if off is None else PauseView(until=off.until, by="time_off")


def _last_result(runs: list[RunView]) -> LastResult | None:
    ended = next((run for run in runs if run.status != "running"), None)
    if ended is None or ended.status == "running":
        return None
    return ended.result if ended.status == "finished" else ended.status


def _routine_group(view: AutomationView, *, on: bool, today_ends: datetime) -> Group:
    if any(run.status == "running" for run in view.runs):
        return Group.RUNNING_NOW
    if view.paused is not None:
        return Group.PAUSED
    if view.last_result in {RunResult.FAILED, "blocked"}:
        return Group.FAILED
    if not on:
        return Group.NOT_ON_YET
    timeless = Group.WHEN_SOMETHING_HAPPENS if view.starts_on else Group.LATER
    return _by_time(view.next_at, today_ends, timeless=timeless)


async def _broken_accounts(session: AsyncSession) -> dict[str, BrokenAccount]:
    """The accounts that can't be read, by their name in the vault, which is how a routine needs one."""
    query = select(Connection).where(Connection.account_id.is_not(None), Connection.problem.is_not(None))
    return {
        connection_name(Provider(row.provider), row.id): BrokenAccount(
            id=row.id, name=account_label(row.provider, row.kind), problem=Problem(row.problem)
        )
        for row in (await session.execute(query.execution_options(populate_existing=True))).scalars()
    }


async def _routines(session: AsyncSession, now: datetime, today_ends: datetime) -> list[AutomationView]:
    query = select(RoutineRow.id, RoutineRow.name, RoutineRow.space_id, Wake.due_at, Wake.run_id)
    rows = {row.name: row for row in (await session.execute(query.outerjoin(Wake, Wake.routine_id == RoutineRow.id)))}
    holds, runs, broken = await routine_holds(session), await last_runs(session), await _broken_accounts(session)
    costs, uses = await routine_costs(session), await used_by_routines(session)
    repairs = await repairs_of_routines(session)
    made, views = {each.runs_as: each for each in await list_routines(session)}, []
    for name, routine in sorted((await every_routine(session)).items()):
        row, its_runs = rows.get(name), runs.get(name, [])
        view = AutomationView(
            kind=Kind.ROUTINE,
            group=Group.LATER,
            # A check-in by its title, as you named it
            name=routine.check_in or await label(session, name),
            routine=name,
            runs=its_runs,
            uses=uses.get(name, []),
            repairs=repairs.get(name, []),
        )
        view.last_result, view.cost = _last_result(its_runs), costs.get(name, Decimal(0))
        if name in made:
            view.starts_on = await what_starts_it(session, made[name])
        if row is not None:
            held = holds.get(row.id, Holds())
            view.space_id, view.paused = row.space_id, _paused(now, held.own, held.space, held.off_at(now))
            if row.due_at is not None and row.run_id is None:
                view.next_at = held.next_shown(routine, row.due_at)
        view.group = _routine_group(view, on=row is not None, today_ends=today_ends)
        if view.group is Group.FAILED:
            needed = (broken.get(need.connection or "") for need in routine.needs)
            view.account = next((account for account in needed if account), None)
        views.append(view)
    return views


async def _conditions(session: AsyncSession, now: datetime, today_ends: datetime) -> list[AutomationView]:
    """The conditions not fired yet, and the follow-ups on them; those of reminders are the reminders'."""
    query = (
        select(Condition, Reminder.id, Item.id, Item.title, Item.space_id, Space.paused, Space.paused_until)
        .outerjoin(Reminder, Reminder.condition_id == Condition.id)
        .outerjoin(Item, Item.id == Reminder.item_id)
        .outerjoin(Space, Space.id == Item.space_id)
        .where(Condition.fired_at.is_(None))
        .where((Reminder.id.is_(None)) | ((Item.preset == Preset.FOLLOW_UP.value) & Item.status.not_in(_CLOSED)))
    )
    views = []
    for condition, reminder_id, item_id, title, space_id, space_paused, space_until in await session.execute(query):
        waits = await waiting(session, condition)
        times = [moment for moment in (condition.at, condition.deadline) if moment is not None]
        view = AutomationView(
            kind=Kind.CONDITION if reminder_id is None else Kind.FOLLOW_UP,
            group=Group.LATER,
            name=title or f"When {waits.said}",
            waits=waits,
            condition_id=condition.id,
            reminder_id=reminder_id,
            item_id=item_id,
            space_id=space_id,
            next_at=min(times, default=None),
            paused=_paused(
                now, pause_of(condition.paused, condition.paused_until), pause_of(space_paused, space_until)
            ),
        )
        timeless = Group.WHEN_SOMETHING_HAPPENS
        view.group = Group.PAUSED if view.paused else _by_time(view.next_at, today_ends, timeless=timeless)
        views.append(view)
    return views


async def _reminders(session: AsyncSession, today_ends: datetime) -> list[AutomationView]:
    """The reminders you set, on open tasks, with something to come for; a reminder always comes, a space paused or not."""
    query = (
        select(Reminder.id, Item.id, Item.title, Item.space_id, Item.jess_paused, Wake.due_at, Condition)
        .join(Item, Item.id == Reminder.item_id)
        .outerjoin(Wake, Wake.reminder_id == Reminder.id)
        .outerjoin(Condition, Condition.id == Reminder.condition_id)
        .where(Item.preset != Preset.FOLLOW_UP.value, Item.status.not_in(_CLOSED))
    )
    views = []
    for reminder_id, item_id, title, space_id, jess_paused, due_at, condition in await session.execute(query):
        next_at, waits = due_at, None
        if next_at is None and condition is not None and condition.fired_at is None:
            next_at = condition.deadline  # it comes when the condition does, by its deadline
            waits = await waiting(session, condition)
        if next_at is None and waits is None and not jess_paused:
            continue  # nothing left to come for
        view = AutomationView(
            kind=Kind.REMINDER,
            group=Group.PAUSED,
            name=title,
            reminder_id=reminder_id,
            item_id=item_id,
            space_id=space_id,
            next_at=None if jess_paused else next_at,
            paused=PauseView(until=None, by="item") if jess_paused else None,
            waits=waits,
        )
        if not jess_paused:
            timeless = Group.LATER if waits is None else Group.WHEN_SOMETHING_HAPPENS
            view.group = _by_time(next_at, today_ends, timeless=timeless)
        views.append(view)
    return views


async def _followed(session: AsyncSession, today_ends: datetime) -> list[AutomationView]:
    """The emails someone hasn't answered yet: next, when Jess asks you to send another."""
    views = []
    for each in await list_followed(session):
        view = AutomationView(
            kind=Kind.FOLLOW_UP,
            group=Group.PAUSED,
            name=each.name,
            follow_id=each.id,
            item_id=each.item_id,
            space_id=each.space_id,
            next_at=each.due,
            paused=PauseView(until=None, by="item" if each.item_id else "space") if each.held else None,
            waits=WaitsFor(said=each.said, untrusted=True, unread=False),
        )
        if not each.held:
            view.group = _by_time(each.due, today_ends, timeless=Group.LATER)
        views.append(view)
    return views


async def list_automations(session: AsyncSession) -> list[AutomationView]:
    """Every automation, in its group, the groups in order, then by next time."""
    now = clock.now()
    local = now.astimezone(await zone_or_utc(session))
    today_ends = datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), local.tzinfo)
    views = [
        *await _routines(session, now, today_ends),
        *await _conditions(session, now, today_ends),
        *await _reminders(session, today_ends),
        *await _followed(session, today_ends),
    ]
    latest = datetime.max.replace(tzinfo=now.tzinfo)
    return sorted(views, key=lambda view: (_ORDER[view.group], view.next_at or latest, view.name))
