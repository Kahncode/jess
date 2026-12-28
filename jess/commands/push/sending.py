"""
Sending a notification to a device (tech §3.12), through `secrets`, which encrypts it for that device alone.

A failed one is tried again after 30 s, 1 min, 5 min and 15 min, then given up, with an entry in Activity. None is sent
once it is out of date, nor to a device that was signed out or removed meanwhile.
"""

import uuid
from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy import delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.layer import Actor, CommandError, execute, record_failure
from jess.commands.push.devices import RemovePushDevice, push_devices
from jess.commands.runs.policy import BACKOFF
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import AddressNotAllowedError
from jess.db.push_models import PushMessage, PushSubscription
from jess.db.user import require_user
from jess.jobs import Work, defer, defer_at, long_job
from jess.settings import get_settings
from shared.push_contract import PushResult, SendPush, Subscription

_WAITS = BACKOFF[:4]
_GIVEN_UP = {
    PushResult.LATER: "Its push service didn't answer, or not in time",
    PushResult.REFUSED: "Its push service refused it",
    PushResult.LATE: "It was out of date before it could be sent",
}


class Notification(BaseModel):
    """What a device shows. With its id, which the message gets, it is the JSON its service worker reads."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    title: Annotated[str, StringConstraints(min_length=1, max_length=80)]
    body: Annotated[str, StringConstraints(max_length=400)] = ""
    # The page of the app it opens
    opens: Annotated[str, StringConstraints(pattern=r"^/([\x21-\x5b\x5d-\x7e][\x21-\x7e]*)?$", max_length=300)] = "/"
    # The notifications "Less of this" on it is said of. Empty: it isn't offered
    less: list[UUID] = []


class _Payload(Notification):
    # The same when a try is made twice, so the device shows it once
    id: UUID


async def notify_device(
    session: AsyncSession, subscription_id: UUID, notification: Notification, until: datetime
) -> UUID:
    """Send it to one of `push_devices`, once the caller's transaction commits. `until`: when it no longer matters."""
    message_id = uuid.uuid7()
    payload = _Payload(id=message_id, **notification.model_dump()).model_dump_json()
    values = {"id": message_id, "user_id": await require_user(session), "subscription_id": subscription_id}
    await session.execute(insert(PushMessage).values(**values, payload=payload, until=until))
    await defer(session, send, message_id=str(message_id))
    return message_id


@long_job(name="push.send")
async def send(work: Work, message_id: str) -> None:
    client = SecretsClient(get_settings().secrets)
    try:
        await deliver(work, client, UUID(message_id))
    finally:
        await client.close()


async def deliver(work: Work, client: SecretsClient, message_id: UUID) -> None:
    """One try. No transaction is open while the push service is asked."""
    async with work.transaction() as session:
        asked = await _to_send(session, message_id)
        if asked is None:
            await session.execute(delete(PushMessage).where(PushMessage.id == message_id))
            return
    try:
        result = await client.send_push(asked)
    except AddressNotAllowedError:
        result = PushResult.REFUSED
    except CommandError:  # the vault doesn't answer, or can't be opened
        result = PushResult.LATER
    async with work.transaction() as session:
        await _settle(session, message_id, result)


async def _to_send(session: AsyncSession, message_id: UUID) -> SendPush | None:
    """None: it isn't there any more, or its device isn't signed in."""
    query = (
        select(PushMessage, PushSubscription)
        .join(PushSubscription, PushSubscription.id == PushMessage.subscription_id)
        .where(PushMessage.id == message_id, PushSubscription.id.in_(await push_devices(session)))
    )
    if (found := (await session.execute(query)).one_or_none()) is None:
        return None
    message, device = found
    subscription = Subscription.model_validate(device, from_attributes=True, extra="ignore")
    return SendPush(user=device.user_id, subscription=subscription, payload=message.payload, until=message.until)


async def _settle(session: AsyncSession, message_id: UUID, result: PushResult) -> None:
    this = PushMessage.id == message_id
    query = select(PushMessage).where(this).with_for_update()
    if (message := (await session.execute(query)).scalar_one_or_none()) is None:
        return  # its device was removed meanwhile
    if result is PushResult.GONE:
        # With the message, and any other on its way there
        gone = RemovePushDevice(subscription_id=message.subscription_id, gone=True)
        await execute(session, gone, actor=Actor.JESS)
        return
    if result is PushResult.LATER and message.tries < len(_WAITS):
        again = await database_now(session) + _WAITS[message.tries]
        if again < message.until:
            await session.execute(update(PushMessage).where(this).values(tries=message.tries + 1))
            await defer_at(session, again, send, message_id=str(message_id))
            return
    await session.execute(delete(PushMessage).where(this))
    if (why := _GIVEN_UP.get(result)) is not None:
        summary = "A notification didn't reach one of your devices"
        await record_failure(session, actor=Actor.JESS, summary=summary, failure=why)
