"""
Has each new state of a task, and each offer found in a source, looked at once for work to offer (features §9).

The worker's pass. Code alone tells what is new, by the words of the task; a run then asks the model (`look_run`).
"""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import and_, func, literal, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.costs.ledger import Purpose, limit_reached
from jess.commands.item_work.holding import read_known
from jess.commands.layer import Actor, execute
from jess.commands.models.roles import Role, model_for
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.work_offers.offering import CatchUpOffers, is_behind
from jess.commands.work_offers.states import SETTLED, may_have_offers, words_of_item
from jess.db.item_models import Item
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.db.work_offer_models import WorkLook

# Looks at once: after an import, the others wait for the next pass
MOST_AT_ONCE = 5
MOST_TRIES = 3


async def look_for_work(session: AsyncSession) -> None:
    if await is_behind(session):
        await execute(session, CatchUpOffers(), actor=Actor.JESS)
    await _note_new_states(session)
    room = MOST_AT_ONCE - await _under_way(session)
    if room > 0 and await _has_a_model(session):
        await _start(session, await _due(session), room)


async def _note_new_states(session: AsyncSession) -> None:
    """A task added, or whose words changed, is to look at. The same words again are not."""
    new = select(func.uuidv7(), literal(await require_user(session)), Item.id, words_of_item(), func.now())
    seen = select(WorkLook.id).where(WorkLook.item_id == Item.id, WorkLook.words == words_of_item()).correlate(Item)
    new = new.where(may_have_offers(), ~seen.exists())
    adding = insert(WorkLook).from_select(["id", "user_id", "item_id", "words", "seen_at"], new)
    now = {"words": adding.excluded.words, "seen_at": adding.excluded.seen_at}
    anew = {"run_id": None, "tries": 0, "again_at": None}
    await session.execute(adding.on_conflict_do_update(index_elements=["item_id"], set_=now | anew))


async def _under_way(session: AsyncSession) -> int:
    query = select(func.count()).select_from(WorkLook).join(Run, Run.id == WorkLook.run_id)
    return (await session.scalars(query.where(Run.status == "running"))).one()


async def _has_a_model(session: AsyncSession) -> bool:
    return await model_for(session, Role.CLASSIFIER) is not None


async def _due(session: AsyncSession) -> Sequence[WorkLook]:
    """Those never looked at, whose words settled, then those whose look failed or was cut."""
    new = and_(WorkLook.run_id.is_(None), WorkLook.seen_at <= func.now() - SETTLED)
    cut = and_(Run.status == "interrupted", WorkLook.tries < MOST_TRIES)
    query = select(WorkLook).outerjoin(Run, Run.id == WorkLook.run_id).outerjoin(Item, Item.id == WorkLook.item_id)
    query = query.where(or_(new, cut, WorkLook.again_at <= func.now()))
    query = query.where(or_(WorkLook.item_id.is_(None), may_have_offers())).order_by(WorkLook.seen_at, WorkLook.id)
    query = query.with_for_update(of=WorkLook, skip_locked=True)
    return (await session.scalars(query.execution_options(populate_existing=True))).all()


async def _start(session: AsyncSession, looks: Sequence[WorkLook], room: int) -> None:
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415 - it uses the commands
    from jess.commands.work_offers.look_run import look_for_offer  # noqa: PLC0415

    if not looks:
        return  # most passes: what holds a task takes several queries to know
    known = await read_known(session, [each.item_id for each in looks if each.item_id is not None])
    for look in looks:
        if room == 0:
            return
        if look.item_id is not None and known.held_by(look.item_id) is not None:
            continue  # once nothing holds it
        if await limit_reached(session, Purpose(Role.CLASSIFIER, item_id=look.item_id)) is not None:
            continue
        run_id = await queue_run(session, look_for_offer, await _run_of(session, look))
        tries = look.tries + (look.run_id is not None and look.again_at is None)
        await session.execute(
            update(WorkLook).where(WorkLook.id == look.id).values(run_id=run_id, tries=tries, again_at=None)
        )
        room -= 1


async def _run_of(session: AsyncSession, look: WorkLook) -> NewRun:
    if look.item_id is None:
        return NewRun(RunKind.MODEL, "background", tainted=True, state={"look": str(look.id)})
    tainted = bool(await session.scalar(select(Item.tainted).where(Item.id == look.item_id)))
    return NewRun(RunKind.MODEL, "background", item_id=look.item_id, tainted=tainted, state={"look": str(look.id)})


async def look_failed(session: AsyncSession, look_id: UUID, run_id: UUID) -> None:
    """Again later, a few times. Nothing when its words changed meanwhile."""
    mine = (WorkLook.id == look_id) & (WorkLook.run_id == run_id)
    tries = (await session.scalars(select(WorkLook.tries).where(mine))).one_or_none()
    if tries is None:
        return
    again = func.now() + func.make_interval(0, 0, 0, 0, 2**tries) if tries + 1 < MOST_TRIES else None
    await session.execute(update(WorkLook).where(mine).values(tries=tries + 1, again_at=again))
