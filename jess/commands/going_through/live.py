"""
A thread read live for a tool (tech §2.9): from its account each time, so its text is in no table.

A passage whose words are those of a topic found before is given as that topic, whose it is with it; the hash says that
the words are the same. Anything else is the thread's as a whole.
"""

import asyncio
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.emails import ThreadRef
from jess.commands.going_through.cutting import digest_of
from jess.commands.going_through.parts import Part, files_of, parts_of
from jess.commands.going_through.starting import find_thread
from jess.commands.layer import CommandError
from jess.commands.mail.opening import open_mail
from jess.commands.runs.leases import HeldRun
from jess.commands.sources.views import SourcePassage
from jess.db.connection_models import Connection
from jess.db.source_models import SourceSegment
from jess.providers.mail import MailProvider, Thread
from jess.providers.problems import ProviderError
from jess.providers.registry import thread_page
from shared.core.logging import get_logger
from shared.sign_in_contract import Permission, Provider

# Emails found in each account, and the threads of theirs that are read
_FOUND, _READ = 10, 3
_WORD = re.compile(r"\w{3,}")


class ThreadPassage(BaseModel):
    """A passage of a thread, as it is in the mailbox now: always someone else's words."""

    thread: ThreadRef
    name: str
    position: int
    label: str
    text: str
    # To the thread in the mailbox, to show the user
    link: str
    untrusted: bool = True


type Quoted = SourcePassage | ThreadPassage


class MailboxError(CommandError):
    code = "mailbox"

    def __init__(self) -> None:
        super().__init__("The mailbox isn't answering now")


class ThreadGoneError(CommandError):
    code = "thread_gone"

    def __init__(self) -> None:
        super().__init__("This conversation isn't in the mailbox any more, or its account was removed")


@dataclass(frozen=True)
class _Known:
    """What is known of a thread beside its text."""

    ref: ThreadRef
    link: str
    name: str
    source_id: UUID | None
    topics: Sequence[SourceSegment]


async def _known(session: AsyncSession, ref: ThreadRef, name: str) -> _Known:
    query = select(Connection.provider, Connection.name).where(Connection.id == ref.connection_id)
    if (account := (await session.execute(query)).one_or_none()) is None:
        raise ThreadGoneError
    link, source = thread_page(Provider(account.provider), ref.thread_id, account.name), await find_thread(session, ref)
    topics: Sequence[SourceSegment] = ()
    if source is not None:
        of_it = select(SourceSegment).where(SourceSegment.source_id == source.id, SourceSegment.part.is_not(None))
        topics = (await session.execute(of_it.order_by(SourceSegment.start))).scalars().all()
    return _Known(ref, link, name, source.id if source else None, topics)


def _quoted(known: _Known, parts: Sequence[Part], first: int = 0) -> list[Quoted]:
    """Each passage, in as many pieces as it has topics. Those of one passage share its position."""
    found: list[Quoted] = []
    for part in parts:
        topics = [
            each
            for each in known.topics
            if each.part == part.id and digest_of(part.text[each.start : each.end]) == each.digest
        ]
        for passage in part.passages:
            within = [each for each in topics if passage.start <= each.start and each.end <= passage.end]
            for topic, start, end in _pieces(passage.start, passage.end, within):
                if text := part.text[start:end].strip():
                    found.append(_quote(known, topic, part.label, text, first))
            first += 1
    return found


def _pieces(start: int, end: int, topics: Sequence[SourceSegment]) -> Iterator[tuple[SourceSegment | None, int, int]]:
    for topic in topics:
        if topic.start < start:
            continue
        yield None, start, topic.start
        yield topic, topic.start, topic.end
        start = topic.end
    yield None, start, end


def _quote(known: _Known, topic: SourceSegment | None, label: str, text: str, position: int) -> Quoted:
    shared = {"name": known.name, "position": position, "label": label, "text": text, "link": known.link}
    if topic is None or known.source_id is None:
        return ThreadPassage(thread=known.ref, **shared)
    return SourcePassage(source_id=known.source_id, passage_id=topic.id, **shared)


def _name(thread: Thread) -> str:
    return thread.emails[0].headers.subject


async def read_live(held: HeldRun, ref: ThreadRef, position: int, limit: int) -> tuple[list[Quoted], int | None]:
    """Some of its passages, its emails first and then their files, which are read once reached; and where the rest is."""
    try:
        async with held.record.transaction() as session:
            mail = await open_mail(session, held.client, ref.connection_id)
        if (thread := await mail.read_thread(ref.thread_id)) is None:
            raise ThreadGoneError
        parts = parts_of(thread)
        files = sum(len(each.passages) for each in parts) < position + limit
        if files:
            for email, part in zip(thread.emails, tuple(parts), strict=True):
                parts += await files_of(mail, email, part.label)
    except ProviderError as error:
        raise MailboxError from error
    async with held.record.transaction() as session:
        known = await _known(session, ref, _name(thread))
    last, count = position + limit, sum(len(each.passages) for each in parts)
    shown = [each for each in _quoted(known, parts) if position <= each.position < last]
    unread = not files and any(each.attachments for each in thread.emails)
    return shown, last if last < count or unread else None


async def search_live(held: HeldRun, words: str, limit: int) -> tuple[list[Quoted], int]:
    """What the mailboxes' own search finds, with the passages that say it; and how many mailboxes didn't answer."""
    query = select(Connection.id).where(Connection.mail, Connection.granted.contains([Permission.MAIL_READ.value]))
    async with held.record.transaction() as session:
        accounts = (await session.execute(query.order_by(Connection.id))).scalars().all()
    found: list[Quoted] = []
    unanswered = 0
    for connection_id in accounts:
        try:
            async with held.record.transaction() as session:
                mail = await open_mail(session, held.client, connection_id)
            found += await _search_one(held, mail, connection_id, words)
        except ProviderError as error:
            # The files and the other accounts are still worth an answer
            get_logger().warning("A mailbox could not be searched", problem=str(error.problem))
            unanswered += 1
    asked = _said(words)
    best = sorted(found, key=lambda each: -len(asked & _said(each.text)))
    return best[:limit], unanswered


async def _search_one(held: HeldRun, mail: MailProvider, connection_id: UUID, words: str) -> list[Quoted]:
    headers = await mail.search(words, _FOUND)
    ids = list(dict.fromkeys(each.ref.thread_id for each in headers))[:_READ]
    threads = await asyncio.gather(*(mail.read_thread(each) for each in ids))
    asked, found = _said(words), list[Quoted]()
    async with held.record.transaction() as session:
        for thread in threads:
            if thread is None:
                continue
            ref = ThreadRef(connection_id=connection_id, thread_id=thread.external_id)
            passages = _quoted(await _known(session, ref, _name(thread)), parts_of(thread))
            # Found by its people or a file: how it begins
            found += [each for each in passages if asked & _said(each.text)] or passages[:1]
    return found


def _said(text: str) -> set[str]:
    return set(_WORD.findall(text.casefold()))
