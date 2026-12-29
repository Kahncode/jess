"""
The card of a draft (features §14, D142): to approve its sending, or where the account sends nothing, to open it in Gmail.

A draft that Jess may not send, or can't show whole, stays one: its card is no approval, says the same warnings, and
closes once you sent it or said what to do with it.
"""

import hashlib
from typing import Any, Self
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.views import read_row, vault_name
from jess.commands.decisions.asked import asked_in
from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.message import MessageBeside, MessageShown
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ConfirmAnswer, ConfirmPayload, Template
from jess.commands.decisions.views import DecisionState, DecisionView, database_now, get_decision
from jess.commands.effects.actions import Doing, EffectRef
from jess.commands.effects.approving import asked_of
from jess.commands.effects.cards import matter_named
from jess.commands.effects.checking import answers_to, questions_of, said_of
from jess.commands.effects.deciding import Asker, Wanted, asker_of
from jess.commands.effects.doing import Acted, act
from jess.commands.effects.emails import EmailTold
from jess.commands.effects.recipients.saying import journal_lines
from jess.commands.effects.requesting import RequestEffect
from jess.commands.effects.reshowing import show_as_it_is
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.mail.opening import signed_in_for
from jess.commands.mail_replies.kept import draft_row
from jess.commands.mail_replies.sending import WAIT_A_WEEK, CantSendError, SendEmail
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.parking import UNDO_FOR
from jess.commands.secrets.client import SecretsClient
from jess.db.mail_models import MailDraftRow
from jess.db.models import Decision
from jess.jobs import Work
from jess.providers.problems import PermissionMissingError
from jess.providers.registry import mail_page
from shared.mail_contract import SEND_MAIL
from shared.sign_in_contract import Permission, Provider

MATTER = "mail.draft:"
_TITLE = 120


async def offer(held: HeldRun, effect: SendEmail) -> Acted:
    """Send it, or ask you, as your rules say; or show it, for you to send. A `ProviderError` when the account can't be used."""
    async with held.record.transaction() as session:
        may_send = await sends(session, held.client, effect.connection_id)
    if may_send:
        try:
            return await act(held.work(frozenset({RequestEffect.command})), held.client, effect)
        except CantSendError:
            pass
    async with held.work().transaction() as session:
        asker = await asker_of(session)
    card = await show_draft(held.work(frozenset({RaiseDecision.command})), held.client, effect, asker)
    return Acted("asked", effect.title(), card=card)


async def sends(session: AsyncSession, client: SecretsClient, connection_id: UUID) -> bool:
    try:
        await signed_in_for(session, client, connection_id, Permission.MAIL_SEND)
    except PermissionMissingError:
        return False
    return True


async def show_draft(work: Work, client: SecretsClient, effect: SendEmail, asker: Asker) -> DecisionView | None:
    """Raise its card, or have it say what the draft says now."""
    assert work.user_id is not None  # noqa: S101 - a draft is someone's
    version = ""
    try:
        target = await effect.read_target(Doing(work, client, work.user_id, ""))
        wanted = Wanted.by(asker, effect.for_target(target), target)
        version = wanted.claim.version or ""
        async with work.transaction() as session:
            questions = await questions_of(session, wanted)
        answers = await answers_to(work, client, questions)
        async with work.transaction() as session:
            said = await said_of(session, wanted, answers)
        warnings, shown = [*said.warnings, *journal_lines(said.checked)], wanted.effect
    except CantSendError as error:
        warnings, shown = [str(error)], effect
    assert isinstance(shown, SendEmail)  # noqa: S101 - as it was given
    title = _title(shown)
    material = hashlib.sha256("\n".join((version, title, *warnings)).encode()).hexdigest()
    payload = ConfirmPayload(
        title=title,
        line="\n\n".join(warnings) or None,
        yes_label="Keep it in Gmail",
        no_label=WAIT_A_WEEK if effect.chase else "No reply needed" if effect.answering else "Delete the draft",
    )
    about = {"draft_id": str(effect.draft_id), "effect": EffectRef.of(effect).model_dump(mode="json")}
    raised = RaiseDecision(
        kind=KIND.name, matter_key=f"{MATTER}{effect.draft_id}", material=material, payload=payload, about=about
    )
    async with work.transaction() as session:
        return (await execute(session, raised, actor=Actor.JESS)).value


def _title(effect: SendEmail) -> str:
    """Whom it goes to is said beside, whole."""
    whom = f" to {effect.to[0]}" if effect.to else ""
    what = "reply" if effect.answering else "email"
    said = f"Your {what}{whom} is in Gmail"
    return said if len(said) <= _TITLE else f"Your {what} is in Gmail"


