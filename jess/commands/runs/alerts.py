"""
After a run from its wake: one alert per problem, and what needs you stays flagged (tech §3.1, failure policy).

- **Failures** are grouped by signature. A failure in a row of one signature is an incident: its second run raises
  one card, "The invoice check failed twice", reminded once a day while it lasts (`runs.remind_failure`). Stop
  reminding me silences it until a run works or fails another way; a run that works, or fails another way, closes it.
  A failure the first retry fixes says nothing. Activity keeps each try.
- **Its card is needed by its next try**, its decide-by: the Inbox lists it by then.
- **Blocked** (a failed preflight) raises one card at once; **needs you** one card per thing needed. Both stay open
  across later quiet runs, until a run delivers or makes progress.
"""

import hashlib
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChoosePayload
from jess.commands.decisions.views import DecisionState, database_now
from jess.commands.layer import Actor, execute, record_failure
from jess.commands.runs.cards import (
    BLOCKED,
    DONE,
    FAILED,
    NEEDS_YOU,
    TRY_NOW,
    CardKind,
    CloseRoutineCards,
    day,
    matter_key,
    payload,
    when,
)
from jess.commands.runs.failing import last_failure, next_try
from jess.commands.runs.policy import Streak, failed_in_a_row
from jess.commands.runs.registry import Failing, RunResult, routine_named
from jess.commands.runs.routines import label
from jess.db.models import Decision
from jess.db.time_models import Run
from jess.jobs import defer_at, job

REMIND_EVERY = timedelta(days=1)
_FAILURE_LENGTH = 2000


async def _latest_card(session: AsyncSession, key: str) -> Decision | None:
    statement = select(Decision).where(Decision.matter_key == key).order_by(Decision.created_at.desc()).limit(1)
    return (await session.execute(statement)).scalar_one_or_none()


async def _close(session: AsyncSession, routine: str, kinds: tuple[CardKind, ...], keep: str | None = None) -> None:
    await execute(session, CloseRoutineCards(routine=routine, kinds=kinds, keep=keep), actor=Actor.JESS)


async def _last_progress(session: AsyncSession, routine: str) -> str:
    """The routine's last run that delivered or made progress: what needs you or blocks it is new since then."""
    results = (RunResult.DELIVER.value, RunResult.PROGRESS.value)
    statement = (
        select(Run.id)
        .where(Run.routine == routine, Run.trigger == "wake", Run.result.in_(results))
        .order_by(Run.started_at.desc(), Run.id.desc())
        .limit(1)
    )
    return str((await session.execute(statement)).scalar() or "never")


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]


async def _flag(session: AsyncSession, kind: CardKind, run: Run, about: str, card: ChoosePayload) -> None:
    """Raise the routine's card of this kind, once per thing it is about since the routine last made progress."""
    material = f"{await _last_progress(session, run.of_routine)}:{_hash(about)}"
    raised = RaiseDecision(kind=kind, matter_key=matter_key(kind, run.of_routine), material=material, payload=card)
    await execute(session, raised, actor=Actor.JESS)


async def _retry_line(session: AsyncSession, due_at: datetime | None) -> str:
    if due_at is None:
        return "It has no next time, so I won't try again."
    return f"I'll try again at {await when(session, due_at)}."


async def after_blocked(session: AsyncSession, run: Run, missing: list[str], due_at: datetime | None) -> None:
    """A failed preflight: one card, at once, while the same things are missing."""
    verb = "is" if len(missing) == 1 else "are"
    title = f"I can't run {await label(session, run.of_routine, capital=False)}: {', '.join(missing)} {verb} missing."
    await _flag(session, BLOCKED, run, "\n".join(missing), payload(title, await _retry_line(session, due_at)))


async def _failure_card(session: AsyncSession, run: Run, failing: Failing, due_at: datetime | None) -> ChoosePayload:
    """The failure's card: in the routine's own words when it has some."""
    routine = await routine_named(session, run.of_routine)
    if routine is not None and routine.failure_card is not None:
        return await routine.failure_card(session, failing)
    if failing.how == "lasting":
        title = f"{await label(session, run.of_routine)} has failed since {await day(session, failing.since)}."
        return payload(title, "I try again at each time it's due.")
    return payload(f"{await label(session, run.of_routine)} failed {failing.how}.", await _retry_line(session, due_at))


