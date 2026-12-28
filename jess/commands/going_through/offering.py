"""
The card "Go through it?" (features §5b): for a thread that the sorting of new mail says is about several things.

A no is final for that thread until it grows: the card is raised with its last email, and never twice with the same.
"""

from typing import Any, override
from uuid import UUID

from sqlalchemy import any_, exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ConfirmAnswer, ConfirmPayload, Template
from jess.commands.decisions.views import Answered, DecisionState, DecisionView, get_decision
from jess.commands.effects.emails import ThreadRef
from jess.commands.going_through.starting import ThreadNotFoundError, go_through_thread
from jess.commands.layer import Actor, Command, Executed, execute
from jess.commands.secrets.client import SecretsClient
from jess.db.mail_models import EmailRow
from jess.db.models import Decision
from jess.db.source_models import SourceReview, SourceRow
from jess.jobs import defer, job

KIND = "sources.offer"
_SUBJECT = 80


def _matter(thread: ThreadRef) -> str:
    return f"{KIND}:{thread.connection_id}:{thread.thread_id}"


async def offer_to_go_through(session: AsyncSession, email: EmailRow) -> None:
    """In the run that sorts the mail. None for a thread under way, or that goes by its label already."""
    thread = ThreadRef(connection_id=email.connection_id, thread_id=email.thread_id)
    asked = exists().where(
        SourceReview.source_id == SourceRow.id,
        SourceRow.connection_id == thread.connection_id,
        SourceRow.external_id == thread.thread_id,
        SourceReview.labelled | (SourceReview.state == "waiting") | (email.external_id == any_(SourceReview.emails)),
    )
    if (await session.execute(select(asked))).scalar_one():
        return
    subject = " ".join(email.subject.split())
    called = f' "{subject[:_SUBJECT]}"' if subject else ""
    card = RaiseDecision(
        kind=KIND,
        matter_key=_matter(thread),
        material=email.external_id[:200],
        payload=ConfirmPayload(
            title=f"Go through the emails{called}?",
            line="They are about several things. I can match each to what you have, and show you all of it on one card.",
            yes_label="Go through them",
            no_label="No need",
        ),
        about=thread.model_dump(mode="json"),
    )
    await execute(session, card, actor=Actor.JESS)


async def close_offer(session: AsyncSession, thread: ThreadRef) -> None:
    """In the command that ends going through it: nothing is left to ask."""
    query = select(Decision).where(Decision.matter_key == _matter(thread), Decision.state == DecisionState.OPEN)
    for row in (await session.execute(query.with_for_update())).scalars().all():
        await close(session, row, DecisionState.DISMISSED, None)


class Offer(DecisionKind):
    name = KIND
    template = Template.CONFIRM
    undated = "The thread stays where it is, to go through at any time"

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        return None

    @override
    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:
        yes = isinstance(answer, ConfirmAnswer) and answer.confirmed
        return "Going through them. What I find comes on one card" if yes else "I leave them as they are"

    @override
    async def carry_out(
        self, session: AsyncSession, client: SecretsClient, card: DecisionView, answer: AnyAnswer
    ) -> Executed[Answered] | None:
        """Once the answer is kept: undone before it starts, it doesn't."""
        if isinstance(answer, ConfirmAnswer) and answer.confirmed:
            await defer(session, start_accepted, decision_id=str(card.id))
        return None


register_kind(Offer())


@job(name="sources.start_accepted")
async def start_accepted(session: AsyncSession, decision_id: str) -> None:
    card = await get_decision(session, UUID(decision_id))
    if card.state != DecisionState.ANSWERED or not (card.answer or {}).get("confirmed"):
        return
    try:
        await go_through_thread(session, ThreadRef.model_validate(card.about))
    except ThreadNotFoundError:
        # The account was removed since
        return