class DraftKind(DecisionKind):
    """No approval: Jess can't send it. A yes leaves it to you, and a no takes it away (`following`)."""

    name = "mail.draft"
    template = Template.CONFIRM
    stays = True
    undated = "The draft waits, and nothing is sent until you say so"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:  # noqa: ARG002
        keep = isinstance(answer, ConfirmAnswer) and answer.confirmed
        if not keep and card.payload.template is Template.CONFIRM and card.payload.no_label == WAIT_A_WEEK:
            return "I'll ask you again in a week"
        return "It stays in Gmail, for you to send" if keep else "Deleting the draft, unless you edited it"

    async def held(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> int:  # noqa: ARG002
        return int(UNDO_FOR.total_seconds())

    async def beside(self, session: AsyncSession, card: DecisionView) -> MessageBeside | None:
        row = await draft_row(session, UUID(card.matter_key.removeprefix(MATTER)))
        if row is None or row.shown is None:
            return None
        told = EmailTold.model_validate(row.shown)
        address = (await read_row(session, row.connection_id)).name
        return MessageBeside(
            asked=await asked_in(session, row.run_id, row.chat_id),
            email_id=row.email_id,
            message=MessageShown(
                draft_id=row.id,
                to=list(told.to),
                cc=list(told.cc),
                bcc=list(told.bcc),
                subject=told.subject,
                text=told.text,
                files=[each.name for each in told.files],
                account=address,
                link=mail_page(Provider.GOOGLE, row.thread_id, address),
            ),
        )


KIND = register_kind(DraftKind())


class CloseCards(Command[None]):
    """What they ask was settled elsewhere, as in Gmail: it is no answer of yours to anything."""

    command = "mail.close_cards"
    apart = True
    final = True
    decision_ids: tuple[UUID, ...]

    async def apply(self, session: AsyncSession) -> Done[None]:
        for decision_id in self.decision_ids:
            card = await get_decision(session, decision_id, lock=True)
            if card.state == DecisionState.OPEN:
                await close(session, card, DecisionState.DISMISSED, None)
        return Done("Settled in the mailbox", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.decisions.examples import example_question  # noqa: PLC0415 - examples raise cards

        card = (await execute(session, await example_question(session), actor=Actor.JESS)).value
        assert card is not None  # noqa: S101 - a new matter is always raised
        return cls(decision_ids=(card.id,))


async def answered(session: AsyncSession, draft_id: UUID) -> UUID | None:
    """The card on which you said what to do with it, once Undo is no longer offered."""
    query = select(Decision).where(Decision.matter_key == f"{MATTER}{draft_id}").order_by(Decision.id.desc()).limit(1)
    card, now = (await session.execute(query)).scalar_one_or_none(), await database_now(session)
    if card is None or card.state != DecisionState.ANSWERED or card.answered_at is None:
        return None
    return card.id if card.answered_at + UNDO_FOR <= now else None


async def cards_of(session: AsyncSession, row: MailDraftRow, *, lock: bool = True) -> list[Decision]:
    """Its open cards."""
    connection = vault_name(await read_row(session, row.connection_id))
    matters = [f"{MATTER}{row.id}", matter_named(connection, SEND_MAIL, f"draft:{row.id}")]
    query = select(Decision).where(Decision.matter_key.in_(matters), Decision.state == DecisionState.OPEN)
    return list((await session.execute(query.with_for_update() if lock else query)).scalars())


async def close_cards(session: AsyncSession, row: MailDraftRow) -> None:
    if cards := await cards_of(session, row):
        await execute(session, CloseCards(decision_ids=tuple(each.id for each in cards)), actor=Actor.JESS)


async def refresh_cards(work: Work, client: SecretsClient, row: MailDraftRow) -> None:
    """After an edit of yours."""
    async with work.transaction() as session:
        cards = [(each.id, each.kind, each.about) for each in await cards_of(session, row)]
    for decision_id, kind, about in cards:
        if kind == KIND.name and about:
            effect = EffectRef.model_validate(about["effect"]).build()
        else:
            try:
                await show_as_it_is(work, client, decision_id)
            except CantSendError:
                effect = await _instead(work, decision_id)
            else:
                continue
        assert isinstance(effect, SendEmail)  # noqa: S101 - a draft's cards are about nothing else
        await show_draft(work, client, effect, Asker(row.run_id, chat_id=row.chat_id, tainted=True))


async def _instead(work: Work, decision_id: UUID) -> object:
    """It can no longer be approved whole: its card gives way to the one of a draft you send."""
    async with work.transaction() as session:
        effect = (await asked_of(session, decision_id)).effect.build()
        await execute(session, CloseCards(decision_ids=(decision_id,)), actor=Actor.JESS)
    return effect
