"""
Sending a draft of Jess's (features §14, D142): an effect that holds all of it, exactly as it is in the mailbox.

The account, everyone it goes to, the subject, the text and the files are read from the draft itself, never from what a
run says of it, and `secrets` compares them with what leaves. Any edit makes another version, which asks again. It is
sent once: the draft is `sending` before anything leaves, and a send without an answer is looked for in Sent.
"""

from datetime import datetime
from typing import ClassVar
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.views import read_row
from jess.commands.decisions.templates import Fact, PlainText
from jess.commands.effects.actions import (
    Answering,
    Declared,
    Doing,
    Effect,
    EffectFailedError,
    Recipient,
    TargetState,
    register_effect,
)
from jess.commands.effects.emails import EmailTold, ThreadRef
from jess.commands.mail.opening import open_mail
from jess.commands.mail.organizing_effects import NoAnswerFromMailError
from jess.commands.mail_replies.kept import draft_row, note, told
from jess.commands.mail_replies.leaving import discard_later
from jess.providers.mail import Draft, DraftChangedError, MailProvider
from jess.providers.problems import PermissionMissingError, ProviderError, UnreachableError
from jess.providers.registry import mail_page
from jess.providers.writing import WriteError
from shared.core.logging import get_logger
from shared.effect_contract import Address
from shared.email_content import EmailContent, digest_of, parsed
from shared.mail_contract import SEND_MAIL, MailSend
from shared.secrets_contract import Connection
from shared.sign_in_contract import Permission, Provider

_VALUE, _TITLE = 200, 120
# Each on a line of its own, so all are on the card beside the account, the subject and the files
MOST_RECIPIENTS, MOST_FILES = 6, 3
# The no to an email that asks again
WAIT_A_WEEK = "Wait a week"


class CantSendError(EffectFailedError):
    """It stays a draft, for you to send."""

    code = "cant_send"


