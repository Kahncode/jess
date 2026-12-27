"""
A Gmail mailbox, from the Gmail API.

Gmail gives what is in Spam and in the trash to whoever asks by id, and in a thread. So each email is asked first for
its labels alone, and nothing more of one that is there.
"""

import asyncio
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import datetime
from http import HTTPStatus
from typing import override

from pydantic import BaseModel, Field

from jess.providers.google.answers import read
from jess.providers.google.drafts import Drafts
from jess.providers.google.messages import DRAFT, Message, decoded_bytes, email_of, headers_of, labels_of
from jess.providers.link import Answer, Link
from jess.providers.mail import (
    ATTACHMENT_BYTES,
    Attachment,
    AttachmentTooLargeError,
    Email,
    EmailRef,
    Headers,
    MailProvider,
    NewMail,
    PositionForgottenError,
    Thread,
)
from jess.providers.problems import Api, UnreachableError
from jess.providers.writing import WriteRefusedError
from shared.core.logging import get_logger
from shared.mail_contract import LABEL_NAMES, OWN_LABEL, MailChange, MailLabel
from shared.sign_in_contract import Permission

_ME = "https://gmail.googleapis.com/gmail/v1/users/me"
_NEVER_READ = frozenset({"SPAM", "TRASH"})
_NO_EMAIL = frozenset({DRAFT, "CHAT"})
_PAGE = "500"
_MAX_PAGES = 200
_AT_ONCE = 8
# How many emails of an address tell whether it is a machine's
_LATELY = 3
# Without `snippet`, which holds the beginning of the text
_HEADERS = {"format": "metadata", "fields": "id,threadId,labelIds,internalDate,payload(headers)"}
_WHOLE = {"format": "full", "fields": "id,threadId,labelIds,internalDate,payload"}
_LABELS_ALONE = {"format": "minimal", "fields": "id,threadId,labelIds"}
_CHANGE = "message(id,threadId,labelIds)"
_CHANGES = f"nextPageToken,historyId,history(messagesAdded({_CHANGE}),labelsRemoved({_CHANGE},labelIds),"
_CHANGES += f"labelsAdded({_CHANGE},labelIds))"


class _Profile(BaseModel):
    history_id: str = Field(alias="historyId", min_length=1)


class _Added(BaseModel):
    message: Message


class _Labelled(_Added):
    label_ids: frozenset[str] = Field(default=frozenset(), alias="labelIds")


class _Change(BaseModel):
    added: list[_Added] = Field(default=[], alias="messagesAdded")
    unlabelled: list[_Labelled] = Field(default=[], alias="labelsRemoved")
    labelled: list[_Labelled] = Field(default=[], alias="labelsAdded")


class _Page(BaseModel):
    next_page_token: str | None = Field(default=None, alias="nextPageToken")


class _History(_Page):
    history: list[_Change] = []
    history_id: str = Field(alias="historyId", min_length=1)


class _Listed(BaseModel):
    id: str = Field(min_length=1)
    thread_id: str = Field(alias="threadId", min_length=1)


class _List(_Page):
    messages: list[_Listed] = []


class _Thread(BaseModel):
    messages: list[Message] = []


class _Label(BaseModel):
    id: str = Field(min_length=1)
    name: str = ""


class _Labels(BaseModel):
    labels: list[_Label] = []


class _Data(BaseModel):
    data: str = Field(repr=False)


