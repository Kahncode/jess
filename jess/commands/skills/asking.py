"""
The card before a routine runs with a skill that failed twice in a row (features §17): matter `skills.failing:<routine>`.

It is mended by then, unless nothing mended it (`not_mended`) or you locked it. The run it would have made waits,
`blocked`. **Run it anyway** runs it once, now; **Skip this time** leaves it to its next time, which asks again until the
skill changes, a run goes well, or you said what to do of it.
"""

from typing import Any

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import AnyAnswer, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option
from jess.commands.decisions.views import DecisionState, DecisionView
from jess.commands.layer import Actor, execute
from jess.commands.runs.cards import SKILL_FAILING, TRY_NOW, CloseRoutineCards, RoutineCard, matter_key
from jess.commands.runs.routines import label
from jess.commands.skills.tries import is_left_alone
from jess.commands.skills.uses import failing_of, rows_named
from jess.db.models import Decision
from jess.db.notification_models import NotificationKind
from jess.db.time_models import Run

_SKIP = "skip"


class SkillFailing(RoutineCard):
    name = SKILL_FAILING
    undated = "The routine waits for it, and asks again at its next time"
    notifies = NotificationKind.DECISION

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:
        if isinstance(answer, ChooseAnswer) and answer.option == _SKIP:
            return "Skipped. I'll ask again at its next time."
        return await super().said(session, card, answer)


register_kind(SkillFailing())


async def ask_first(session: AsyncSession, run: Run) -> str | None:
    """Why the routine's run waits for your word, its card raised. None: it may go on."""
    routine = run.of_routine
    matter = matter_key(SKILL_FAILING, routine)
    rows = await rows_named(session, await failing_of(session, routine))
    if not (names := [name for name in rows if not await is_left_alone(session, rows[name], answered=True)]):
        await execute(session, CloseRoutineCards(routine=routine, kinds=(SKILL_FAILING,)), actor=Actor.JESS)
        return None
    if await _said_yes(session, matter, run):
        return None
    many, listed = len(names) > 1, ", ".join(names[:3])
    what = f"{await label(session, routine)} uses {'skills' if many else 'a skill'} that went wrong twice"
    payload = ChoosePayload(
        title=what[:120],
        line=f"{listed}. Until it is mended, or a run goes well, I ask before each run.",
        options=[Option(key=TRY_NOW, label="Run it anyway"), Option(key=_SKIP, label="Skip this time")],
    )
    raised = RaiseDecision(kind=SKILL_FAILING, matter_key=matter, material=str(run.id), payload=payload)
    await execute(session, raised, actor=Actor.JESS)
    return f"Waiting for you: {listed} went wrong twice"


async def _said_yes(session: AsyncSession, matter: str, run: Run) -> bool:
    """Your last yes is for one run: the first that starts after it."""
    query = select(Decision).where(Decision.matter_key == matter).order_by(Decision.created_at.desc()).limit(1)
    card = (await session.execute(query)).scalar_one_or_none()
    answer: dict[str, Any] = (card.answer or {}) if card is not None else {}
    if card is None or card.state != DecisionState.ANSWERED or answer.get("option") != TRY_NOW:
        return False
    since = exists().where(Run.routine == run.routine, Run.id != run.id, Run.started_at > card.answered_at)
    return not (await session.execute(select(since))).scalar_one()