@register_effect
class SendEmail(Effect):
    action = SEND_MAIL
    provider: ClassVar[Provider | None] = Provider.GOOGLE
    does = "send emails"
    does_for = "email"
    goes_to = "This email goes to"
    happened, did_not = "It was sent", "It wasn't"
    yes_label, no_label = "Send it", "Don't send"
    can_look: ClassVar[bool] = True
    connection: Connection
    connection_id: UUID
    space_id: UUID
    account: PlainText
    # Of `mail_drafts`, and its id in the mailbox, which stays through every change
    draft_id: UUID
    external_id: str
    thread_id: str
    # Everyone it goes to, for its title: the draft itself says whom it is sent to
    to: tuple[Address, ...] = ()
    known: tuple[Recipient, ...] = ()
    answering: Answering | None = None
    # The address on the draft, and the one it goes to in its place, as you chose on the card
    instead: tuple[Address, Address] | None = None
    # It asks again after an email nobody answered (`jess.commands.mail_follow_ups`)
    chase: bool = False

    async def read_target(self, doing: Doing) -> TargetState | None:
        draft = await self._draft(await self._open(doing, Permission.MAIL_DRAFTS))
        email = self._readdressed(told(self._readable(draft)))
        return TargetState(version=draft.ref.version, facts=_lines(email), email=email)

    def for_target(self, target: TargetState | None) -> Effect:
        email = target.email if target else None
        return self.model_copy(update={"to": (*email.to, *email.cc, *email.bcc)}) if email else self

    def readdressed(self, old: str, new: str) -> Effect | None:
        return self.model_copy(update={"instead": (old, new)})

    def _readdressed(self, email: EmailTold) -> EmailTold:
        if self.instead is None:
            return email
        old, new = self.instead
        lists = {name: getattr(email, name) for name in ("to", "cc", "bcc")}
        changed = {name: tuple(new if one == old else one for one in each) for name, each in lists.items()}
        return email.model_copy(update=changed)

    def declare(self, target: TargetState | None) -> Declared:
        if target is None or target.email is None:
            words = "The draft can't be read"
            raise CantSendError(words)
        email = self._readdressed(target.email)
        names = {each.address: each.name for each in self.known}
        everyone = dict.fromkeys((*email.to, *email.cc, *email.bcc))
        return Declared(
            connection=self.connection,
            space_id=self.space_id,
            target=f"draft:{self.draft_id}",
            recipients=tuple(Recipient(address=each, name=names.get(each)) for each in everyone),
            text=f"{email.subject}\n\n{email.text}",
            answering=self.answering,
            thread=ThreadRef(connection_id=self.connection_id, thread_id=self.thread_id),
            files=tuple(each.name for each in email.files),
            reaches_others=True,
            undoable=False,
            asks=WAIT_A_WEEK if self.chase else None,
            send=self._sending(email),
        )

    def _sending(self, email: EmailTold) -> MailSend:
        return MailSend(
            draft=self.external_id,
            to=email.to,
            cc=email.cc,
            bcc=email.bcc,
            subject=email.subject,
            text=digest_of(email.text.encode()),
            html=email.html,
            files=email.files,
        )

    def title(self) -> str:
        others = len(self.to) - 1
        whom = f"{self.to[0][:_TITLE]}{f' and {others} more' if others else ''}" if self.to else "someone"
        if self.chase:
            return f"Ask {whom} again"
        return f"{'Reply' if self.answering else 'Send an email'} to {whom}"

    def facts(self, target: TargetState | None) -> list[Fact]:
        lines = _lines(self._readdressed(target.email)) if target and target.email else {}
        by_address = {each.address: str(each) for each in self.known}
        said = [Fact(label="From", value=self.account)]
        for label, value in lines.items():
            kind = label.partition(" ")[0]
            shown = by_address.get(value, value) if kind in {"To", "Cc", "Bcc"} else value
            said.append(Fact(label=kind, value=shown if len(shown) <= _VALUE else value))
        return said

    def for_checker(self, target: TargetState | None) -> list[Fact]:
        """Not its words, which may be someone else's."""
        email = target.email if target else None
        kind = "A reply" if self.answering else "A new email"
        return [Fact(label="Email", value=kind), Fact(label="Files", value=str(len(email.files) if email else 0))]

    def told(self, target: TargetState | None) -> EmailTold | None:
        return self._readdressed(target.email) if target and target.email else None

    def drafted(self) -> UUID | None:
        return self.draft_id

    async def page(self, session: AsyncSession) -> str | None:
        address = (await read_row(session, self.connection_id)).name
        return mail_page(Provider.GOOGLE, self.thread_id, address)

    async def _open(self, doing: Doing, needs: Permission) -> MailProvider:
        try:
            async with doing.work.outside_run().transaction() as session:
                return await open_mail(session, doing.client, self.connection_id, needs)
        except PermissionMissingError:
            words = "Sending is off for this account" if needs is Permission.MAIL_SEND else "Drafts are off for it"
        except ProviderError:
            words = "I can't use this mailbox now: look at the account in Connections"
        raise CantSendError(words)

    async def _draft(self, mail: MailProvider) -> Draft:
        try:
            draft = await mail.read_draft(self.external_id)
        except ProviderError:
            words = "The mailbox isn't answering now"
            raise EffectFailedError(words) from None
        if draft is None:
            words = "The draft isn't there any more: you sent or deleted it"
            raise EffectFailedError(words)
        return draft

    def _readable(self, draft: Draft) -> EmailContent:
        email = draft.email
        if email is None:
            words = "The draft has something I can't show you whole"
        elif not (everyone := {*email.to, *email.cc, *email.bcc}):
            words = "The draft goes to nobody yet"
        elif len(everyone) > MOST_RECIPIENTS or len(email.files) > MOST_FILES:
            words = "It goes to too many people, or with too many files, to show them all on a card"
        elif any(len(each) > _VALUE for each in (email.subject, *everyone, *(one.name for one in email.files))):
            words = "The draft has something too long to show you whole"
        else:
            return email
        words += ". Send it from Gmail"
        raise CantSendError(words)

    async def perform(self, doing: Doing) -> None:
        mail = await self._open(doing, Permission.MAIL_SEND)
        draft = await self._draft(mail)
        if draft.ref.version != doing.version:
            words = "You changed the draft just now"
            raise EffectFailedError(words)
        self._readable(draft)
        await self._begin(doing)
        try:
            sent = await mail.send(draft, self._raw(draft.raw))
        except UnreachableError:
            # It may have left: looked for in Sent, and never sent again
            raise NoAnswerFromMailError from None
        except (WriteError, ProviderError) as error:
            async with doing.work.outside_run().transaction() as session:
                await note(session, self.draft_id, state="open", effect_id=None)
            changed = isinstance(error, DraftChangedError)
            words = "You changed the draft just now" if changed else "Gmail or my own rules don't let me send it"
            raise EffectFailedError(words) from None
        await self._sent(doing, sent.external_id)

    def _raw(self, raw: bytes) -> bytes:
        if self.instead is None:
            return raw
        message = parsed(raw)
        old, new = self.instead
        for name in ("To", "Cc", "Bcc"):
            if (header := message[name]) is not None:
                addresses = [each.addr_spec for each in header.addresses]
                message.replace_header(name, ", ".join(new if each.lower() == old else each for each in addresses))
        return message.as_bytes()

    async def _begin(self, doing: Doing) -> None:
        async with doing.work.outside_run().transaction() as session:
            row = await draft_row(session, self.draft_id, lock=True)
            if row is None or row.state != "open":
                words = "It was sent already, or is being sent"
                raise EffectFailedError(words)
            await note(session, row.id, state="sending", effect_id=UUID(doing.key))

    async def _sent(self, doing: Doing, sent_id: str) -> None:
        """Whatever became of the run: it left. The draft is taken away, now or when the mailbox is next read."""
        work = doing.work.outside_run()
        async with work.transaction() as session:
            await note(session, self.draft_id, sent_id=sent_id)
        try:
            async with work.transaction() as session:
                client = doing.client.outside_run().without_effect()
                mail = await open_mail(session, client, self.connection_id, Permission.MAIL_DRAFTS)
            await mail.delete_draft(self.external_id, doing.version or "")
        except (ProviderError, WriteError) as error:
            get_logger().info("The draft of a sent email is still there", error=type(error).__name__)

    async def was_made(self, doing: Doing, since: datetime) -> bool:
        """In Sent: to the same people, with the same words, since it began."""
        async with doing.work.outside_run().transaction() as session:
            row = await draft_row(session, self.draft_id)
            mail = await open_mail(session, doing.client.without_effect(), self.connection_id)
        if row is None or row.state == "open":
            return False
        if row.sent_id is not None:
            return True
        draft = await mail.read_draft(self.external_id)
        thread = await mail.read_thread(self.thread_id)
        if draft is None or draft.email is None or thread is None:
            return False
        wanted = self._readdressed(told(draft.email))
        people = {*wanted.to, *wanted.cc}
        for each in thread.emails:
            headers = each.headers
            to = {one.address.lower() for one in (*headers.to, *headers.cc)}
            words = " ".join(" ".join(one.text for one in each.text).split())
            if headers.sent and headers.at >= since and to == people and words == " ".join(wanted.text.split()):
                await self._sent(doing, headers.ref.external_id)
                return True
        return False

    async def declined(self, session: AsyncSession, decision_id: UUID) -> None:
        await discard_later(session, self.draft_id, decision_id)


def _lines(email: EmailTold) -> dict[str, str]:
    """What the card says, one recipient a line. The label's number only keeps them apart."""
    lines = {
        f"{label} {at}" if at else label: each
        for label, addresses in (("To", email.to), ("Cc", email.cc), ("Bcc", email.bcc))
        for at, each in enumerate(addresses)
    }
    lines["Subject"] = email.subject or "No subject"
    return lines | {f"File {at}" if at else "File": each.name or "No name" for at, each in enumerate(email.files)}
