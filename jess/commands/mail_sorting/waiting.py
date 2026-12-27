"""
The emails still to sort (tech §5.1). One is sorted once: its row in `sorted_emails` is written with what came of it.

One held back waits for your answer to its card: "Read it anyway" makes it one to sort again.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Select, exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.injection.checked import Verdict, verdicts_of
from jess.commands.mail_sorting.reading import EmailRead
from jess.db.connection_models import Connection
from jess.db.mail_models import EmailRow
from jess.db.mail_sorting_models import SortedEmail
from jess.db.user import require_user
from shared.sign_in_contract import Permission


def _of_accounts_on() -> Select[EmailRow]:
    query = select(EmailRow).join(Connection, Connection.id == EmailRow.connection_id)
    return query.where(Connection.mail, Connection.granted.contains([Permission.MAIL_READ.value]), ~EmailRow.sent)


async def accounts_waiting(session: AsyncSession) -> set[UUID]:
    """The accounts with an email to sort."""
    new = _of_accounts_on().where(~exists().where(SortedEmail.email_id == EmailRow.id))
    accounts = set((await session.execute(new.with_only_columns(EmailRow.connection_id).distinct())).scalars())
    return accounts | {each.connection_id for each in await _let_in(session)}


async def to_sort(session: AsyncSession, connection_id: UUID, at_most: int) -> list[EmailRow]:
    """The oldest first, so that a thread is read as it was written."""
    new = _of_accounts_on().where(
        EmailRow.connection_id == connection_id, ~exists().where(SortedEmail.email_id == EmailRow.id)
    )
    rows = list((await session.execute(new.order_by(EmailRow.at, EmailRow.id).limit(at_most))).scalars())
    let_in = [each for each in await _let_in(session) if each.connection_id == connection_id]
    return [*let_in, *rows][:at_most]


async def _let_in(session: AsyncSession) -> list[EmailRow]:
    """Held back before, and you said to read them anyway."""
    held = _of_accounts_on().join(SortedEmail, SortedEmail.email_id == EmailRow.id).add_columns(SortedEmail.digest)
    held = held.where(SortedEmail.outcome == "held_back").order_by(EmailRow.at)
    rows = [(email, digest) for email, digest in await session.execute(held)]
    known = await verdicts_of(session, {digest for _, digest in rows if digest is not None})
    return [email for email, digest in rows if digest is not None and known.get(digest) is Verdict.CLEAR]


async def note_sorted(  # noqa: PLR0913 - what is kept of it
    session: AsyncSession,
    email_id: UUID,
    now: datetime,
    outcome: str,
    *,
    read: EmailRead | None = None,
    label: str | None = None,
    digest: str | None = None,
) -> bool:
    """Whether it was still to sort. `label`: one of yours, by the provider's id."""
    values = {"outcome": outcome, "digest": digest, "sorted_at": now}
    if read is not None:
        values |= {"needs_you": read.needs_user, "calls_for": sorted({each.value for each in read.calls_for})}
        values |= {"back_on": read.back_on}
        values |= {"archive": read.archive and not read.needs_user, "label": label}
    row = insert(SortedEmail).values(email_id=email_id, user_id=await require_user(session), **values)
    again = row.on_conflict_do_update(
        index_elements=[SortedEmail.email_id], set_=values, where=SortedEmail.outcome == "held_back"
    )
    return (await session.execute(again.returning(SortedEmail.email_id))).first() is not None
