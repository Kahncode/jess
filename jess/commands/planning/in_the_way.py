"""
The card "What is in the way?" (features §12, D159): a task put off three times gets a question, not another date.

One matter for each task. While it is open the task gets no time by itself, in a replan either (`tasks.read_wanted`).
Answered, the count starts again, as it does once you got further with the task, which closes the card. What the answer
opens is a chat (`jess.chat.in_the_way`). Later leaves the card in the Inbox.
"""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import Beside
from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.planned import PassedBeside, PutOffBeside
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Actor, Command, execute
from jess.commands.planning.cards import close_matters
from jess.commands.planning.passed import MOST_TIMES, find_slipped, keep_passed, often_put_off, put_off
from jess.commands.planning.saying import markdown, named
from jess.commands.planning.settled import IN_THE_WAY, asked_about
from jess.commands.series.engine import home_zone
from jess.commands.series.rules import comes_at
from jess.db.item_models import Item
from jess.db.passed_models import PassedTime

KIND = "plan.in_the_way"
ANSWERS = {
    "first_step": "The first step is unclear",
    "avoiding": "I'm avoiding it",
    "something_else": "Something else takes over",
}
_WORDS = {3: "three", 4: "four", 5: "five", 6: "six"}
# Six in the evening of its due date
_EVENING = timedelta(hours=6)


class InTheWayCard(DecisionKind):
    name = KIND
    template = Template.CHOOSE
    words = CardWords.ITEMS
    stays = True
    undated = "A task without a due date can wait for your answer"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None  # the answer itself is all: a chat goes on from it

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:  # noqa: ARG002
        return f"{card.payload.title} {ANSWERS[answer.option]}" if isinstance(answer, ChooseAnswer) else None

    async def beside(self, session: AsyncSession, card: DecisionView) -> Beside | None:
        if card.item_id is None:
            return None
        row, since = PassedTime, (await put_off(session, card.item_id)).since
        query = select(row.starts_at, row.event_there).where(row.item_id == card.item_id).order_by(row.starts_at)
        if since is not None:
            query = query.where(row.ends_at > since)
        times = [PassedBeside(starts_at=at, event_there=there) for at, there in await session.execute(query)]
        return PutOffBeside(item_id=card.item_id, times=times)


register_kind(InTheWayCard())


async def ask_what_is_in_the_way(session: AsyncSession, now: datetime) -> None:
    """Before anything gets a time: about each task put off three times, the one whose third time just passed included."""
    for each in await find_slipped(session, now):
        before = (await put_off(session, each.item_id)).times
        if not each.event_there and len(before) + 1 >= MOST_TIMES:
            await keep_passed(session, [each])
    often = await often_put_off(session)
    # You got further with these since
    await close_matters(session, [f"{IN_THE_WAY}{each}" for each in await asked_about(session) - set(often)])
    for item_id in often:
        await _ask(session, item_id, now)


async def _ask(session: AsyncSession, item_id: UUID, now: datetime) -> None:
    """Once: the same count is the same question."""
    item = (await session.execute(select(Item).where(Item.id == item_id))).scalar_one()
    known = await put_off(session, item_id)
    number = len(known.times)
    line = (
        f"It was planned {_WORDS.get(number, number)} times and isn't done, so I don't think the date is the problem."
    )
    by = None
    if item.due is not None:
        ends = comes_at(item.due + timedelta(days=1), None, await home_zone(session)) - _EVENING
        by = max(now, ends)
    card = RaiseDecision(
        kind=KIND,
        matter_key=f"{IN_THE_WAY}{item_id}",
        # Never empty: that marks a closed card to be asked again (`close_open`)
        material=known.since.isoformat() if known.since else "never",
        payload=ChoosePayload(
            title=f"What is in the way of {named(item.title)}?",
            line=markdown(line),
            options=[Option(key=key, label=label) for key, label in ANSWERS.items()],
        ),
        item_id=item_id,
        decide_by=by,
    )
    await execute(session, card, actor=Actor.JESS)
