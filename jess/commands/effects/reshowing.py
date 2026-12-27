"""
The card of an effect that waits for your answer, kept as its target is now (features §9b).

What you change where the target lives, as a draft in Gmail, is on the card before you answer it. The checks are done
again, as for the run that asked: the same sources, the same chat. Nothing is ever made from here.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import DecisionState, DecisionView, get_decision
from jess.commands.effects.actions import Doing, TargetState
from jess.commands.effects.approving import asked_of
from jess.commands.effects.cards import ask
from jess.commands.effects.checking import Answers, answers_to, questions_of, said_of
from jess.commands.effects.deciding import Wanted
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.secrets.client import SecretsClient
from jess.jobs import Work


class ShowAsItIs(Command[DecisionView | None]):
    """The open card takes what its target says now, as a new version: an answer to the old one is refused."""

    command = "effects.show_as_it_is"
    apart = True
    final = True
    decision_id: UUID
    target: TargetState
    answers: Answers | None = None

    async def apply(self, session: AsyncSession) -> Done[DecisionView | None]:
        card = await get_decision(session, self.decision_id, lock=True)
        if card.state != DecisionState.OPEN:
            return Done("Answered already", None)
        asked = await asked_of(session, card.id)
        effect = asked.effect.build().for_target(self.target)
        wanted = Wanted.by(asked.wanted().asker, effect, self.target)
        raised = await ask(session, wanted, await said_of(session, wanted, self.answers), doubt=asked.doubt)
        return Done(raised.summary, raised.value, space_id=asked.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> ShowAsItIs:
        from jess.commands.effects.examples import example_card  # noqa: PLC0415 - examples use the commands

        return cls(decision_id=(await example_card(session)).id, target=TargetState(version="another"))


async def show_as_it_is(work: Work, client: SecretsClient, decision_id: UUID) -> None:
    """Raises `EffectFailedError` when its target is gone or can't be read."""
    async with work.transaction() as session:
        card = await get_decision(session, decision_id)
        if card.state != DecisionState.OPEN:
            return
        asked, user_id = await asked_of(session, decision_id), card.user_id
    effect = asked.effect.build()
    target = await effect.read_target(Doing(work, client, user_id, ""))
    if target is None or (asked.target is not None and asked.target.version == target.version):
        return
    wanted = Wanted.by(asked.wanted().asker, effect.for_target(target), target)
    async with work.transaction() as session:
        questions = await questions_of(session, wanted)
    answers = await answers_to(work, client, questions)
    async with work.transaction() as session:
        show = ShowAsItIs(decision_id=decision_id, target=target, answers=answers)
        await execute(session, show, actor=Actor.JESS)
