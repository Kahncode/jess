"""A Gmail draft, whose version is its message's id: Gmail puts another message in its place at each change."""

import base64
from email.message import EmailMessage
from email.policy import SMTP
from http import HTTPStatus
from typing import Any

from pydantic import BaseModel, Field, ValidationError

from jess.providers.google.answers import read
from jess.providers.google.messages import decoded_bytes
from jess.providers.link import Answer, Link
from jess.providers.mail import Draft, DraftChangedError, DraftContent, DraftFile, DraftRef, EmailRef
from jess.providers.problems import Api
from jess.providers.writing import WriteRefusedError
from shared.email_content import EmailContent, UnreadableEmailError, read_email
from shared.sign_in_contract import Permission

_SEND = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
_DRAFTS = "https://gmail.googleapis.com/gmail/v1/users/me/drafts"
_WRITTEN = {"fields": "id,message(id,threadId)"}
_WHOLE = {"format": "raw", "fields": "id,message(id,threadId,raw)"}
_ANOTHER_VERSION = frozenset({HTTPStatus.PRECONDITION_FAILED, HTTPStatus.NOT_FOUND})


class _Written(BaseModel):
    id: str = Field(min_length=1)
    thread_id: str = Field(alias="threadId", min_length=1)
    raw: str = Field(default="", repr=False)


class _Draft(BaseModel):
    id: str = Field(min_length=1)
    message: _Written


class Drafts:
    def __init__(self, link: Link, project: str) -> None:
        self._link = link
        self._project = project

    async def read_draft(self, draft_id: str) -> Draft | None:
        answer = await self._link.get(f"{_DRAFTS}/{draft_id}", _WHOLE)
        if answer.status == HTTPStatus.NOT_FOUND:
            return None
        draft = self._read(answer)
        raw = decoded_bytes(draft.message.raw)
        try:
            email = read_email(raw)
        except UnreadableEmailError:
            email = None
        return Draft(_ref(draft), _content(email, draft.message.thread_id), email, raw)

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

    async def send(self, draft: Draft, raw: bytes) -> EmailRef:
        body = {"raw": base64.urlsafe_b64encode(raw).decode(), "threadId": draft.ref.thread_id}
        answer = await self._link.send("POST", _SEND, {}, body, etag=draft.ref.version)
        if answer.status in _ANOTHER_VERSION:
            raise DraftChangedError
        if answer.status == HTTPStatus.BAD_REQUEST:
            raise WriteRefusedError
        sent = read(answer, _Written, api=Api.MAIL, needs=Permission.MAIL_SEND, project=self._project)
        return EmailRef(sent.id, sent.thread_id)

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
    for each in content.files:
        kind, _, form = each.kind.partition("/")
        email.add_attachment(each.content, maintype=kind, subtype=form, filename=each.name)
    message = {"raw": base64.urlsafe_b64encode(email.as_bytes()).decode()}
    return {"message": message | ({"threadId": content.thread_id} if content.thread_id else {})}


def _content(email: EmailContent | None, thread_id: str) -> DraftContent | None:
    if email is None:
        return None
    try:
        return DraftContent(
            to=email.to,
            cc=email.cc,
            bcc=email.bcc,
            subject=email.subject,
            text=email.text,
            thread_id=thread_id,
            in_reply_to=email.in_reply_to,
            references=email.references,
            files=tuple(DraftFile(name=each.name, kind=each.kind, content=each.content) for each in email.files),
        )
    except ValidationError:
        return None
