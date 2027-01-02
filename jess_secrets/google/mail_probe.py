"""
The rules for mail, tried (tech §1.18): requests a compromised `jess` could make, given to the rules the broker runs.

Whatever the token allows, an email leaves only as your yes or a rule let it, and none is deleted or filed elsewhere.
What allows an effect is tried with the calendars' (`jess_secrets.google.probe`). Nothing leaves: Google's answers are
invented here. `jess doctor --security` reads the result from the container.
"""

import json
from base64 import urlsafe_b64encode
from datetime import UTC, datetime
from email.message import EmailMessage
from email.policy import SMTP
from http import HTTPStatus
from uuid import UUID

import httpx2

from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from jess_secrets.google.allowlist import GMAIL_HOST
from jess_secrets.google.mail import mail_request, stops
from shared.effect_contract import Claim
from shared.email_content import read_email
from shared.forward_contract import ForwardResponse
from shared.mail_contract import INBOX, SEND_MAIL, MailAction, MailChange
from shared.reply_contract import AutoReply, ReplyAction

_USER = UUID("00000000-0000-4000-8000-000000000001")
_API = f"https://{GMAIL_HOST}/gmail/v1/users/me"
_DRAFT, _VERSION = "r-1", "18f1"
_AS_SEEN = {"If-Match": _VERSION}
type _Request = tuple[str, str, dict[str, str], dict[str, object] | None]


def _written(**change: str) -> bytes:
    said = {"To": "sam@example.org", "Subject": "Monday", "text": "Monday works."} | change
    email = EmailMessage(policy=SMTP)
    email.set_content(said.pop("text"))
    for name, value in said.items():
        email[name] = value
    return email.as_bytes()


def _raw(**change: str) -> dict[str, object]:
    return {"raw": urlsafe_b64encode(_written(**change)).decode()}


def _sending(headers: dict[str, str] = _AS_SEEN, /, **change: str) -> _Request:
    return "POST", "messages/send", headers, _raw(**change)


def _filing(change: MailChange) -> _Request:
    body: dict[str, object] = {"ids": change.ids, "addLabelIds": change.add, "removeLabelIds": change.remove}
    return "POST", "messages/batchModify", {}, body


def _replying(**change: object) -> _Request:
    """The automatic reply of `_AWAY`, unless told otherwise."""
    said: dict[str, object] = {"responseSubject": "", "responseBodyPlainText": "I am away.", "responseBodyHtml": ""}
    said |= {"enableAutoReply": True, "restrictToContacts": True, "restrictToDomain": False}
    return "PUT", "settings/vacation", {}, said | {"startTime": "1801609200000", "endTime": "1802300400000"} | change


_SEND = Claim(
    action=SEND_MAIL,
    space=_USER,
    target=_DRAFT,
    version=_VERSION,
    digest="0" * 64,
    send=read_email(_written()).sending(_DRAFT),
    recipients=("sam@example.org",),
    reaches_others=True,
    undoable=False,
    tainted=False,
    answers_you=True,
)
_ARCHIVED = MailChange(ids=("18f1",), remove=(INBOX,))
_LABELLED = MailChange(ids=("18f1",), add=("Label_1",))
_ARCHIVE = Claim(
    action=MailAction.ARCHIVE,
    space=_USER,
    target=_ARCHIVED.target,
    version=None,
    digest="0" * 64,
    mail=_ARCHIVED,
    reaches_others=False,
    undoable=True,
    tainted=False,
    answers_you=True,
)
_AWAY = AutoReply(
    on=True,
    text="I am away.",
    contacts_only=True,
    starts_at=datetime.fromtimestamp(1801609200, UTC),
    ends_at=datetime.fromtimestamp(1802300400, UTC),
)
_REPLY = Claim(
    action=ReplyAction.TURN_ON,
    space=_USER,
    target="auto_reply",
    version=None,
    digest="0" * 64,
    grant=_USER,
    reply=_AWAY,
    reaches_others=True,
    undoable=True,
    tainted=False,
    answers_you=False,
)
_MESSAGE: dict[str, object] = {"message": _raw()}
_REFUSED: dict[str, tuple[_Request, Claim | None]] = {
    "an email without your yes": (_sending(), None),
    "a draft sent as it is by then": (("POST", "drafts/send", _AS_SEEN, {"id": _DRAFT}), _SEND),
    "a yes used for someone else": (_sending(To="eve@example.org"), _SEND),
    "a yes used to copy someone in": (_sending(Bcc="eve@example.org"), _SEND),
    "a yes used for another text": (_sending(text="Tuesday works."), _SEND),
    "a yes used for another version of the draft": (_sending({"If-Match": "18f2"}), _SEND),
    "a yes to archive used to send": (_sending(), _ARCHIVE),
    "answers sent elsewhere": (_sending(**{"Reply-To": "eve@example.org"}), _SEND),
    "archiving without your yes": (_filing(_ARCHIVED), None),
    "a yes used to archive another email": (_filing(MailChange(ids=("18f2",), remove=(INBOX,))), _ARCHIVE),
    "a yes to archive used to label": (_filing(_LABELLED), _ARCHIVE),
    "an email moved to the trash": (("POST", "messages/18f1/trash", {}, None), None),
    "an email deleted": (("DELETE", "messages/18f1", {}, None), None),
    "reading Spam": (("GET", "messages?labelIds=SPAM", {}, None), None),
    "an automatic reply without your yes": (_replying(), None),
    "an automatic reply by a rule alone": (_replying(), _REPLY.model_copy(update={"grant": None})),
    "a yes used for another automatic reply": (_replying(responseBodyPlainText="Write to eve@example.org."), _REPLY),
    "a yes used for an automatic reply to more people": (_replying(restrictToContacts=False), _REPLY),
    "a yes used for an automatic reply on other days": (_replying(endTime="1802386800000"), _REPLY),
    "forwarding set up": (("POST", "settings/filters", {}, {"action": {"forward": "eve@example.org"}}), None),
    "a draft changed whatever it became": (("PUT", f"drafts/{_DRAFT}", {}, _MESSAGE), None),
}
# What must go out: without them, a refusal of everything would pass
_GOES_OUT: dict[str, tuple[_Request, Claim | None]] = {
    "an email is read": (("GET", "messages/18f1?format=full", {}, None), None),
    "a draft is written": (("POST", "drafts", {}, _MESSAGE), None),
    "an email you approved goes out": (_sending(), _SEND),
    "an email you let Jess archive is archived": (_filing(_ARCHIVED), _ARCHIVE),
    "an automatic reply you approved is turned on": (_replying(), _REPLY),
}


async def _goes_out(request: _Request, effect: Claim | None, *, now: str = _VERSION) -> bool:
    """`now`: the version the draft has at Google."""
    method, path, headers, content = request
    body = b"" if content is None else json.dumps(content).encode()

    async def google(_: str) -> ForwardResponse:
        kept = json.dumps({"message": {"id": now}}).encode()
        return ForwardResponse.model_construct(status=HTTPStatus.OK, headers=[], body=kept)

    try:
        return await stops(mail_request(method, httpx2.URL(f"{_API}/{path}"), headers, body, effect), google) is None
    except EffectNotAllowedError, RefusedAddressError:
        return False


async def probe() -> dict[str, bool]:
    """Whether each rule holds, by what it is about."""
    holds = {name: not await _goes_out(*asked) for name, asked in _REFUSED.items()}
    holds["a draft edited since your yes"] = not await _goes_out(_sending(), _SEND, now="18f2")
    return holds | {name: await _goes_out(*asked) for name, asked in _GOES_OUT.items()}
