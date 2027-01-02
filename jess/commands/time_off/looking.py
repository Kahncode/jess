"""
Whether an ordinary event looks like time off (tech §3.11, §4.2): one typed answer of a cheap model for each, no tool.

Queued after a sync, for the events code picked (`candidates`). Each is asked about once for each title it has; a look
that failed is tried again later, a few times. All the answer can do is have the card raised (`found`), which code writes.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID, uuid7

from pydantic import BaseModel, ConfigDict
from pydantic_ai.models import Model
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.views import database_now
from jess.commands.layer import Actor, execute
from jess.commands.models.roles import Role, model_for
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.time_off.candidates import may_be_time_off
from jess.commands.time_off.found import card_for, follow_cards
from jess.commands.time_off.offering import offer_rules
from jess.db.calendar_models import CalendarEventRow
from jess.db.time_off_models import TimeOffLook
from jess.db.user import require_user
from jess.outside.markers import marked, new_mark
from jess.settings import get_settings

PROMPT = "time-off"
# In one run: the others come with the next sync
_MOST = 20
_TRIES, _WAIT = 3, timedelta(hours=6)


class Looks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    time_off: bool


async def look_for_time_off(session: AsyncSession, now: datetime) -> None:
    """After a sync, once every account was read."""
    await follow_cards(session, now)
    await offer_rules(session, now)
    if await model_for(session, Role.CLASSIFIER) is None:
        return
    rows = (await session.execute(select(TimeOffLook).execution_options(populate_existing=True))).scalars()
    known = {(row.calendar_id, row.event_id): row for row in rows}
    looks = []
    for event, calendar_id, _ in await may_be_time_off(session, now):
        row = known.get((calendar_id, event.external_id))
        if len(looks) < _MOST and (row is None or _again(row, event, now)):
            looks.append(await _note(session, row, event, calendar_id, now))
    if looks:
        state = {"looks": [str(each) for each in looks]}
        await queue_run(session, look, NewRun(RunKind.MODEL, "background", state=state))


def _again(row: TimeOffLook, event: CalendarEventRow, now: datetime) -> bool:
    """Never once it looked like time off: its card was raised, and asks once."""
    if row.looks_off:
        return False
    if row.title != event.title:
        return True
    return row.looks_off is None and row.tries < _TRIES and row.looked_at + _WAIT <= now


async def _note(
    session: AsyncSession, row: TimeOffLook | None, event: CalendarEventRow, calendar_id: str, now: datetime
) -> UUID:
    """Before it is asked, so the next sync doesn't ask it too, and a run cut short counts as a try."""
    asked = {"title": event.title, "looks_off": None, "looked_at": now}
    if row is not None:
        tries = row.tries + 1 if row.title == event.title else 1
        await session.execute(update(TimeOffLook).where(TimeOffLook.id == row.id).values(tries=tries, **asked))
        return row.id
    look_id = uuid7()
    ids = {"id": look_id, "user_id": await require_user(session), "calendar_id": calendar_id}
    await session.execute(insert(TimeOffLook).values(event_id=event.external_id, **ids, **asked))
    return look_id


async def looks_off(model: Model, assistant: str, title: str) -> bool:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415

    return (await structured(model, prompt(PROMPT, assistant), marked(title, new_mark()), Looks)).time_off


@agent_job(name="time_off.look_run")
async def look(held: HeldRun) -> Outcome:
    from jess.ai.client import ModelCalls  # noqa: PLC0415 - as above
    from jess.ai.failures import ModelCallError  # noqa: PLC0415

    ids = [UUID(each) for each in (held.state or {})["looks"]]
    async with held.record.transaction() as session:
        user, name = await require_user(session), await assistant_name(session, get_settings().data.root)
        titles = await _titles(session, ids)
    asked = 0
    try:
        calls = ModelCalls(held.record.database, held.client)
        model = await calls.model(user, Purpose(Role.CLASSIFIER, run_id=held.id))
        for look_id, title in titles.items():
            said = await looks_off(model, name, title)
            async with held.work(frozenset({RaiseDecision.command})).transaction() as session:
                asked += await _keep(session, look_id, title, said=said)
    except ModelCallError as error:
        return Outcome(result=RunResult.FAILED, output=str(error))
    if asked:
        return Outcome(result=RunResult.NEEDS_YOU, output="Asked whether an event is time off")
    return Outcome(result=RunResult.SILENT, output="No event looks like time off")


async def _titles(session: AsyncSession, ids: Sequence[UUID]) -> dict[UUID, str]:
    query = select(TimeOffLook.id, TimeOffLook.title).where(TimeOffLook.id.in_(ids)).order_by(TimeOffLook.id)
    return dict((await session.execute(query)).all())


async def _keep(session: AsyncSession, look_id: UUID, title: str, *, said: bool) -> bool:
    """Whether the card was raised: not for an event that changed its title, is gone, or is time off since."""
    query = select(TimeOffLook).where(TimeOffLook.id == look_id).with_for_update()
    row = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    if row is None or row.title != title:
        return False
    now = await database_now(session)
    found = await may_be_time_off(session, now, row)
    still = bool(found) and found[0][0].title == title
    await session.execute(update(TimeOffLook).where(TimeOffLook.id == look_id).values(looks_off=said and still))
    if not (said and still):
        return False
    event, _, space_id = found[0]
    await execute(session, await card_for(session, look_id, event, space_id, now), actor=Actor.JESS)
    return True
