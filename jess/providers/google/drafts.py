"""A Gmail draft, whose version is its message's id: Gmail puts another message in its place at each change."""

import base64
from email.message import EmailMessage
from email.policy import SMTP
from http import HTTPStatus
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from jess.providers.google.answers import read
from jess.providers.google.messages import Message, Part, people, whole_text
from jess.providers.link import Answer, Link
from jess.providers.mail import Draft, DraftChangedError, DraftContent, DraftRef
from jess.providers.problems import Api
from shared.sign_in_contract import Permission

_DRAFTS = "https://gmail.googleapis.com/gmail/v1/users/me/drafts"
_WRITTEN = {"fields": "id,message(id,threadId)"}
_WHOLE = {"format": "full", "fields": "id,message(id,threadId,labelIds,payload)"}
_ANOTHER_VERSION = frozenset({HTTPStatus.PRECONDITION_FAILED, HTTPStatus.NOT_FOUND})


class _Draft(BaseModel):
    id: str = Field(min_length=1)
    message: Message


class Drafts:
    def __init__(self, link: Link, project: str) -> None:
        self._link = link
        self._project = project

    async def read_draft(self, draft_id: str) -> Draft | None:
        answer = await self._link.get(f"{_DRAFTS}/{draft_id}", _WHOLE)
        if answer.status == HTTPStatus.NOT_FOUND:
            return None
        draft = self._read(answer)
        return Draft(_ref(draft), _content(draft.message))

    async def create_draft(self, content: DraftContent) -> DraftRef:
        return _ref(self._read(await self._link.send("POST", _DRAFTS, {}, _body(content))))

    async def change_draft(self, draft_id: str, version: str, content: DraftContent) -> DraftRef:
        answer = await self._link.send("PUT", f"{_DRAFTS}/{draft_id}", {}, _body(content), etag=version)
        if answer.status in _ANOTHER_VERSION:
            raise DraftChangedError
        return _ref(self._read(answer))

    async def delete_draft(self, draft_id: str, version: str) -> None:
        answer = await self._link.send("DELETE", f"{_DRAFTS}/{draft_id}", {}, None, etag=version)
        if answer.status in _ANOTHER_VERSION:
            raise DraftChangedError
        if answer.status != HTTPStatus.NO_CONTENT:
            self._read(answer)

    def _read(self, answer: Answer) -> _Draft:
        return read(answer, _Draft, api=Api.MAIL, needs=Permission.MAIL_DRAFTS, project=self._project)


def _ref(draft: _Draft) -> DraftRef:
    return DraftRef(draft.id, draft.message.thread_id, draft.message.id)


def _body(content: DraftContent) -> dict[str, Any]:
    # `From` is left out: Gmail writes the account's own, with your name
    email = EmailMessage(policy=SMTP)
    for name, addresses in (("To", content.to), ("Cc", content.cc), ("Bcc", content.bcc)):
        if addresses:
            email[name] = ", ".join(addresses)
    named = {"Subject": content.subject, "In-Reply-To": content.in_reply_to, "References": content.references}
    for name, value in named.items():
        if value:
            email[name] = value
    email.set_content(content.text)
    message = {"raw": base64.urlsafe_b64encode(email.as_bytes()).decode()}
    return {"message": message | ({"threadId": content.thread_id} if content.thread_id else {})}


def _content(message: Message) -> DraftContent | None:
    part = message.payload
    try:
        return DraftContent(
            to=_addresses(part, "to"),
            cc=_addresses(part, "cc"),
            bcc=_addresses(part, "bcc"),
            subject=part.header("subject"),
            text=whole_text(part),
            thread_id=message.thread_id,
            in_reply_to=part.header("in-reply-to"),
            references=part.header("references"),
        )
    except ValidationError:
        return None


def _addresses(part: Part, name: str) -> tuple[str, ...]:
    return tuple(each.address for each in people(part, name))
