"""About 30 emails you sent, spread over accounts, people and languages, as a run reads them to see how you write."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from jess.commands.writing.languages import language_of
from jess.commands.writing.recipient import your_words
from jess.providers.mail import Email, EmailRef, MailProvider

SAMPLE = 30
# Of an account: the newest listed, one of each thread, and how many of those are read to choose from
_LISTED, _READ = 300, 60
# A shorter one says little of how you write
_SHORTEST, _LONGEST = 40, 1_500


@dataclass(frozen=True)
class SentText:
    connection_id: UUID
    email: Email
    text: str
    # Everyone it was sent to, in lower case
    to: frozenset[str]
    language: str


async def read_sent(mail: MailProvider, connection_id: UUID, now: datetime) -> list[SentText]:
    """To choose from: without machines' emails, and what you quoted left out. Raises a `ProviderError`."""
    threads: dict[str, EmailRef] = {}
    for each in await mail.list_sent(now, None, _LISTED):
        threads.setdefault(each.thread_id, each)
    found: list[SentText] = []
    # Over all of them, not the latest alone: a busy week is often one matter with the same few people
    refs = list(threads.values())
    for ref in refs[:: max(1, len(refs) // _READ)][:_READ]:
        # One after the other: Google counts requests by the second
        email = await mail.read_email(ref.external_id)
        if email is None or not email.headers.sent or email.headers.automatic:
            continue
        if len(text := your_words(email)) >= _SHORTEST:
            to = frozenset(who.address.lower() for who in (*email.headers.to, *email.headers.cc))
            found.append(SentText(connection_id, email, text[:_LONGEST], to, language_of(text)))
    return found


def spread(found: Iterable[SentText], at_most: int = SAMPLE) -> list[SentText]:
    """Each account and language in turn, and in each, each person in turn: the newest first."""
    groups: defaultdict[tuple[UUID, str], defaultdict[frozenset[str], list[SentText]]]
    groups = defaultdict(lambda: defaultdict(list))
    for each in sorted(found, key=lambda one: one.email.headers.at, reverse=True):
        groups[each.connection_id, each.language][each.to].append(each)
    return _in_turn([_in_turn(list(by_person.values())) for by_person in groups.values()])[:at_most]


def _in_turn[T](rows: Sequence[Sequence[T]]) -> list[T]:
    """The first of each, then the second of each, and so on."""
    longest = max(map(len, rows), default=0)
    return [row[at] for at in range(longest) for row in rows if at < len(row)]
