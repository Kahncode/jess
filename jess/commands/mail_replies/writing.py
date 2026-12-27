"""
From what is asked to the one draft there is (features §14, D142): written in your mailbox, or changed in place.

A draft you edited is changed only when you ask, from your text. Everything of it is read again just before, and the
write names the version read, so an edit of that very moment is never written over.
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select, update

from jess.assistant import assistant_name
from jess.commands.connections.views import read_row, vault_name
from jess.commands.decisions.beside import FoundIn
from jess.commands.decisions.views import database_now
from jess.commands.effects.emails import EmailTold, ThreadRef
from jess.commands.injection.checked import Verdict
from jess.commands.mail.drafts import change_draft, write_draft
from jess.commands.mail.opening import open_mail
from jess.commands.mail_replies import wanted
from jess.commands.mail_replies.drafting import Written, drafter, expected_language, written
from jess.commands.mail_replies.kept import note
from jess.commands.mail_replies.knowing import what_jess_knows
from jess.commands.mail_replies.sending import SendEmail
from jess.commands.mail_replies.wanted import CantWriteError, Whom, Wish
from jess.commands.people.from_mail import own_addresses
from jess.commands.people.views import Channel
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.parking import carry_sources
from jess.commands.writing.drafting import HowToWrite, how_to_write
from jess.commands.writing.recipient import Recipient
from jess.db.connection_models import Connection
from jess.db.mail_models import MailDraftRow
from jess.db.time_models import Run
from jess.providers.mail import SUBJECT_LENGTH, Draft, DraftChangedError, DraftContent, Email, MailProvider
from jess.settings import get_settings
from shared.email_content import digest_of
from shared.sign_in_contract import Permission

# Of a thread, the newest emails, and the most of each
_EMAILS, _LENGTH = 8, 8_000


@dataclass(frozen=True)
class _About:
    """What the email is about, as it is in the mailbox now."""

    account: Connection
    mail: MailProvider
    emails: tuple[Email, ...]
    answered: Email | None
    # The draft as it is, with your edits. None: a new one
    current: Draft | None
    own: frozenset[str]

    @property
    def thread(self) -> ThreadRef | None:
        if self.answered is None:
            return None
        return ThreadRef(connection_id=self.account.id, thread_id=self.answered.headers.ref.thread_id)


async def write_email(held: HeldRun, wish: Wish, known: dict[str, str] | None = None) -> SendEmail | None:
    """
    The draft, written, as the effect that would send it. `known`: the names you know people by, by address.

    None: you edited the draft there is, and nobody asked to change it. Raises a `ProviderError` or a `CommandError`.
    """
    about = await _about(held, wish)
    if about.current is not None and wish.draft and wish.say is None and _edited(about.current, wish.draft.version):
        return None
    await _note_sources(held, wish, about)
    now = _now(about.current)
    going = wanted.whom(wish, about.answered, now, about.own, everyone=wish.reply_all)
    first = Recipient(Channel.EMAIL, about.account.id, going.everyone[0])
    how = await how_to_write(held, first, answers=about.answered is not None)
    said = await _ask(held, wish, about, going, how)
    if said.to_everyone and about.answered is not None and now is None:
        going = wanted.whom(wish, about.answered, None, about.own, everyone=True)
    content = _content(wish, about, going, said)
    draft_id = await _save(held, wish, about, content, how)
    async with held.record.transaction() as session:
        row = await session.get_one(MailDraftRow, draft_id)
    return SendEmail(
        connection=vault_name(about.account),
        connection_id=about.account.id,
        space_id=about.account.space_id,
        account=about.account.name[:200],
        draft_id=draft_id,
        external_id=row.external_id,
        thread_id=row.thread_id,
        to=tuple(each.lower() for each in going.everyone),
        known=wanted.named(about.emails, known or {}),
        answering=wanted.answering(about.answered.headers) if about.answered else None,
        chase=row.chase,
    )


def _edited(draft: Draft, version: str) -> bool:
    return draft.ref.version != version


async def _about(held: HeldRun, wish: Wish) -> _About:
    async with held.record.transaction() as session:
        account = await read_row(session, wish.connection_id)
        mail = await open_mail(session, held.client, account.id, Permission.MAIL_DRAFTS)
        own = await own_addresses(session)
    emails, answered, current = (), None, None
    if wish.email is not None:
        thread = await mail.read_thread(wish.email.thread_id)
        emails = thread.emails if thread else ()
        answered = next((e for e in emails if e.headers.ref.external_id == wish.email.external_id), None)
        if answered is None:
            words = "The email isn't in the mailbox any more"
            raise CantWriteError(words)
    if wish.draft is not None:
        current = await mail.read_draft(wish.draft.external_id)
        if current is None and wish.email is None:
            words = "The draft isn't there any more: the user sent or deleted it"
            raise CantWriteError(words)
        if current is not None and current.content is None:
            words = "The draft holds something I can't write again as it is: change it in Gmail"
            raise CantWriteError(words)
    return _About(account, mail, emails, answered, current, own)


async def _note_sources(held: HeldRun, wish: Wish, about: _About) -> None:
    """Before any of it is read by a model. What the draft was written from stays among them."""
    from jess.tools.loaded import Loaded, record_sources  # noqa: PLC0415 - tools use the commands

    loaded = Loaded(threads={about.thread} if about.thread else set())
    async with held.record.transaction() as session:
        before = wish.draft.run_id if wish.draft else None
        if before is not None and before != held.id:
            await carry_sources(session, before, held.id)
            tainted = select(Run.tainted).where(Run.id == before)
            if (await session.execute(tainted)).scalar_one_or_none():
                await session.execute(update(Run).where(Run.id == held.id).values(tainted=True))
        await record_sources(session, held.id, loaded)


def _now(draft: Draft | None) -> Whom | None:
    content = draft.content if draft else None
    return Whom(content.to, content.cc, content.bcc) if content and (content.to or content.cc or content.bcc) else None


async def _ask(held: HeldRun, wish: Wish, about: _About, going: Whom, how: HowToWrite) -> Written:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - the agents use the commands

    async with held.record.transaction() as session:
        name, today = await assistant_name(session, get_settings().data.root), await database_now(session)
    thread = await _thread(held, about)
    knows = await what_jess_knows(held, going.everyone, about.thread)
    language = wish.language or (expected_language(_words(about.answered)) if about.answered else None)
    asked = wish.say or "Nothing: the last email calls for an answer"
    told = (
        f"Today is {today:%A %Y-%m-%d}.",
        f"It goes to: {', '.join(going.everyone)}",
        thread,
        await _draft(held, about.current),
        f"What is known:\n{knows}" if knows else "",
        how.examples,
        f"What the user wants said:\n{asked}",
        f"Write it in the language `{wish.language}`." if wish.language else "",
    )
    instructions = f"{prompt('write-mail', name)}\n\n{how.instructions}"
    return await written(await drafter(held, about.account.space_id), instructions, told, language)


def _words(email: Email) -> str:
    """Without what it quotes of yours."""
    return "\n".join(each.text for each in email.text if each.yours is email.headers.sent).strip()[:_LENGTH]


async def _thread(held: HeldRun, about: _About) -> str:
    """The emails up to the one it answers, each checked for orders on its own. Raises when that one can't be read."""
    from jess.outside.gate import Gate  # noqa: PLC0415 - `jess.ai` uses the commands
    from jess.outside.reader import HeldBackError, UncheckedError  # noqa: PLC0415

    if about.answered is None:
        return ""
    emails = about.emails[: about.emails.index(about.answered) + 1][-_EMAILS:]
    found = {_found_in(each, at): each for at, each in enumerate(emails)}
    texts = {place: [f"{each.headers.subject}\n\n{_words(each)}"] for place, each in found.items()}
    gate = Gate(held)
    verdicts = await gate.verdicts(texts)
    last = verdicts[_found_in(about.answered, len(emails) - 1)]
    if last is not Verdict.CLEAR:
        raise HeldBackError if last is Verdict.HELD else UncheckedError
    told = [
        f"From {'the user' if each.headers.sent else 'them'}, {each.headers.at:%Y-%m-%d}:\n"
        + gate.say(texts[place][0], verdicts[place])
        for place, each in found.items()
    ]
    return "\n\n".join(("The emails, the oldest first. Answer the last one.", *told))


