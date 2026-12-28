"""
The devices that take notifications: each adds itself, for the session it is signed in with. Any of yours takes one off.

Signing it out, or removing its passkey, removes it too, in the database (`jess.db.push_models`).
"""

import uuid
from datetime import timedelta
from typing import Self
from uuid import UUID

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import BaseModel
from sqlalchemy import delete, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, CommandError, Done, Executed, execute
from jess.commands.secrets.client import SecretsClient
from jess.db.access_tables import MAX_IDLE, Passkey, SignInSession
from jess.db.push_models import PushSubscription
from jess.db.user import require_user
from shared.push_contract import Subscription, push_address, to_text

# The app says it again every 30 seconds while it is in front: one that is closed without a word is soon forgotten
IN_FRONT_FOR = timedelta(seconds=75)


class NotAPushServiceError(CommandError):
    status = 422
    code = "not_a_push_service"

    def __init__(self) -> None:
        super().__init__("This browser's address for notifications isn't one of a push service I know")


class PushKeyChangedError(CommandError):
    code = "push_key_changed"

    def __init__(self) -> None:
        super().__init__("This device subscribed with another key: read the current one and subscribe again")


class PushDevice(BaseModel):
    # What the browser subscribes with: `applicationServerKey`
    key: str
    # The asking device gets notifications, with that key
    on: bool


class DevicePush(BaseModel):
    """What a signed-in device gets."""

    # The device, as `GET /api/devices` lists it
    id: UUID
    on: bool
    # Its notifications say only that something needs you
    hide_details: bool


class AddPushDevice(Command[UUID]):
    """Send notifications to this device. The one it had before, and any other device's at its address, go."""

    command = "push.add_device"
    final = True
    only_yours = True
    session_id: UUID
    subscription: Subscription

    async def apply(self, session: AsyncSession) -> Done[UUID]:
        if push_address(self.subscription.endpoint) is None:
            raise NotAPushServiceError
        # Two of its tabs may ask at once: they take turns
        await session.execute(select(SignInSession.id).where(SignInSession.id == self.session_id).with_for_update())
        its = PushSubscription.session_id == self.session_id
        there = (await session.execute(select(PushSubscription).where(its))).scalar_one_or_none()
        if there is not None and Subscription.model_validate(there, from_attributes=True, extra="ignore") == (
            self.subscription
        ):
            return Done("", there.id)
        same_place = PushSubscription.endpoint == self.subscription.endpoint
        await session.execute(delete(PushSubscription).where(or_(its, same_place)))
        # A new id each time: what was on its way to the old address isn't sent to the new one
        values = {"id": uuid.uuid7(), "user_id": await require_user(session), "session_id": self.session_id}
        await session.execute(insert(PushSubscription).values(**values, **self.subscription.model_dump()))
        return Done("Turned on notifications on a device", values["id"], entry=there is None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        user_id, passkey_id, session_id = await require_user(session), uuid.uuid7(), uuid.uuid7()
        passkey = Passkey(id=passkey_id, user_id=user_id, credential_id=passkey_id.bytes, public_key=b"", sign_count=0)
        passkey.transports, passkey.aaguid, passkey.multi_device, passkey.backed_up = [], UUID(int=0), False, False
        session.add(passkey)
        await session.flush()
        session.add(SignInSession(id=session_id, user_id=user_id, token_hash=session_id.bytes, passkey_id=passkey_id))
        await session.flush()
        point = ec.generate_private_key(ec.SECP256R1()).public_key()
        key = to_text(point.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
        endpoint = f"https://web.push.apple.com/{session_id}"
        subscription = Subscription(endpoint=endpoint, p256dh=key, auth=to_text(bytes(16)), key=key)
        return cls(session_id=session_id, subscription=subscription)


class RemovePushDevice(Command[None]):
    """Send no more notifications to a device: its own choice, or (`gone`) its push service no longer knows it."""

    command = "push.remove_device"
    final = True
    subscription_id: UUID
    gone: bool = False

    async def apply(self, session: AsyncSession) -> Done[None]:
        this = PushSubscription.id == self.subscription_id
        removed = await session.execute(delete(PushSubscription).where(this).returning(PushSubscription.id))
        summary = "Turned off notifications on a device"
        if self.gone:
            summary = "Stopped sending notifications to a device: its browser no longer takes them"
        return Done(summary, None, entry=removed.scalar_one_or_none() is not None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        added = await execute(session, await AddPushDevice.example(session), actor=Actor.YOU)
        return cls(subscription_id=added.value)


class HideDetails(Command[None]):
    """What a device's notifications show on its locked screen (D155). Its text then never leaves Jess."""

    command = "push.hide_details"
    final = True
    only_yours = True
    session_id: UUID
    hidden: bool

    async def apply(self, session: AsyncSession) -> Done[None]:
        changed = update(SignInSession).where(
            SignInSession.id == self.session_id, SignInSession.hide_details != self.hidden
        )
        changes = await session.execute(changed.values(hide_details=self.hidden).returning(SignInSession.id))
        verb = "Hid" if self.hidden else "Showed"
        entry = changes.scalar_one_or_none() is not None
        return Done(f"{verb} the details of notifications on a device", None, entry=entry)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(session_id=(await AddPushDevice.example(session)).session_id, hidden=True)


async def say_in_front(session: AsyncSession, session_id: UUID, *, in_front: bool) -> None:
    """Whether the app is open and focused there: what comes shows in it, and no device is pushed."""
    until = func.now() + IN_FRONT_FOR if in_front else None
    await session.execute(update(SignInSession).where(SignInSession.id == session_id).values(in_front_until=until))


async def read_push_device(session: AsyncSession, client: SecretsClient, session_id: UUID | None) -> PushDevice:
    key = await client.push_key(await require_user(session))
    query = select(PushSubscription.id).where(PushSubscription.session_id == session_id, PushSubscription.key == key)
    on = (await session.execute(query)).scalar_one_or_none() is not None
    return PushDevice(key=key, on=on)


async def list_push_devices(session: AsyncSession) -> list[DevicePush]:
    query = (
        select(SignInSession.id, PushSubscription.id.is_not(None), SignInSession.hide_details)
        .outerjoin(PushSubscription, PushSubscription.session_id == SignInSession.id)
        .order_by(SignInSession.id)
    )
    return [DevicePush(id=each, on=on, hide_details=hidden) for each, on, hidden in await session.execute(query)]


async def add_push_device(
    session: AsyncSession, client: SecretsClient, session_id: UUID, subscription: Subscription
) -> Executed[UUID]:
    if subscription.key != await client.push_key(await require_user(session)):
        raise PushKeyChangedError
    return await execute(session, AddPushDevice(session_id=session_id, subscription=subscription), actor=Actor.YOU)


async def remove_push_device(session: AsyncSession, session_id: UUID) -> Executed[None]:
    """Nothing to do when it gets none."""
    query = select(PushSubscription.id).where(PushSubscription.session_id == session_id)
    if (found := (await session.execute(query)).scalar_one_or_none()) is None:
        return Executed(change_set_id=None, value=None)
    return await execute(session, RemovePushDevice(subscription_id=found), actor=Actor.YOU)


async def push_devices(session: AsyncSession) -> list[UUID]:
    """The devices a notification may go to, by their subscription: those still signed in."""
    query = (
        select(PushSubscription.id)
        .join(SignInSession, SignInSession.id == PushSubscription.session_id)
        .where(SignInSession.last_used_at > func.now() - MAX_IDLE)
        .order_by(PushSubscription.id)
    )
    return list((await session.execute(query)).scalars())
