"""
Passkeys (WebAuthn), through py_webauthn: the options a browser gets, and the checks of what it answers.

Each ceremony starts with a challenge the server stores (`passkey_challenges`) and takes back once, so an answer
can't be replayed. Passkeys are bound to Jess's address (`web.address`): its host is the relying party's ID, and an
answer made for any other origin is refused. Only the public half of a passkey is stored. The user must be verified
(a fingerprint, a face or the device's code), and the passkey is discoverable, so signing in needs no name.
"""

import json
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    CredentialDeviceType,
    PublicKeyCredentialDescriptor,
    PublicKeyCredentialHint,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from jess.db.access_tables import Passkey, PasskeyChallenge
from jess.db.user import require_user, set_user
from jess.settings import WebSettings
from shared.approval_contract import Action, Change

CEREMONY_TIMEOUT = timedelta(minutes=5)
# One user per instance: the user handle names the instance's user, so a device keeps one passkey for this Jess, and
# a new one on the same device replaces it there
USER_HANDLE = b"jess"
USER_NAME = "jess"
NAME = "Jess"
_TRANSPORTS = {transport.value for transport in AuthenticatorTransport}
# What a broken or forged answer raises while it is parsed or checked
_REFUSED_ANSWER = (WebAuthnException, ValueError, TypeError, KeyError)


class Purpose(StrEnum):
    SIGN_IN = "sign_in"
    # A passkey created with a setup code, or added while signed in
    SETUP = "setup"
    ADD = "add"
    # A passkey you have confirms adding another, or going back to a time
    CONFIRM_ADD = "confirm_add"
    GOING_BACK = "going_back"


@dataclass(frozen=True)
class RelyingParty:
    id: str  # the address's host
    origin: str

    @classmethod
    def of(cls, web: WebSettings) -> RelyingParty:
        origin = web.origin()
        # An HTTP URL always has a host
        return cls(id=urlsplit(origin).hostname or "", origin=origin)


@dataclass(frozen=True)
class Ceremony:
    """A challenge, by its id, and the options the browser passes to `navigator.credentials` as JSON."""

    challenge_id: UUID
    options: dict[str, Any]


@dataclass(frozen=True)
class Challenge:
    value: bytes
    # What it asks to confirm, for `GOING_BACK` alone
    change: Change | None


async def _new_challenge(session: AsyncSession, purpose: Purpose, change: Change | None = None) -> tuple[UUID, bytes]:
    challenge_id, challenge = uuid.uuid7(), secrets.token_bytes(32)
    now = datetime.now(UTC)
    await session.execute(delete(PasskeyChallenge).where(PasskeyChallenge.expires_at <= now))
    await session.execute(
        insert(PasskeyChallenge).values(
            id=challenge_id,
            purpose=purpose.value,
            challenge=challenge,
            expires_at=now + CEREMONY_TIMEOUT,
            go_back_at=change.at if change else None,
            undoes=change.undoes if change else None,
        )
    )
    return challenge_id, challenge


async def take_challenge(session: AsyncSession, challenge_id: UUID, purpose: Purpose) -> Challenge | None:
    """The challenge, removed so it can't be used again; None if it is unknown, used, expired or for another purpose."""
    row = (
        await session.execute(
            delete(PasskeyChallenge)
            .where(
                PasskeyChallenge.id == challenge_id,
                PasskeyChallenge.purpose == purpose.value,
                PasskeyChallenge.expires_at > datetime.now(UTC),
            )
            .returning(PasskeyChallenge.challenge, PasskeyChallenge.go_back_at, PasskeyChallenge.undoes)
        )
    ).one_or_none()
    if row is None:
        return None
    change = None
    if purpose is Purpose.GOING_BACK:
        action = Action.GO_BACK if row.undoes is None else Action.UNDO
        change = Change(action=action, at=row.go_back_at, undoes=row.undoes)
    return Challenge(row.challenge, change)


async def creation_options(session: AsyncSession, rp: RelyingParty, purpose: Purpose) -> Ceremony:
    """Options to create a passkey. Signed in, the passkeys already there are excluded, so a device isn't added twice."""
    challenge_id, challenge = await _new_challenge(session, purpose)
    existing = (await session.scalars(select(Passkey))).all() if purpose is Purpose.ADD else []
    options = generate_registration_options(
        rp_id=rp.id,
        rp_name=NAME,
        user_id=USER_HANDLE,
        user_name=USER_NAME,
        user_display_name=NAME,
        challenge=challenge,
        timeout=int(CEREMONY_TIMEOUT.total_seconds() * 1000),
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UserVerificationRequirement.REQUIRED
        ),
        exclude_credentials=[_descriptor(passkey) for passkey in existing],
    )
    return Ceremony(challenge_id, json.loads(options_to_json(options)))