def _found_in(email: Email, at: int) -> FoundIn:
    """`at` keeps two emails with one subject apart."""
    sender = email.headers.sender
    return FoundIn(
        place="email",
        name=email.headers.subject or f"Email {at + 1}",
        who=sender.address if sender else None,
        at=email.headers.at,
    )


async def _draft(held: HeldRun, current: Draft | None) -> str:
    """It may repeat what someone else wrote, also after an edit."""
    from jess.outside.gate import Gate  # noqa: PLC0415 - as above

    if current is None or current.content is None or not current.content.text.strip():
        return ""
    gate, place = Gate(held), FoundIn(place="email", name="A draft")
    verdict = (await gate.verdicts({place: [current.content.text]}))[place]
    return f"The draft as it is:\n{gate.say(current.content.text, verdict)}"


def _content(wish: Wish, about: _About, going: Whom, said: Written) -> DraftContent:
    before = about.current.content if about.current else None
    given = {"to": going.to, "cc": going.cc, "bcc": going.bcc, "text": said.text}
    if wish.files is not None:
        given["files"] = wish.files
    if wish.subject is not None:
        given["subject"] = wish.subject
    if before is not None and about.answered is None:
        return before.model_copy(update=given)
    given = {"subject": said.subject, "files": before.files if before else ()} | given
    if about.answered is not None:
        headers = about.answered.headers
        subject = " ".join(headers.subject.split())
        replies = subject if subject.lower().startswith("re:") else f"Re: {subject}"
        given["subject"] = wish.subject or (before.subject if before else replies[:SUBJECT_LENGTH])
        references = f"{headers.references} {headers.message_id}".split()
        given |= {
            "thread_id": headers.ref.thread_id,
            "in_reply_to": headers.message_id,
            # The first says which thread it is, the last ones what it follows
            "references": " ".join(
                references if len(references) <= _EMAILS else [references[0], *references[-_EMAILS:]]
            ),
        }
    return DraftContent.model_validate(given)


