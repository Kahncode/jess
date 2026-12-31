"""
"Why I could", for each entry of Jess in Activity (features §9): your message, that of an agent of yours, a rule of yours, your yes, or its own work.

Worked out from what allowed it: the journal of effects, the run it is the turn of, or the command. A rule is named only
while it is there: `rule_id` is then where you take it back.
"""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.actions import OWN
from jess.commands.effects.work_actions import saved_action_of, work_action
from jess.commands.runs.routines import label
from jess.db.agent_models import AgentKeyRow
from jess.db.capture_models import Capture, CaptureThing
from jess.db.chat_models import Chat
from jess.db.effect_models import EffectRow, TrustRuleRow
from jess.db.models import Change, ChangeSet, Decision, Item, Space
from jess.db.time_models import Run
from jess.db.work_offer_models import WorkKind, WorkOffer

# What Jess adds from outside material, by a rule for its kind (`jess.commands.learning.trusting`)
_FROM_OUTSIDE = "captures.propose"
_FROM_YOU = "captures.sort"
# The work it began by itself, by a rule for its kind (`jess.commands.work_offers`)
_WORK = ("work.offer", "work.catch_up")


class WhyCould(BaseModel):
    # `itself`: it reached nobody else, and nothing had to allow it
    by: Literal["message", "agent", "rule", "approval", "capture", "routine", "itself"]
    # By a rule: after "You let me", "move events with guests", then where, and for whom when it is for one person
    does: str | None = None
    space: str | None = None
    recipient: str | None = None
    # None though by a rule: you took it back since
    rule_id: UUID | None = None
    # The chat you asked in, while it is there
    chat_id: UUID | None = None
    # When you said yes
    at: datetime | None = None
    # "The morning brief"
    routine: str | None = None
    # The agent of yours that asked, in that chat
    agent: str | None = None


async def why_of(session: AsyncSession, entry: ChangeSet, effect: EffectRow | None) -> WhyCould | None:
    """None: you or an agent of yours did it, it undid something, or it failed before it did anything."""
    if entry.actor in {"you", "agent"} or entry.undoes is not None or (entry.failure is not None and effect is None):
        return None
    if effect is not None:
        return await _of_effect(session, effect)
    if entry.command == _FROM_YOU:
        return WhyCould(by="capture")
    by_rule = ({_FROM_OUTSIDE: _of_adding} | dict.fromkeys(_WORK, _of_work)).get(entry.command or "")
    return (await by_rule(session, entry) if by_rule else None) or await _of_run(session, entry)


async def _of_run(session: AsyncSession, entry: ChangeSet) -> WhyCould:
    query = (
        select(func.coalesce(Run.chat_id, Run.works_for_id).label("chat_id"), Run.routine, AgentKeyRow.name)
        .outerjoin(AgentKeyRow, AgentKeyRow.id == Run.agent_key_id)
        .where(Run.change_set_id == entry.id)
        .order_by(Run.id)
        .limit(1)
    )
    run = (await session.execute(query)).first()
    if run is not None and run.name is not None:
        return WhyCould(by="agent", agent=run.name, chat_id=run.chat_id)
    if run is not None and run.chat_id is not None:
        return WhyCould(by="message", chat_id=run.chat_id)
    routine = None if run is None else run.routine
    return WhyCould(by="itself") if routine is None else WhyCould(by="routine", routine=await label(session, routine))


async def _of_effect(session: AsyncSession, effect: EffectRow) -> WhyCould:
    if effect.allowed_by == "rule":
        return await _by_rule(session, await session.get(TrustRuleRow, effect.rule_id), effect.action, effect.space_id)
    if effect.allowed_by == "approval":
        said = select(Decision.answered_at).where(Decision.id == effect.decision_id)
        return WhyCould(by="approval", at=(await session.execute(said)).scalar_one_or_none())
    chat = select(Chat.id).join(Run, Run.chat_id == Chat.id).where(Run.id == effect.run_id)
    return WhyCould(by="message", chat_id=(await session.execute(chat)).scalar_one_or_none())


async def _by_rule(session: AsyncSession, rule: TrustRuleRow | None, action: str, space_id: UUID) -> WhyCould:
    known = await saved_action_of(session, rule.connection if rule else OWN, action)
    space = (await session.execute(select(Space.name).where(Space.id == space_id))).scalar_one_or_none()
    return WhyCould(
        by="rule",
        does=known.does if known is not None else None,
        space=space,
        recipient=rule.recipient if rule else None,
        rule_id=rule.id if rule else None,
    )


async def _of_adding(session: AsyncSession, entry: ChangeSet) -> WhyCould | None:
    """The rule that let it add the first thing it added from outside. None: it only proposed."""
    added = Change.row_id == CaptureThing.item_id, Change.table_name == "items", Change.before.is_(None)
    query = (
        select(Capture.source, CaptureThing.reading["what"].astext, Item.space_id)
        .join(CaptureThing, CaptureThing.capture_id == Capture.id)
        .join(Change, and_(*added))
        .join(Item, Item.id == CaptureThing.item_id)
        .where(Change.change_set_id == entry.id)
        .order_by(CaptureThing.position)
        .limit(1)
    )
    if (thing := (await session.execute(query)).first()) is None:
        return None
    source, kind, space_id = thing
    return await _by_own_rule(session, f"add.{source}.{kind}", space_id)


async def _of_work(session: AsyncSession, entry: ChangeSet) -> WhyCould | None:
    """None: it only offered it."""
    wrote = select(Change.row_id).where(Change.change_set_id == entry.id, Change.table_name == WorkOffer.__tablename__)
    query = select(WorkKind.id, WorkKind.space_id).join(WorkOffer, WorkOffer.kind_id == WorkKind.id)
    began = (await session.execute(query.where(WorkOffer.id.in_(wrote), WorkOffer.state == "began"))).first()
    return await _by_own_rule(session, work_action(began.id), began.space_id) if began else None


async def _by_own_rule(session: AsyncSession, action: str, space_id: UUID) -> WhyCould:
    rule = select(TrustRuleRow).where(
        TrustRuleRow.connection == OWN, TrustRuleRow.action == action, TrustRuleRow.space_id == space_id
    )
    return await _by_rule(session, (await session.execute(rule)).scalar_one_or_none(), action, space_id)
