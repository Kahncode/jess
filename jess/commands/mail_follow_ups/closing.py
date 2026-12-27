"""
A task to answer an email, once you answered it (features §13): done, told in Activity with Undo.

Only your own email in its thread closes one, sent after the task was made, and only a task whose email asked for an
answer and nothing else. It is looked at as your email is found, once, so an undo stays. An event that ended closes
nothing.
"""

from collections.abc import Collection
from typing import Self
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.items.common import OPEN_STATUSES, ItemView, Status, get_item, quoted
from jess.commands.items.create import example_item
from jess.commands.items.lifecycle import Complete, OpenItemsError
from jess.commands.layer import Actor, Command, Done, execute
from jess.db.capture_models import CaptureThing
from jess.db.effect_models import EffectRow
from jess.db.item_models import Item
from jess.db.mail_models import EmailRow, MailDraftRow
from jess.db.mail_sorting_models import SortedEmail
from jess.db.series_models import Series


class CloseAnswered(Command[ItemView]):
    command = "mail.close_answered"
    item_id: UUID

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        item = await get_item(session, self.item_id)
        done = await Complete(item_id=item.id).apply(session)
        return Done(f"You answered the email, so {quoted(item.title)} is done", done.value, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(item_id=(await example_item(session, "Answer Ada")).id)


async def close_answered(session: AsyncSession, connection_id: UUID, found: Collection[str]) -> None:
    """`found`: the emails just kept, by the provider's ids."""
    asked, sent = aliased(EmailRow), aliased(EmailRow)
    # One a rule let Jess send, without your yes, is no answer of yours
    by_itself = exists().where(
        MailDraftRow.connection_id == sent.connection_id,
        MailDraftRow.thread_id == sent.thread_id,
        (MailDraftRow.sent_id == sent.external_id) | (MailDraftRow.state == "sending"),
        EffectRow.id == MailDraftRow.effect_id,
        EffectRow.allowed_by == "rule",
    )
    query = (
        select(Item.id)
        .join(CaptureThing, CaptureThing.item_id == Item.id)
        .join(SortedEmail, SortedEmail.capture_id == CaptureThing.capture_id)
        .join(asked, asked.id == SortedEmail.email_id)
        .join(sent, (sent.connection_id == asked.connection_id) & (sent.thread_id == asked.thread_id))
        .where(CaptureThing.answers, sent.sent, sent.connection_id == connection_id, sent.external_id.in_(found))
        .where(sent.at > Item.created_at, sent.at > asked.at, ~by_itself)
        .where(Item.status.in_(OPEN_STATUSES), Item.status != Status.WAITING, ~Item.jess_paused)
        .where(~exists().where(Series.item_id == Item.id, Series.stopped_at.is_(None)))
    )
    for item_id in (await session.execute(query.distinct())).scalars().all():
        try:
            async with session.begin_nested():
                await execute(session, CloseAnswered(item_id=item_id), actor=Actor.JESS)
        except OpenItemsError:
            # What is under it is still to do: you say when it is done
            continue
