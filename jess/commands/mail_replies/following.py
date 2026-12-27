"""
What becomes of Jess's drafts in your mailbox (features §14, D142), looked at each time it is read.

An edit is shown on the card. Sent or deleted there, the card closes. A send whose end nobody knew is looked for again,
and a draft Jess sent is taken away if it still is there. What you changed in one that left is learned from.
"""

from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.actions import Doing, EffectFailedError, EffectRef
from jess.commands.effects.emails import EmailTold
from jess.commands.effects.looking import is_there
from jess.commands.effects.uncertain import NotUncertainError, SettleEffect
from jess.commands.effects.uncertain import matter_of as uncertain_matter
from jess.commands.layer import Actor, execute
from jess.commands.mail.drafts import delete_draft
from jess.commands.mail.opening import open_mail
from jess.commands.mail_replies.kept import left_open, note, told
from jess.commands.mail_replies.learning import learn
from jess.commands.mail_replies.leaving import leave, let_go
from jess.commands.mail_replies.offering import CloseCards, answered, close_cards, refresh_cards
from jess.commands.runs.agents import queue_run
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.secrets.client import SecretsClient
from jess.db.decision_models import Decision
from jess.db.effect_models import EffectRow
from jess.db.mail_models import EmailRow, MailDraftRow
from jess.jobs import Work, defer, long_job
from jess.providers.mail import DraftChangedError, Email, MailProvider
from jess.providers.problems import ProviderError
from jess.settings import get_settings
from shared.core.logging import get_logger
from shared.email_content import EmailContent


async def follow_later(session: AsyncSession, connection_id: UUID) -> None:
    if await left_open(session, connection_id):
        await defer(session, follow_drafts, connection_id=str(connection_id))


@long_job(name="mail.follow_drafts")
async def follow_drafts(work: Work, connection_id: str) -> None:
    client = SecretsClient(get_settings().secrets)
    try:
        await follow(work, client, UUID(connection_id))
    finally:
        await client.close()


async def follow(work: Work, client: SecretsClient, connection_id: UUID) -> None:
    async with work.transaction() as session:
        rows = await left_open(session, connection_id)
        if not rows:
            return
        try:
            mail = await open_mail(session, client, connection_id)
        except ProviderError:
            return
    for row in rows:
        try:
            await (_after_sending if row.state == "sending" else _as_it_is)(work, client, mail, row)
        except (ProviderError, EffectFailedError) as error:
            # The next read of the mailbox looks again
            get_logger().info("A draft couldn't be followed", draft=str(row.id), error=type(error).__name__)


async def _as_it_is(work: Work, client: SecretsClient, mail: MailProvider, row: MailDraftRow) -> None:
    async with work.transaction() as session:
        card_id = await answered(session, row.id)
    if card_id is not None:
        await leave(work, client, row.id, card_id)
        return
    draft = await mail.read_draft(row.external_id)
    if draft is None:
        sent = await _sent_by_you(mail, row)
        async with work.transaction() as session:
            # Jess may have begun to send it since
            open_still = select(MailDraftRow.id).where(MailDraftRow.id == row.id, MailDraftRow.state == "open")
            if (await session.execute(open_still.with_for_update())).first() is None:
                return
            await close_cards(session, row)
            if sent is None:
                await let_go(session, row.id)
            else:
                await _left(session, row, _words(sent))
        return
    if draft.ref.version == row.seen_version:
        return
    async with work.transaction() as session:
        await note(session, row.id, shown=_shown(draft.email))
    await refresh_cards(work, client, row)
    # Last: cut short before, the card is brought up to date by the next look
    async with work.transaction() as session:
        await note(session, row.id, seen_version=draft.ref.version)


def _shown(email: EmailContent | None) -> dict[str, object] | None:
    return told(email).model_dump(mode="json") if email else None


async def _sent_by_you(mail: MailProvider, row: MailDraftRow) -> Email | None:
    """The email it became: the last you sent in its thread since it was written."""
    thread = await mail.read_thread(row.thread_id)
    sent = [e for e in thread.emails if e.headers.sent and e.headers.at >= row.created_at] if thread else []
    return sent[-1] if sent else None


def _words(email: Email) -> str:
    return "\n".join(each.text for each in email.text if each.yours).strip()


async def _after_sending(work: Work, client: SecretsClient, mail: MailProvider, row: MailDraftRow) -> None:
    async with work.transaction() as session:
        effect = await session.get(EffectRow, row.effect_id) if row.effect_id else None
    if effect is None or effect.state == "running":
        return
    state = effect.state
    if state == "uncertain" and effect.started_at is not None:
        built = EffectRef(action=effect.action, arguments=effect.arguments).build()
        if not await is_there(built, Doing(work, client, row.user_id, str(effect.id)), effect.started_at):
            return
        await _found(work, effect.id)
        state = "done"
    if state != "done":
        async with work.transaction() as session:
            await note(session, row.id, state="open", effect_id=None)
        return
    yours = EmailTold.model_validate(row.shown).text if row.shown else ""
    draft = await mail.read_draft(row.external_id)
    if draft is not None:
        yours = draft.email.text if draft.email else yours
        try:
            async with work.transaction() as session:
                await note(session, row.id, version=draft.ref.version)
                await delete_draft(session, client, row.id, keep_row=True)
        except DraftChangedError:
            return
    async with work.transaction() as session:
        await close_cards(session, row)
        await _left(session, row, yours)


async def _found(work: Work, effect_id: UUID) -> None:
    """It left after all: the card that asked you has nothing to ask any more."""
    async with work.transaction() as session:
        try:
            await execute(session, SettleEffect(effect_id=effect_id, happened=True), actor=Actor.JESS)
        except NotUncertainError:
            return
        cards = select(Decision.id).where(Decision.matter_key == uncertain_matter(effect_id), Decision.state == "open")
        if ids := tuple((await session.execute(cards)).scalars()):
            await execute(session, CloseCards(decision_ids=ids), actor=Actor.JESS)


async def _left(session: AsyncSession, row: MailDraftRow, yours: str) -> None:
    """It was sent. Its row stays, without its text, as what tells an email Jess sent from yours."""
    changed = bool(yours) and yours.split() != row.wrote.split()
    if not (changed and row.wrote and row.part_id):
        await note(session, row.id, state="sent", wrote="", shown=None)
        return
    run_id = await queue_run(session, learn, NewRun(RunKind.MODEL, "background", tainted=True))
    await note(session, row.id, state="sent", run_id=run_id, shown={"subject": "", "text": yours})


async def sent_by_jess(session: AsyncSession, connection_id: UUID, found: dict[str, str]) -> set[str]:
    """Of these emails, by id with their threads, those Jess sent: writing them isn't you getting in touch (D146)."""
    query = select(MailDraftRow.sent_id, MailDraftRow.thread_id, MailDraftRow.state).where(
        MailDraftRow.connection_id == connection_id,
        or_(MailDraftRow.sent_id.in_(found), MailDraftRow.state == "sending"),
    )
    rows = (await session.execute(query)).all()
    ids = {row.sent_id for row in rows}
    sending = {row.thread_id for row in rows if row.state == "sending"}
    return {each for each, thread in found.items() if each in ids or thread in sending}


async def mark_untrusted(session: AsyncSession, connection_id: UUID, sent: set[str]) -> None:
    """Their subjects aren't your own words."""
    mine = EmailRow.connection_id == connection_id, EmailRow.external_id.in_(sent)
    await session.execute(update(EmailRow).where(*mine).values(untrusted=True))