async def request_options(
    session: AsyncSession,
    rp: RelyingParty,
    purpose: Purpose = Purpose.SIGN_IN,
    *,
    change: Change | None = None,
    other_device: bool = False,
) -> Ceremony:
    """
    Options to sign in, or to confirm something, with any of Jess's passkeys.

    `change`: what `GOING_BACK` asks to confirm. `other_device`: the browser offers a phone's, by a QR code.
    """
    challenge_id, challenge = await _new_challenge(session, purpose, change)
    options = generate_authentication_options(
        rp_id=rp.id,
        challenge=challenge,
        timeout=int(CEREMONY_TIMEOUT.total_seconds() * 1000),
        user_verification=UserVerificationRequirement.REQUIRED,
    )
    as_json = json.loads(options_to_json(options))
    if other_device:
        as_json["hints"] = [PublicKeyCredentialHint.HYBRID.value]
    return Ceremony(challenge_id, as_json)


@dataclass(frozen=True)
class NewPasskey:
    """A new passkey whose answer holds: its public half, and what the list of passkeys shows of it."""

    credential_id: bytes
    public_key: bytes
    sign_count: int
    transports: list[str]
    aaguid: UUID
    multi_device: bool
    backed_up: bool


def check_new_passkey(rp: RelyingParty, challenge: bytes, credential: dict[str, Any]) -> NewPasskey | None:
    """The new passkey in a browser's answer, or None if the answer is refused."""
    try:
        verified = verify_registration_response(
            credential=credential,
            expected_challenge=challenge,
            expected_rp_id=rp.id,
            expected_origin=rp.origin,
            require_user_verification=True,
        )
        transports = credential.get("response", {}).get("transports") or []
    except _REFUSED_ANSWER:
        return None
    return NewPasskey(
        credential_id=verified.credential_id,
        public_key=verified.credential_public_key,
        sign_count=verified.sign_count,
        transports=sorted({str(t) for t in transports if t in _TRANSPORTS}),
        aaguid=UUID(verified.aaguid),
        multi_device=verified.credential_device_type is CredentialDeviceType.MULTI_DEVICE,
        backed_up=verified.credential_backed_up,
    )


async def store_passkey(session: AsyncSession, new: NewPasskey, *, used: bool) -> UUID:
    """Store a new passkey for the transaction's user. `used`: it signs in now, as with a setup code."""
    passkey_id = uuid.uuid7()
    await session.execute(
        insert(Passkey).values(
            id=passkey_id,
            user_id=await require_user(session),
            credential_id=new.credential_id,
            public_key=new.public_key,
            sign_count=new.sign_count,
            transports=new.transports,
            aaguid=new.aaguid,
            multi_device=new.multi_device,
            backed_up=new.backed_up,
            last_used_at=datetime.now(UTC) if used else None,
        )
    )
    return passkey_id


async def sign_in(session: AsyncSession, rp: RelyingParty, challenge: bytes, credential: dict[str, Any]) -> UUID | None:
    """
    Check a passkey's answer, and return the passkey's id, or None if it is refused.

    The transaction then acts for the passkey's user.
    """
    if (credential_id := _credential_id(credential)) is None:
        return None
    user_id = (
        await session.execute(text("SELECT jess_passkey_user(:credential_id)"), {"credential_id": credential_id})
    ).scalar_one()
    if user_id is None:
        return None
    await set_user(session, user_id)
    return await check_answer(session, rp, challenge, credential)


async def check_answer(
    session: AsyncSession, rp: RelyingParty, challenge: bytes, credential: dict[str, Any]
) -> UUID | None:
    """The id of the user's passkey that gave this answer, which then counts as used; None if it is refused."""
    credential_id = _credential_id(credential)
    passkey = (await session.scalars(select(Passkey).where(Passkey.credential_id == credential_id))).one_or_none()
    if passkey is None:
        return None
    try:
        verified = verify_authentication_response(
            credential=credential,
            expected_challenge=challenge,
            expected_rp_id=rp.id,
            expected_origin=rp.origin,
            credential_public_key=passkey.public_key,
            credential_current_sign_count=passkey.sign_count,
            require_user_verification=True,
        )
    except _REFUSED_ANSWER:
        return None
    await session.execute(
        update(Passkey)
        .where(Passkey.id == passkey.id)
        .values(
            sign_count=verified.new_sign_count, backed_up=verified.credential_backed_up, last_used_at=datetime.now(UTC)
        )
    )
    return passkey.id


def _credential_id(credential: dict[str, Any]) -> bytes | None:
    try:
        return base64url_to_bytes(str(credential["rawId"]))
    except _REFUSED_ANSWER:
        return None


def _descriptor(passkey: Passkey) -> PublicKeyCredentialDescriptor:
    return PublicKeyCredentialDescriptor(
        id=passkey.credential_id, transports=[AuthenticatorTransport(t) for t in passkey.transports]
    )
