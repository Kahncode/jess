"""
The rules Jess proposes by itself for a time off to come (features §7b), after a sync, once for each.

Those of the words you gave when you asked for it; without any, a copy of those of your last time off like this one, or
else of the last one. Code does all but the one typed call that reads your words, and the card is all that is written.
"""

import re
from collections import defaultdict
from collections.abc import Collection, Sequence
from datetime import datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import times_of
from jess.commands.decisions.raising import RaiseApproval
from jess.commands.decisions.views import DecisionState
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.scheduling import spans
from jess.commands.series import clock
from jess.commands.time_off.found import RULES_KIND, CloseFound
from jess.commands.time_off.off import Off, read_periods
from jess.commands.time_off.rules import RoutineRules, TimeOffRules
from jess.commands.time_off.understanding import Understood, routine_names, understand
from jess.commands.zones import zone_or_utc
from jess.db.models import Decision
from jess.db.time_off_models import TimeOff, TimeOffOffer
from jess.db.user import require_user

# Before, what you will have to do then says little
AHEAD = timedelta(days=90)
_TRIES, _WAIT = 3, timedelta(hours=6)
_ALIKE = 0.6


async def offer_rules(session: AsyncSession, now: datetime) -> None:
    """After a sync: queue the run for each time off to come that has no rules, and that Jess has some to propose for."""
    await _close_gone(session)
    zone, row = await zone_or_utc(session), TimeOffOffer
    known = {each.time_off_id: each for each in (await session.execute(select(row))).scalars()}
    found = []
    for period in await _without_rules(session, now, zone):
        offer = known.get(period.id) if period.id else None
        again = offer is None or (not offer.done and offer.tries < _TRIES and offer.tried_at + _WAIT <= now)
        if again and (await _words(session, period) or await last_rules(session, period, zone)):
            found.append(period.id)
    if found:
        # Before it is asked, so the next sync doesn't ask it too
        await note_offered(session, found, now, done=False)
        state = {"time_off": [str(each) for each in found]}
        await queue_run(session, propose, NewRun(RunKind.MODEL, "background", state=state))


async def note_offered(session: AsyncSession, ids: Collection[UUID], now: datetime, *, done: bool) -> None:
    user_id, row = await require_user(session), TimeOffOffer
    new = insert(row).values([{"time_off_id": i, "user_id": user_id, "done": done, "tried_at": now} for i in ids])
    again = {"done": row.done | new.excluded.done, "tries": row.tries + 1, "tried_at": now}
    await session.execute(new.on_conflict_do_update(index_elements=["time_off_id"], set_=again))


async def _without_rules(session: AsyncSession, now: datetime, zone: ZoneInfo) -> list[Off]:
    return [each for each, rules in await read_periods(session, spans.Span(now, now + AHEAD), zone) if rules is None]


async def _words(session: AsyncSession, period: Off) -> str:
    return (await session.execute(select(TimeOff.description).where(TimeOff.id == period.id))).scalar_one()


async def last_rules(session: AsyncSession, period: Off, zone: ZoneInfo) -> TimeOffRules | None:
    """A copy of those of the space's last time off with a title like this one, or else of the last one."""
    row = TimeOff
    rows = (await session.execute(select(row).where(row.space_id == period.space_id, row.confirmed))).scalars()
    before = [each for each in rows if times_of(each, zone)[0] < period.starts_at]
    if not before:
        return None
    last = max(before, key=lambda each: (alike(each.title, period.title), times_of(each, zone)[0], each.id))
    rules, routines = TimeOffRules.model_validate(last.rules), await routine_names(session)
    # One that is gone since has nothing to pause
    there = {way: tuple(each for each in ids if str(each) in routines) for way, ids in rules.routines}
    return rules.model_copy(update={"routines": RoutineRules(**there)})


def alike(one: str, other: str) -> bool:
    """Most of the words of the shorter title are in the other one, whatever the year."""
    words = [{each for each in re.findall(r"\w+", title.casefold()) if not each.isdigit()} for title in (one, other)]
    fewest = min(map(len, words))
    return fewest > 0 and len(words[0] & words[1]) / fewest >= _ALIKE


@agent_job(name="time_off.rules_run")
async def propose(held: HeldRun) -> Outcome:
    from jess.commands.planning.result import RefusedError  # noqa: PLC0415 - planning reads the time off

    ids, asked = {UUID(each) for each in (held.state or {})["time_off"]}, 0
    async with held.record.transaction() as session:
        now, zone = clock.now(), await zone_or_utc(session)
        groups = defaultdict[tuple[object, ...], list[Off]](list)
        for each in await _without_rules(session, now, zone):
            if each.id in ids:
                words = await _words(session, each)
                last = None if words else await last_rules(session, each, zone)
                days = each.starts_at.astimezone(zone).date(), each.ends_at.astimezone(zone).date()
                groups[*days, words, last].append(each)
    try:
        for (*_, words, rules), periods in groups.items():
            assert isinstance(words, str)  # noqa: S101 - as it was put there
            copied = rules if isinstance(rules, TimeOffRules) else None
            if words or copied:
                asked += await _propose(held, periods, words, copied, now, zone)
    except (CommandError, RefusedError) as error:
        return Outcome(result=RunResult.FAILED, output=str(error))
    if asked:
        return Outcome(result=RunResult.NEEDS_YOU, output="Asked what is still fine while you are off")
    return Outcome(result=RunResult.SILENT, output="There is nothing to ask about your time off")


async def _propose(  # noqa: PLR0913, PLR0917 - the periods, and where the rules come from
    held: HeldRun, periods: Sequence[Off], words: str, copied: TimeOffRules | None, now: datetime, zone: ZoneInfo
) -> bool:
    from jess.commands.planning.off_days import Away, three_days  # noqa: PLC0415 - as above
    from jess.commands.proposals.time_off import Proposed, SameDays, propose_time_off_rules  # noqa: PLC0415

    same = SameDays(tuple(periods), (None,) * len(periods), zone)
    understood = Understood(rules=copied) if copied else await understand(held, [words], None)
    away = Away(same.span, tuple(same.ids), understood.rules)
    days = await three_days(held.work(), held.client, away, now)
    proposed = Proposed(words, understood.rules, days, understood.left_out, last_time=copied is not None)
    async with held.work(frozenset({RaiseApproval.command})).transaction() as session:
        row = TimeOffOffer
        # In a chat you described it meanwhile: that card stays
        mine = update(row).where(row.time_off_id.in_(same.ids), ~row.done).values(done=True).returning(row.time_off_id)
        if len((await session.execute(mine)).all()) != len(same.ids):
            return False
        return await propose_time_off_rules(session, same, proposed, now) is not None


async def _close_gone(session: AsyncSession) -> None:
    """The cards about a time off that ended: there is nothing left to ask."""
    query = select(Decision.id, Decision.action).where(
        Decision.kind == RULES_KIND, Decision.state == DecisionState.OPEN
    )
    there = set((await session.execute(select(TimeOff.id).where(TimeOff.ended_at.is_(None)))).scalars())
    for card in (await session.execute(query.order_by(Decision.id))).all():
        about = {UUID(each["time_off_id"]) for each in card.action["arguments"]["periods"]}
        if not about <= there:
            await execute(session, CloseFound(decision_id=card.id), actor=Actor.JESS)
