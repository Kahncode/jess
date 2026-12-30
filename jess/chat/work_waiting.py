"""
Work of a chat that waits for you, and what has it go on (features §9: approvals never hold work hostage).

A question's answer starts it again by itself (`jess.commands.runs.parking`). A yes does more than answer: it is carried
out first. So the worker looks at what waits, after each answer and every minute, and once all the cards a run raised are
settled, another goes on from there, told what came of each. A question you closed goes on too, without an answer.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.chat.scripts_asked import NO_ANSWER
from jess.chat.store import lock_chat
from jess.commands.decisions.templates import ApproveAnswer, Template
from jess.commands.decisions.views import DecisionState, DecisionView, card_view, database_now
from jess.commands.runs.parking import UNDO_FOR, go_on_from
from jess.db.chat_models import HandedWork
from jess.db.decision_models import Decision
from jess.db.effect_models import EffectRow
from jess.db.run_models import ToolCall
from jess.db.time_models import Run
from jess.jobs import defer_at, job
from jess.outside.markers import marked, new_mark

_AFTER_YES = {
    "done": "They said yes, and it is done.",
    "failed": "They said yes, but it couldn't be done.",
    "uncertain": "They said yes, but nobody can tell yet whether it was done. They were asked to look.",
}


async def cards_waited_for(session: AsyncSession, run_id: UUID) -> list[DecisionView]:
    """Every approval the run raised, and those asked again since: also one answered while it was still at work."""
    raised = select(ToolCall.decision_id).where(ToolCall.run_id == run_id)
    again = Decision.action["arguments"]["run_id"].astext == str(run_id)
    approve = Decision.payload["template"].astext == Template.APPROVE.value
    query = select(Decision).where(or_(Decision.id.in_(raised), again), approve).order_by(Decision.id)
    now = await database_now(session)
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars().all()
    return [card_view(each, now) for each in rows]


@dataclass(frozen=True)
class _Settled:
    """What came of them, as the run that goes on is given it."""

    given: dict[str, object]


async def go_on_when_settled(session: AsyncSession) -> None:
    """Every work that waits and whose cards are all settled goes on, once."""
    waiting = select(HandedWork.chat_id, HandedWork.id).where(HandedWork.state == "waiting").order_by(HandedWork.id)
    for chat_id, work_id in (await session.execute(waiting)).all():
        await lock_chat(session, chat_id)
        query = select(Run).join(HandedWork, HandedWork.run_id == Run.id)
        query = query.where(HandedWork.id == work_id, HandedWork.state == "waiting").with_for_update(of=Run)
        run = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
        if run is None or run.state is None:
            continue
        settled = await (_of_question(session, run) if "call_id" in run.state else _of_approvals(session, run))
        if settled is not None:
            await go_on_from(session, run, settled.given)


async def _of_question(session: AsyncSession, run: Run) -> _Settled | None:
    """Only one that was closed: an answer has its own way."""
    asked = select(Decision.state).where(Decision.about["run_id"].astext == str(run.id)).order_by(Decision.id.desc())
    state = (await session.execute(asked.limit(1))).scalar_one_or_none()
    return None if state in {DecisionState.OPEN, DecisionState.ANSWERED} else _Settled({"answer": NO_ANSWER})


async def _of_approvals(session: AsyncSession, run: Run) -> _Settled | None:
    now, lines = await database_now(session), list[str]()
    cards = await cards_waited_for(session, run.id)
    effects = select(EffectRow.decision_id, EffectRow.state, EffectRow.problem)
    effects = effects.where(EffectRow.decision_id.in_([each.id for each in cards]))
    made = {row.decision_id: row for row in (await session.execute(effects)).all()}
    for card in cards:
        effect = made.get(card.id)
        if not _is_settled(card, now) or (effect is not None and effect.state in {"waiting", "running"}):
            return None
        if effect is not None and effect.state == "asked_again":
            continue  # the card that asked again says it
        title = marked(card.payload.title, new_mark()) if run.tainted else card.payload.title
        problem = f" {effect.problem}" if effect is not None and effect.problem else ""
        lines.append(f'- "{title}": {_said(card, effect.state if effect is not None else "done")}{problem}')
    return _Settled({"told": "[the user's answers to what you asked their yes for]\n" + "\n".join(lines)})


def _is_settled(card: DecisionView, now: datetime) -> bool:
    if card.state is DecisionState.OPEN:
        return False
    return card.answered_at is None or card.answered_at + UNDO_FOR <= now


def _said(card: DecisionView, became: str) -> str:
    answer = card.answer
    if card.state is not DecisionState.ANSWERED or not isinstance(answer, ApproveAnswer):
        return "Nobody answered, which is a no. Go on without it."
    if answer.approved:
        return _AFTER_YES[became]
    if answer.reason is not None:
        return f"They said no, and what to do instead: {answer.reason}"
    return "They said no. Go on without it, and don't ask again."


async def look_after_answer(session: AsyncSession, decision_id: UUID) -> bool:
    """A card was answered or closed: whether a chat's work raised it, which then looks once Undo is no longer offered."""
    if not await raised_by_work(session, decision_id):
        return False
    await defer_at(session, await database_now(session) + UNDO_FOR, go_on_with_work)
    return True


async def raised_by_work(session: AsyncSession, decision_id: UUID) -> bool:
    """By work that hasn't reported yet, so that hears of the answer."""
    card = (await session.execute(select(Decision).where(Decision.id == decision_id))).scalar_one()
    named = (card.about or {}).get("run_id"), ((card.action or {}).get("arguments") or {}).get("run_id")
    called = select(ToolCall.run_id).where(ToolCall.decision_id == decision_id)
    by = or_(HandedWork.run_id.in_([UUID(each) for each in named if each]), HandedWork.run_id.in_(called))
    found = await session.execute(select(HandedWork.id).where(by, HandedWork.state != "ended").limit(1))
    return found.first() is not None


@job(name="chats.go_on_with_work")
async def go_on_with_work(session: AsyncSession) -> None:
    await go_on_when_settled(session)
