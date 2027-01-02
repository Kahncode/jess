"""
Gmail's automatic reply (D207): the only one of its settings that is read or changed.

Google's permission covers filters, forwarding and the rest too, which no request here names. It answers whoever
writes, so a change leaves only as the very reply you said yes to, or as your undo: no trust rule is enough.
"""

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Annotated

from pydantic import Field, StringConstraints, ValidationError

from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from jess_secrets.google.allowlist import GMAIL_HOST, Address
from shared.effect_contract import Claim
from shared.reply_contract import AutoReply, ReplyAction
from shared.secrets_contract import Data

SETTINGS = Address(GMAIL_HOST, ("gmail", "v1", "users", "me", "settings", "vacation"), frozenset())
_START = datetime(1970, 1, 1, tzinfo=UTC)
_Milliseconds = Annotated[str, StringConstraints(pattern=r"^(0|[1-9][0-9]{0,13})$")]


class _Settings(Data):
    """Every field is there, as one left out is another thing at Google: only an end or a start may be none."""

    on: Annotated[bool, Field(alias="enableAutoReply")]
    subject: Annotated[str, Field(alias="responseSubject")]
    text: Annotated[str, Field(alias="responseBodyPlainText")]
    html: Annotated[str, Field(alias="responseBodyHtml")]
    contacts_only: Annotated[bool, Field(alias="restrictToContacts")]
    organization_only: Annotated[bool, Field(alias="restrictToDomain")]
    starts_at: Annotated[_Milliseconds | None, Field(alias="startTime")] = None
    ends_at: Annotated[_Milliseconds | None, Field(alias="endTime")] = None

    def reply(self) -> AutoReply:
        times = {name: _at(getattr(self, name)) for name in ("starts_at", "ends_at")}
        return AutoReply.model_validate(self.model_dump() | times)


def _at(milliseconds: str | None) -> datetime | None:
    return None if milliseconds is None else _START + timedelta(milliseconds=int(milliseconds))


def checked_reply(method: str, given: Mapping[str, str], body: bytes, effect: Claim | None) -> bytes:
    """
    What may be written, written again from what was checked; empty for a read.

    Raises `EffectNotAllowedError` for a change you didn't say yes to, `RefusedAddressError` for any other request.
    """
    if method == "GET" and not body and given.keys() <= {"accept"}:
        return b""
    if method != "PUT" or not given.keys() <= {"accept", "content-type"}:
        raise RefusedAddressError
    try:
        asked = _Settings.model_validate_json(body)
        reply = asked.reply()
    except ValidationError:
        # Without its cause, which quotes the reply
        raise RefusedAddressError from None
    if effect is None or effect.grant is None or effect.reply != reply or not _is_its_shape(effect, reply):
        raise EffectNotAllowedError
    return asked.model_dump_json(by_alias=True, exclude_none=True).encode()


def _is_its_shape(effect: Claim, reply: AutoReply) -> bool:
    """What each action may do, so that a yes to one never allows another."""
    if effect.action == ReplyAction.TURN_ON:
        return reply.on and effect.reaches_others and bool(reply.text) and not reply.html and not reply.subject
    if effect.action == ReplyAction.TURN_OFF:
        return not reply.on
    return effect.action == ReplyAction.PUT_BACK
