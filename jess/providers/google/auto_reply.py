"""Gmail's automatic reply, from its vacation settings."""

from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from typing import Annotated, Any, override

from pydantic import BaseModel, BeforeValidator, Field

from jess.providers.auto_reply import AutoReplyProvider
from jess.providers.google.answers import read
from jess.providers.link import Answer, Link
from jess.providers.problems import Api
from jess.providers.writing import WriteRefusedError
from shared.reply_contract import AutoReply
from shared.sign_in_contract import Permission

_SETTINGS = "https://gmail.googleapis.com/gmail/v1/users/me/settings/vacation"
_START = datetime(1970, 1, 1, tzinfo=UTC)


def _at(milliseconds: object) -> datetime | None:
    """Google's `0` is no time."""
    given = int(str(milliseconds))
    return _START + timedelta(milliseconds=given) if given else None


_Time = Annotated[datetime | None, BeforeValidator(_at)]


class _Settings(BaseModel):
    """What is off or empty is left out."""

    on: bool = Field(default=False, alias="enableAutoReply")
    subject: str = Field(default="", alias="responseSubject")
    text: str = Field(default="", alias="responseBodyPlainText")
    html: str = Field(default="", alias="responseBodyHtml")
    contacts_only: bool = Field(default=False, alias="restrictToContacts")
    organization_only: bool = Field(default=False, alias="restrictToDomain")
    starts_at: _Time = Field(default=None, alias="startTime")
    ends_at: _Time = Field(default=None, alias="endTime")


class GoogleAutoReply(AutoReplyProvider):
    def __init__(self, link: Link, project: str) -> None:
        self._link = link
        self._project = project

    @override
    async def read(self) -> AutoReply:
        return self._reply(await self._link.get(_SETTINGS, {}))

    @override
    async def change(self, reply: AutoReply) -> AutoReply:
        answer = await self._link.send("PUT", _SETTINGS, {}, _body(reply))
        if answer.status == HTTPStatus.BAD_REQUEST:
            raise WriteRefusedError
        return self._reply(answer)

    def _reply(self, answer: Answer) -> AutoReply:
        needs = Permission.MAIL_AUTO_REPLY
        found = read(answer, _Settings, api=Api.MAIL, needs=needs, project=self._project)
        return AutoReply.model_validate(found.model_dump())


def _body(reply: AutoReply) -> dict[str, Any]:
    body = {
        "enableAutoReply": reply.on,
        "responseSubject": reply.subject,
        "responseBodyPlainText": reply.text,
        "responseBodyHtml": reply.html,
        "restrictToContacts": reply.contacts_only,
        "restrictToDomain": reply.organization_only,
    }
    times = {"startTime": reply.starts_at, "endTime": reply.ends_at}
    # To the millisecond, as a string: a number of Google's over 32 bits is one
    return body | {name: str((at - _START) // timedelta(milliseconds=1)) for name, at in times.items() if at}
