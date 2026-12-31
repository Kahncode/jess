"""The one card of a watch that can't tell any more (features §17): try again, or stop looking. Once per breakage."""

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.watch_state import WatchState, broken_matter
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Command
from jess.commands.runs.cards import as_markdown
from jess.commands.watching.commands import LookAgain, StopLooking
from jess.db.notification_models import NotificationKind
from jess.db.reminder_models import Condition, Reminder

BROKEN = "conditions.broken"
_AGAIN, _TITLE = "again", 90


class WatchBroken(DecisionKind):
    name = BROKEN
    template = Template.CHOOSE
    undated = "It keeps looking, and the card goes by itself once it can tell again"
    notifies = NotificationKind.FAILURE

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if not isinstance(answer, ChooseAnswer):
            return None
        condition_id = UUID(card.matter_key.partition(":")[2])
        again = answer.option == _AGAIN
        return LookAgain(condition_id=condition_id) if again else StopLooking(condition_id=condition_id)


register_kind(WatchBroken())


async def broken(session: AsyncSession, condition: Condition, state: WatchState, why: str) -> RaiseDecision:
    query = select(Reminder.item_id).where(Reminder.condition_id == condition.id)
    item_id = (await session.execute(query)).scalar_one()
    says = condition.says or ""
    says = says if len(says) <= _TITLE else f"{says[: _TITLE - 1]}…"
    options = [Option(key=_AGAIN, label="Try again"), Option(key="stop", label="Stop looking")]
    since = state.failing_since.isoformat() if state.failing_since else ""
    line = as_markdown(f"{why}. Nothing tells me it happened, and I keep looking.")
    return RaiseDecision(
        kind=BROKEN,
        matter_key=broken_matter(condition.id),
        material=since,
        payload=ChoosePayload(title=f"I can't tell whether {says}", line=line, options=options),
        item_id=item_id,
    )