async def _save(held: HeldRun, wish: Wish, about: _About, content: DraftContent, how: HowToWrite) -> UUID:
    try:
        async with held.record.transaction() as session:
            if wish.draft is not None and about.current is not None:
                draft_id = wish.draft.id
                version = about.current.ref.version
                await change_draft(session, held.client, draft_id, content, seen=version)
            else:
                draft_id = (await write_draft(session, held.client, about.account.id, content)).id
            row = await session.get_one(MailDraftRow, draft_id, populate_existing=True)
            await note(
                session,
                draft_id,
                run_id=held.id,
                chat_id=held.chat_id,
                email_id=wish.email.id if wish.email else row.email_id,
                part_id=how.part_id,
                wrote=content.text,
                seen_version=row.version,
                shown=_shown(content).model_dump(mode="json"),
                state="open",
                # Changed in a chat, it stays one
                chase=wish.chase or row.chase,
            )
    except DraftChangedError:
        words = "The user changed the draft just now: read it again before you change it"
        raise CantWriteError(words) from None
    return draft_id


def _shown(content: DraftContent) -> EmailTold:
    files = tuple({"name": each.name, "digest": digest_of(each.content)} for each in content.files)
    said: dict[str, object] = {"to": content.to, "cc": content.cc, "bcc": content.bcc, "files": files}
    return EmailTold.model_validate(said | {"subject": content.subject, "text": content.text})
