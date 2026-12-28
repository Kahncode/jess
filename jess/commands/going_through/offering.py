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
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.thread import ThreadBeside
from jess.commands.decisions.views import Answered, DecisionState, DecisionView, get_decision
from jess.commands.effects.emails import ThreadRef
from jess.commands.going_through.starting import ThreadNotFoundError, go_through_thread
from jess.commands.layer import Actor, Command, Executed, execute
from jess.commands.secrets.client import SecretsClient
from jess.commands.wording import name_in_title
from jess.db.mail_models import EmailRow
from jess.db.models import Decision
from jess.db.source_models import SourceReview, SourceRow
from jess.jobs import defer, job

KIND = "sources.offer"
_GO = "go"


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
    subject = name_in_title(email.subject)
    called = f'"{subject}"' if subject else "these emails"
    card = RaiseDecision(
        kind=KIND,
        matter_key=_matter(thread),
        material=email.external_id[:200],
        payload=ChoosePayload(
            title=f"Go through {called} for you?",
            line="It is about several things. I would pull out what was decided and promised, and show you before"
            " adding anything.",
            options=[Option(key=_GO, label="Go through it", suggested=True), Option(key="leave", label="Leave it")],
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
    template = Template.CHOOSE
    undated = "The thread stays where it is, to go through at any time"

    @override
    async def beside(self, session: AsyncSession, card: DecisionView) -> ThreadBeside | None:
        connection_id, _, thread_id = card.matter_key.removeprefix(f"{KIND}:").partition(":")
        query = select(EmailRow).where(EmailRow.connection_id == UUID(connection_id), EmailRow.thread_id == thread_id)
        emails = (await session.execute(query.order_by(EmailRow.at))).scalars().all()
        if not emails:
            return None
        others = [each.sender_name or each.sender for each in emails if not each.sent]
        return ThreadBeside(
            people=list(dict.fromkeys(each for each in others if each)),
            emails=len(emails),
            first_at=emails[0].at,
            last_at=emails[-1].at,
        )

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        return None

    @override
    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:
        yes = isinstance(answer, ChooseAnswer) and answer.option == _GO
        return "Reading it. I'll show you what I find" if yes else "Left as it is"

    @override
    async def carry_out(
        self, session: AsyncSession, client: SecretsClient, card: DecisionView, answer: AnyAnswer
    ) -> Executed[Answered] | None:
        """Once the answer is kept: undone before it starts, it doesn't."""
        if isinstance(answer, ChooseAnswer) and answer.option == _GO:
            await defer(session, start_accepted, decision_id=str(card.id))
        return None


register_kind(Offer())


@job(name="sources.start_accepted")
async def start_accepted(session: AsyncSession, decision_id: str) -> None:
    card = await get_decision(session, UUID(decision_id))
    if card.state != DecisionState.ANSWERED or (card.answer or {}).get("option") != _GO:
        return
    try:
        await go_through_thread(session, ThreadRef.model_validate(card.about))
    except ThreadNotFoundError:
        # The account was removed since
        return
