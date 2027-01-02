"""
Whether a task is of a kind of thing that may ask for your time off (tech §3.11, §4.2): one typed answer, no tool.

Your rules name the kind in your words, "client calls", which code can't judge. Code picks the tasks: of a mode and an
urgency the rules let ask, and due before you are back. Each is answered once for its title; one that got no answer is
asked about again later, a few times. All the answer can do is have a card raised, which code writes
(`planning.in_time_off`).
"""

from collections.abc import Collection, Mapping
from datetime import datetime, timedelta
from uuid import UUID, uuid7

from pydantic import BaseModel, ConfigDict
from sqlalchemy import and_, case, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.layer import CommandError
from jess.commands.models.roles import Role, model_for
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.item_models import Item
from jess.db.time_off_models import TimeOffAsk
from jess.db.user import require_user
from jess.jobs import defer
from jess.settings import get_settings

PROMPT = "time-off-kind"
_TRIES, _WAIT = 3, timedelta(hours=6)


class OfKind(BaseModel):
    """`of_kind`: the task is one of these."""

    model_config = ConfigDict(extra="forbid")
    of_kind: bool


async def look_into(session: AsyncSession, items: Mapping[UUID, Collection[str]], now: datetime) -> frozenset[UUID]:
    """
    Those asked about now, by the kinds each may be of: what they need is known once the job ran, which plans again.

    Without a model, or an answer, a task is of no kind. Noted before it is asked, so a run cut short counts as a try.
    """
    if not items or await model_for(session, Role.CLASSIFIER) is None:
        return frozenset()
    user_id, asked = await require_user(session), dict[UUID, UUID]()
    titles = dict((await session.execute(select(Item.id, Item.title).where(Item.id.in_(items)))).all())
    row = TimeOffAsk
    unanswered = and_(row.is_it.is_(None), row.tries < _TRIES, row.asked_at <= now - _WAIT)
    for item_id, kinds in items.items():
        for words in kinds:
            asks = {"item_id": item_id, "words": words, "title": titles[item_id], "asked_at": now}
            new = insert(row).values(id=uuid7(), user_id=user_id, **asks)
            renamed = row.title != new.excluded.title
            again = new.on_conflict_do_update(
                index_elements=["user_id", "item_id", "words"],
                set_={
                    "title": new.excluded.title,
                    "is_it": None,
                    "tries": case((renamed, 1), else_=row.tries + 1),
                    "asked_at": now,
                },
                where=or_(renamed, unanswered),
            )
            asked |= dict.fromkeys((await session.execute(again.returning(row.id))).scalars(), item_id)
    if asked:
        state = {"asks": [str(each) for each in asked]}
        await queue_run(session, look, NewRun(RunKind.MODEL, "background", state=state))
    return frozenset(asked.values())


@agent_job(name="time_off.kind_run")
async def look(held: HeldRun) -> Outcome:
    from jess.commands.planning.keeping import keep_up  # noqa: PLC0415 - planning reads the time off

    ids, row = [UUID(each) for each in (held.state or {})["asks"]], TimeOffAsk
    async with held.record.transaction() as session:
        query = select(row.id, row.item_id, row.title, row.words).where(row.id.in_(ids)).order_by(row.id)
        asks = (await session.execute(query)).all()
    failed = ""
    for each in asks:
        try:
            said = await _ask(held, each.item_id, each.title, each.words)
        except CommandError as error:
            # The others may still get theirs
            failed = str(error)
            continue
        async with held.record.transaction() as session:
            await session.execute(update(row).where(row.id == each.id, row.title == each.title).values(is_it=said))
    async with held.record.transaction() as session:
        # Whatever was said, each of these tasks has its card then, one way or the other
        await defer(session, keep_up, daily=True)
    if failed:
        return Outcome(result=RunResult.FAILED, output=failed)
    return Outcome(result=RunResult.SILENT, output="Looked at what may ask for your time off")


async def _ask(held: HeldRun, item_id: UUID, title: str, words: str) -> bool:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.outside.gate import Gate  # noqa: PLC0415
    from jess.tools.loaded import Loaded, record_sources  # noqa: PLC0415 - tools use the commands

    async with held.record.transaction() as session:
        name, user_id = await assistant_name(session, get_settings().data.root), await require_user(session)
        await record_sources(session, held.id, Loaded(items={item_id}, untrusted=True))
    shown = (await Gate(held).titles({item_id: title}))[item_id]
    purpose = Purpose(Role.CLASSIFIER, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user_id, purpose)
    told = f"What may ask: {words}\nThe task: {shown}"
    return (await structured(model, prompt(PROMPT, name), told, OfKind)).of_kind