class GoogleMail(Drafts, MailProvider):
    def __init__(self, link: Link, project: str, labels: Mapping[MailLabel, str]) -> None:
        super().__init__(link, project)
        self._labels = labels

    @override
    async def position(self) -> str:
        return self._got(await self._link.get(f"{_ME}/profile", {"fields": "historyId"}), _Profile).history_id

    @override
    async def read_new(self, position: str) -> NewMail:
        asked = {"startHistoryId": position, "maxResults": _PAGE, "fields": _CHANGES}
        found: dict[str, EmailRef] = {}
        for_jess = set[str]()
        async for page in self._pages("history", asked, _History):
            position = page.history_id
            for change in page.history:
                for_jess |= {each.message.thread_id for each in change.labelled if self._is_for_jess(each)}
                # One you took out of Spam or the trash is new to Jess
                back = [each for each in change.unlabelled if each.label_ids & _NEVER_READ]
                for message in (each.message for each in [*change.added, *back]):
                    if not message.label_ids & (_NEVER_READ | _NO_EMAIL):
                        found.setdefault(message.id, EmailRef(message.id, message.thread_id))
        return NewMail(tuple(found.values()), position, frozenset(for_jess))

    def _is_for_jess(self, change: _Labelled) -> bool:
        return self._labels.get(MailLabel.TASK) in change.label_ids and not change.message.label_ids & _NEVER_READ

    @override
    async def list_since(self, at: datetime) -> tuple[EmailRef, ...]:
        asked = {"q": f"after:{int(at.timestamp())} -in:drafts -in:chats", "maxResults": _PAGE}
        pages = self._pages("messages", asked | {"fields": "nextPageToken,messages(id,threadId)"}, _List)
        found = [each async for page in pages for each in page.messages]
        return tuple(EmailRef(each.id, each.thread_id) for each in reversed(found))

    @override
    async def list_sent(self, before: datetime, since: datetime | None, at_most: int) -> tuple[EmailRef, ...]:
        after = "" if since is None else f" after:{int(since.timestamp())}"
        asked = {"q": f"in:sent -in:drafts -in:chats before:{int(before.timestamp())}{after}"}
        asked |= {"maxResults": str(at_most), "fields": "nextPageToken,messages(id,threadId)"}
        found: list[EmailRef] = []
        async for page in self._pages("messages", asked, _List):
            found += [EmailRef(each.id, each.thread_id) for each in page.messages]
            if len(found) >= at_most:
                break
        return tuple(found[:at_most])

    @override
    async def labelled(self, label: MailLabel) -> tuple[EmailRef, ...]:
        if (label_id := self._labels.get(label)) is None:
            return ()
        asked = {"labelIds": label_id, "maxResults": _PAGE, "fields": "nextPageToken,messages(id,threadId)"}
        pages = self._pages("messages", asked, _List)
        return tuple(EmailRef(each.id, each.thread_id) for each in [e async for page in pages for e in page.messages])

    @override
    async def is_automatic(self, address: str) -> bool:
        if await self.search(f"list:{address}", 1):
            return True
        lately = await self.search(f"from:{address}", _LATELY)
        return bool(lately) and all(each.automatic for each in lately)

    @override
    async def search(self, text: str, at_most: int) -> tuple[Headers, ...]:
        # What you wrote may ask for Spam or the trash: each one found is still checked
        asked = {"q": f"{text} -in:drafts -in:chats", "maxResults": str(at_most), "fields": "messages(id,threadId)"}
        listed = self._got(await self._link.get(f"{_ME}/messages", asked), _List)
        turns = asyncio.Semaphore(_AT_ONCE)

        async def headers(email_id: str) -> Headers | None:
            async with turns:
                return await self.read_headers(email_id)

        found = await asyncio.gather(*(headers(each.id) for each in listed.messages[:at_most]))
        return tuple(each for each in found if each is not None)

    @override
    async def read_headers(self, email_id: str) -> Headers | None:
        message = await self._read_message(email_id, _HEADERS)
        return message and headers_of(message, self._labels)

    @override
    async def read_email(self, email_id: str) -> Email | None:
        message = await self._read_message(email_id, _WHOLE)
        return message and email_of(message, self._labels)

    @override
    async def read_thread(self, thread_id: str) -> Thread | None:
        answer = await self._link.get(
            f"{_ME}/threads/{thread_id}", _LABELS_ALONE | {"fields": "messages(id,threadId,labelIds)"}
        )
        if answer.status == HTTPStatus.NOT_FOUND:
            return None
        shown = [each for each in self._got(answer, _Thread).messages if not each.label_ids & (_NEVER_READ | _NO_EMAIL)]
        # One after the other: a long thread is rare, and Google counts requests by the second
        read_now = [await self._whole(each.id) for each in shown]
        emails = tuple(email_of(each, self._labels) for each in read_now if each is not None)
        if not emails:
            return None
        ids = frozenset(label for each in shown for label in each.label_ids)
        return Thread(thread_id, emails, labels_of(ids, self._labels))

    @override
    async def read_attachment(self, email_id: str, attachment: Attachment) -> bytes | None:
        if attachment.size > ATTACHMENT_BYTES:
            raise AttachmentTooLargeError
        if not await self._may_be_read(email_id):
            return None
        address = f"{_ME}/messages/{email_id}/attachments/{attachment.external_id}"
        answer = await self._link.get(address, {"fields": "data"})
        return None if answer.status == HTTPStatus.NOT_FOUND else decoded_bytes(self._got(answer, _Data).data)

    @override
    async def ready_labels(self, known: Mapping[MailLabel, str]) -> dict[MailLabel, str]:
        there = await self._all_labels(Permission.MAIL_LABELS)
        ids, names = {each.id for each in there}, {each.name.casefold(): each.id for each in there}
        ready: dict[MailLabel, str] = {}
        for label, name in LABEL_NAMES.items():
            held = known.get(label)
            found = held if held in ids else names.get(name.casefold())
            ready[label] = found or await self._make_label(name)
        return ready

    async def _all_labels(self, needs: Permission) -> list[_Label]:
        listed = await self._link.get(f"{_ME}/labels", {"fields": "labels(id,name)"})
        return self._got(listed, _Labels, needs).labels

    @override
    async def own_labels(self) -> dict[str, str]:
        jesss, names = set(self._labels.values()), {each.casefold() for each in LABEL_NAMES.values()}
        return {
            each.id: each.name
            for each in await self._all_labels(Permission.MAIL_ORGANIZE)
            if OWN_LABEL.fullmatch(each.id) and each.id not in jesss and each.name.casefold() not in names
        }

    @override
    async def places(self, email_ids: Sequence[str]) -> dict[str, frozenset[str]]:
        turns = asyncio.Semaphore(_AT_ONCE)

        async def read_one(email_id: str) -> Message | None:
            async with turns:
                return await self._whole(email_id, _LABELS_ALONE)

        found = await asyncio.gather(*(read_one(each) for each in email_ids))
        return {each.id: each.label_ids for each in found if each and not each.label_ids & (_NEVER_READ | _NO_EMAIL)}

    @override
    async def organize(self, change: MailChange) -> None:
        body = {"ids": list(change.ids), "addLabelIds": list(change.add), "removeLabelIds": list(change.remove)}
        answer = await self._link.send("POST", f"{_ME}/messages/batchModify", {}, body)
        if answer.status == HTTPStatus.NO_CONTENT:
            return
        if answer.status in {HTTPStatus.BAD_REQUEST, HTTPStatus.NOT_FOUND}:
            raise WriteRefusedError
        if answer.status != HTTPStatus.OK:
            self._got(answer, _Labels, Permission.MAIL_ORGANIZE)

    async def _make_label(self, name: str) -> str:
        try:
            made = await self._link.send("POST", f"{_ME}/labels", {}, {"name": name})
        except WriteRefusedError:
            raise UnreachableError from None
        return self._got(made, _Label, Permission.MAIL_LABELS).id

    async def _read_message(self, email_id: str, asked: Mapping[str, str]) -> Message | None:
        return await self._whole(email_id, asked) if await self._may_be_read(email_id) else None

    async def _may_be_read(self, email_id: str) -> bool:
        """It is there, and neither in Spam nor in the trash."""
        message = await self._whole(email_id, _LABELS_ALONE)
        return message is not None and not message.label_ids & (_NEVER_READ | _NO_EMAIL)

    async def _whole(self, email_id: str, asked: Mapping[str, str] = _WHOLE) -> Message | None:
        answer = await self._link.get(f"{_ME}/messages/{email_id}", asked)
        return None if answer.status == HTTPStatus.NOT_FOUND else self._got(answer, Message)

    async def _pages[T: _Page](self, what: str, asked: Mapping[str, str], kind: type[T]) -> AsyncIterator[T]:
        parameters = dict(asked)
        for _ in range(_MAX_PAGES):
            answer = await self._link.get(f"{_ME}/{what}", parameters)
            if answer.status == HTTPStatus.NOT_FOUND:
                raise PositionForgottenError
            page = self._got(answer, kind)
            yield page
            if page.next_page_token is None:
                return
            parameters["pageToken"] = page.next_page_token
        get_logger().warning("A mailbox gave too many pages", what=what)
        raise UnreachableError

    def _got[T: BaseModel](self, answer: Answer, kind: type[T], needs: Permission = Permission.MAIL_READ) -> T:
        return read(answer, kind, api=Api.MAIL, needs=needs, project=self._project)