def _same_incident(card: Decision | None, streak: Streak) -> bool:
    return card is not None and card.material.startswith(str(streak.first_id))


async def _alert_failure(session: AsyncSession, run: Run, streak: Streak, due_at: datetime | None) -> None:
    key = matter_key(FAILED, run.of_routine, run.signature)
    latest, incident = await _latest_card(session, key), str(streak.first_id)
    if _same_incident(latest, streak):
        assert latest is not None  # noqa: S101 - checked by _same_incident
        tried_now = latest.state == DecisionState.ANSWERED and (latest.answer or {}).get("option") == TRY_NOW
        if latest.state == DecisionState.OPEN or not tried_now:
            return  # open, it is reminded once a day; closed otherwise, you acknowledged it
        how, material = "again", f"{incident}:{run.id}"
    else:
        how, material = "twice", incident
    card = await _failure_card(session, run, Failing(how, streak.first_at, run.output or ""), due_at)
    raised = await execute(
        session,
        RaiseDecision(kind=FAILED, matter_key=key, material=material, payload=card, decide_by=due_at),
        actor=Actor.JESS,
    )
    if raised.value is not None:
        at = await database_now(session) + REMIND_EVERY
        args = {"routine": run.of_routine, "signature": run.signature or "", "incident": incident}
        await defer_at(session, at, remind_failure, decision_id=str(raised.value.id), **args)


async def _after_failure(session: AsyncSession, run: Run, due_at: datetime | None) -> None:
    await record_failure(
        session,
        actor=Actor.JESS,
        summary=f"{await label(session, run.of_routine)} failed",
        failure=(run.output or "")[:_FAILURE_LENGTH],
    )
    key = matter_key(FAILED, run.of_routine, run.signature)
    await _close(session, run.of_routine, (FAILED,), keep=key)  # a failure of another signature ended
    streak = await failed_in_a_row(session, run.of_routine, run.signature)
    if streak is not None and streak.count >= 2:  # noqa: PLR2004 - the second run in a row that fails
        await _alert_failure(session, run, streak, due_at)


async def _tell_check_in(session: AsyncSession, run: Run) -> None:
    from jess.commands.notifications.candidates import note_check_in  # noqa: PLC0415 - it reads the routines

    routine = await routine_named(session, run.of_routine)
    if routine is not None and routine.check_in is not None:
        line = run.output if routine.tells_output else None
        await note_check_in(session, routine.name, routine.check_in, run.id, line)


async def after_run(session: AsyncSession, run: Run, due_at: datetime | None) -> None:
    """What a finished run from its wake raises or closes. `due_at`: when the routine runs next."""
    result = RunResult(run.result)
    if result is RunResult.FAILED:
        await _after_failure(session, run, due_at)
        return
    await _close(session, run.of_routine, (FAILED,))
    if result in {RunResult.DELIVER, RunResult.PROGRESS}:
        await _close(session, run.of_routine, (BLOCKED, NEEDS_YOU))
        if result is RunResult.DELIVER:
            await _tell_check_in(session, run)
    elif result is RunResult.NEEDS_YOU:
        output = run.output or ""
        await _flag(
            session, NEEDS_YOU, run, output, payload(f"{await label(session, run.of_routine)} needs you.", output, DONE)
        )


@job(name="runs.remind_failure")
async def remind_failure(session: AsyncSession, decision_id: str, routine: str, signature: str, incident: str) -> None:
    """Once a day while the incident lasts and its card is open: the card says since when, then again tomorrow."""
    card = await session.get(Decision, UUID(decision_id))
    streak = await failed_in_a_row(session, routine, signature)
    if card is None or card.state != DecisionState.OPEN or streak is None or str(streak.first_id) != incident:
        return
    now = await database_now(session)
    due_at, last = await next_try(session, routine), await last_failure(session, routine, signature)
    reminder = await _failure_card(session, last, Failing("lasting", streak.first_at, last.output or ""), due_at)
    material = f"{incident}:day{(now - streak.first_at).days}"
    await execute(
        session,
        RaiseDecision(
            kind=FAILED,
            matter_key=card.matter_key,
            material=material,
            payload=reminder,
            decide_by=due_at,
        ),
        actor=Actor.JESS,
    )
    await defer_at(
        session,
        now + REMIND_EVERY,
        remind_failure,
        decision_id=decision_id,
        routine=routine,
        signature=signature,
        incident=incident,
    )
