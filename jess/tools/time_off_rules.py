"""
The tools for what is still fine while you are off (features §7b, tech §3.11): your time off, and a card for its rules.

Only a chat may ask, with your very words, which a run apart turns into rules: what this one read never makes one. It
raises a card, and writes nothing.
"""

from datetime import date, timedelta
from typing import Annotated, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.in_runs import NotSaidError, find_said, run_at_work
from jess.commands.decisions.raising import RaiseApproval
from jess.commands.planning.off_days import Away, three_days
from jess.commands.planning.result import RefusedError
from jess.commands.proposals.time_off import (
    NoSuchTimeOffError,
    Proposed,
    SameDays,
    SeveralPeriodsError,
    asked_now,
    propose_time_off_rules,
)
from jess.commands.runs.apart import run_apart
from jess.commands.runs.leases import finish
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.scheduling import spans
from jess.commands.time_off.off import read_periods
from jess.commands.time_off.offering import note_offered
from jess.commands.time_off.rules import ExceptionKind, TimeOffRules
from jess.commands.time_off.understanding import Understood, understand
from jess.commands.zones import zone_or_utc
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow
from jess.db.time_off_models import TimeOff
from jess.outside.sources import Whose, declare
from jess.tools.asking import NoArguments
from jess.tools.own_rules import NoAnswerError
from jess.tools.registry import CHATS, Call, Result, tool

_AHEAD = timedelta(days=366)


class TimeOffListed(BaseModel):
    """`last` is off too. `event_id`: null when its event can't be found. `rules`: null while it is fully off."""

    time_off_id: UUID
    space_id: UUID
    first: date
    last: date
    event_id: UUID | None
    words: str
    rules: TimeOffRules | None


class TimesOff(BaseModel):
    periods: list[TimeOffListed]


class RulesWanted(BaseModel):
    """`time_off_ids`: those on the same days, one for each space the words are about."""

    model_config = ConfigDict(extra="forbid")
    time_off_ids: Annotated[list[UUID], Field(min_length=1, max_length=10)]
    # Each copied word for word from a message of the user's, the oldest first
    words: Annotated[
        list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]],
        Field(min_length=1, max_length=10),
    ]


class RulesAsked(BaseModel):
    """`left_out`: of the user's words, what no rule can say. With any, no card was raised."""

    decision_id: UUID | None
    left_out: list[str] = []


# The user's own words, and what code made of them: no title
declare(ExceptionKind, Whose.YOURS)
declare(TimeOffListed, Whose.YOURS)
declare(TimesOff, Whose.YOURS)
declare(RulesAsked, Whose.YOURS)


@tool(
    "time_off_read",
    "Read the user's time off, now and to come, with its ids and what is still fine during each. To move or end one,"
    " move or cancel its event.",
    NoArguments,
    answers=TimesOff,
)
async def read(call: Call, _: NoArguments) -> Result:
    async with call.transaction() as session:
        found = await _listed(session, call)
    return Result(f"Read {len(found)} times off", TimesOff(periods=found))


@tool(
    "time_off_propose_rules",
    "When the user says what is still fine while they are off, or changes it: ask them, with a card that shows the rules"
    " made of their words and three days of theirs, to use them. Give the words as they wrote them. What `left_out`"
    " gives back no rule can say: ask the user what they mean, never guess, and call it again with all they said."
    " Nothing changes until they tap yes: until then they are fully off, or the rules they had hold.",
    RulesWanted,
    given_to=CHATS,
    answers=RulesAsked,
    commands=(RaiseApproval,),
)
async def propose_rules(call: Call, wanted: RulesWanted) -> Result:
    async with call.transaction() as session:
        run = await run_at_work(session)
        for words in wanted.words:
            if run is None or await find_said(session, run, words) is None:
                raise NotSaidError
        same = await _same_days(session, set(wanted.time_off_ids), call)
        card = await asked_now(session, same.ids)
        given = select(TimeOff.description).where(TimeOff.id == same.ids[0])
        before = card.words if card else (await session.execute(given)).scalar_one()
    so_far = card.rules if card else same.was[0]
    # Words no rule was made of yet are still to be read
    told = [before, *wanted.words] if before and so_far is None else wanted.words
    understood = await _understood(call, told, so_far)
    if understood.left_out:
        return Result("Some of it is no rule", RulesAsked(decision_id=None, left_out=understood.left_out))
    try:
        days = await three_days(
            call.work, call.held.client, Away(same.span, tuple(same.ids), understood.rules), call.clock()
        )
    except RefusedError as error:
        raise NoAnswerError(error) from error
    async with call.transaction() as session:
        proposed = Proposed("\n".join(filter(None, [before, *wanted.words])), understood.rules, days)
        raised = await propose_time_off_rules(session, same, proposed, call.clock())
        # Asked here, so never by itself too
        await note_offered(session, same.ids, call.clock(), done=True)
    said = f"Asked: {raised.payload.title}" if raised else "Nothing to ask"
    return Result(said, RulesAsked(decision_id=raised.id if raised else None), raised.id if raised else None)


async def _understood(call: Call, words: list[str], so_far: TimeOffRules | None) -> Understood:
    async with run_apart(call.held) as held:
        found = await understand(held, words, so_far)
        await finish(
            held, Outcome(result=RunResult.SILENT, output="Made rules of what is still fine while you are off")
        )
    return found


async def _same_days(session: AsyncSession, ids: set[UUID], call: Call) -> SameDays:
    zone, now = await zone_or_utc(session), call.clock()
    found = [each for each in await read_periods(session, spans.Span(now, now + _AHEAD), zone) if each[0].id in ids]
    if len(found) != len(ids):
        raise NoSuchTimeOffError
    if len({(each.starts_at, each.ends_at) for each, _ in found}) > 1:
        raise SeveralPeriodsError
    return SameDays(tuple(each for each, _ in found), tuple(rules for _, rules in found), zone)


async def _listed(session: AsyncSession, call: Call) -> list[TimeOffListed]:
    zone, now, event = await zone_or_utc(session), call.clock(), CalendarEventRow
    periods = await read_periods(session, spans.Span(now, now + _AHEAD), zone)
    query = (
        select(TimeOff.id, TimeOff.description, event.id.label("event_id"))
        .outerjoin(CalendarRow, CalendarRow.external_id == TimeOff.calendar_id)
        .outerjoin(event, (event.calendar_id == CalendarRow.id) & (event.external_id == TimeOff.event_id))
    )
    rows: dict[UUID, Any] = {each.id: each for each in await session.execute(query)}
    return [
        TimeOffListed(
            time_off_id=off.id,
            space_id=off.space_id,
            first=off.starts_at.astimezone(zone).date(),
            last=(off.ends_at - timedelta(microseconds=1)).astimezone(zone).date(),
            event_id=rows[off.id].event_id,
            words=rows[off.id].description,
            rules=rules,
        )
        for off, rules in periods
        if off.id is not None
    ]
