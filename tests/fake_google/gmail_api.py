"""The Gmail API of the fake Google: a mailbox with its history, threads, labels and drafts."""

import json
import re
from base64 import urlsafe_b64decode
from collections.abc import Callable
from email import message_from_bytes
from email.policy import default
from typing import Any

import httpx2

from tests.fake_google.answers import answer, refused
from tests.fake_google.mailbox import HistoryForgottenError, Mailbox, plain_of
from tests.fake_google.synced import Item

GMAIL_HOST = "gmail.googleapis.com"
_PREFIX = "/gmail/v1/users/me/"
READ, LABELS, DRAFTS, SEND = "gmail.readonly", "gmail.labels", "gmail.drafts", "gmail.send"
MODIFY, SETTINGS = "gmail.messages.modify", "gmail.settings.basic"
# As short as the calendar's, so whoever reads one page only is caught
_PAGE = 2
type _Answer = Callable[[httpx2.Request, Mailbox, tuple[str, ...]], httpx2.Response]


def answer_gmail(request: httpx2.Request, box: Mailbox, granted: set[str]) -> httpx2.Response:
    path = request.url.path.removeprefix(_PREFIX)
    for method, pattern, permissions, answered in _ROUTES:
        if request.method == method and (found := re.fullmatch(pattern, path)):
            # Google looks at the permission first, whatever the rest says: the send probe rests on it
            if not permissions & granted:
                return answer("permission_missing")
            return answered(request, box, found.groups())
    return refused(404, "notFound", "Not Found")


def _profile(_request: httpx2.Request, box: Mailbox, _ids: tuple[str, ...]) -> httpx2.Response:
    return httpx2.Response(200, json={"emailAddress": "alex.example@gmail.com", "historyId": box.position})


def _history(request: httpx2.Request, box: Mailbox, _ids: tuple[str, ...]) -> httpx2.Response:
    asked = request.url.params
    try:
        changes = box.since(asked["startHistoryId"])
    except HistoryForgottenError:
        return refused(404, "notFound", "Requested entity was not found.")
    body = _paged("history", changes, asked) | {"historyId": box.position}
    return httpx2.Response(200, json=body)


def _list(request: httpx2.Request, box: Mailbox, _ids: tuple[str, ...]) -> httpx2.Response:
    asked = request.url.params
    found = [
        {"id": each["id"], "threadId": each["threadId"]}
        for each in box.search(asked.get("q", ""))
        if "labelIds" not in asked or asked["labelIds"] in each["labelIds"]
    ]
    size = int(asked.get("maxResults", 100))
    return httpx2.Response(200, json=_paged("messages", found, asked, size))


def _paged(name: str, items: list[Item], asked: httpx2.QueryParams, size: int = _PAGE) -> dict[str, Any]:
    start, size = int(asked.get("pageToken", 0)), min(size, _PAGE)
    more = {"nextPageToken": str(start + size)} if start + size < len(items) else {}
    return ({name: items[start : start + size]} if items else {}) | more


def _message(request: httpx2.Request, box: Mailbox, ids: tuple[str, ...]) -> httpx2.Response:
    message = box.messages.get(ids[0])
    if message is None:
        return refused(404, "notFound", "Requested entity was not found.")
    return httpx2.Response(200, json=_shown(message, request.url.params, box))


def _shown(message: Item, asked: httpx2.QueryParams, box: Mailbox) -> Item:
    form = asked.get("format", "full")
    if form == "raw":
        box.given.append(message["id"])
        shown = {name: value for name, value in message.items() if name not in {"payload", "raw"}}
        return shown | {"raw": message.get("raw") or box.raw_of(message)}
    shown = {name: value for name, value in message.items() if name != "payload" or form != "minimal"}
    if form == "metadata":
        shown["payload"] = {"headers": message["payload"]["headers"]}
    if form != "minimal":
        box.given.append(message["id"])
    if "snippet" not in asked.get("fields", "snippet"):
        del shown["snippet"]
    return shown


def _thread(request: httpx2.Request, box: Mailbox, ids: tuple[str, ...]) -> httpx2.Response:
    found = [each for each in box.messages.values() if each["threadId"] == ids[0]]
    if not found:
        return refused(404, "notFound", "Requested entity was not found.")
    shown = [_shown(each, request.url.params, box) for each in found]
    return httpx2.Response(200, json={"id": ids[0], "messages": shown})


def _attachment(_request: httpx2.Request, box: Mailbox, ids: tuple[str, ...]) -> httpx2.Response:
    if ids[0] not in box.messages or ids[1] not in box.attachments:
        return refused(404, "notFound", "Requested entity was not found.")
    box.given.append(ids[0])
    data = box.attachments[ids[1]]
    return httpx2.Response(200, json={"size": len(data), "data": data})


def _labels(_request: httpx2.Request, box: Mailbox, _ids: tuple[str, ...]) -> httpx2.Response:
    return httpx2.Response(200, json={"labels": [{"id": key, "name": name} for key, name in box.labels.items()]})


def _new_label(request: httpx2.Request, box: Mailbox, _ids: tuple[str, ...]) -> httpx2.Response:
    name = json.loads(request.content)["name"]
    if name.casefold() in {each.casefold() for each in box.labels.values()}:
        return refused(409, "aborted", "Label name exists or conflicts")
    return httpx2.Response(200, json={"id": box.add_label(name), "name": name, "type": "user"})


def _organize(request: httpx2.Request, box: Mailbox, _ids: tuple[str, ...]) -> httpx2.Response:
    asked = json.loads(request.content)
    if not set(asked["addLabelIds"]) <= box.labels.keys():
        return refused(400, "invalidArgument", "Invalid label")
    # One that is gone is passed over
    for message in (box.messages[each] for each in asked["ids"] if each in box.messages):
        for label in set(asked["addLabelIds"]) - set(message["labelIds"]):
            box.move(message["id"], add=label)
        for label in set(asked["removeLabelIds"]) & set(message["labelIds"]):
            box.move(message["id"], take=label)
    return httpx2.Response(204)


def _draft(request: httpx2.Request, box: Mailbox, ids: tuple[str, ...]) -> httpx2.Response:
    if ids[0] not in box.drafts:
        return refused(404, "notFound", "Requested entity was not found.")
    message = box.messages[box.drafts[ids[0]]]
    return httpx2.Response(200, json={"id": ids[0], "message": _shown(message, request.url.params, box)})


def _write_draft(request: httpx2.Request, box: Mailbox, ids: tuple[str, ...]) -> httpx2.Response:
    if ids and ids[0] not in box.drafts:
        return refused(404, "notFound", "Requested entity was not found.")
    given = json.loads(request.content)["message"]
    email = message_from_bytes(urlsafe_b64decode(given["raw"]), policy=default)
    headers = {name: str(value) for name, value in email.items()}
    text = plain_of(email)
    draft_id = box.put_draft(ids[0] if ids else None, headers, text, given.get("threadId"), given["raw"])
    message = box.messages[box.drafts[draft_id]]
    return httpx2.Response(200, json={"id": draft_id, "message": {name: message[name] for name in ("id", "threadId")}})


def _delete_draft(_request: httpx2.Request, box: Mailbox, ids: tuple[str, ...]) -> httpx2.Response:
    if ids[0] not in box.drafts:
        return refused(404, "notFound", "Requested entity was not found.")
    box.delete_draft(ids[0])
    return httpx2.Response(204)


def _send_message(request: httpx2.Request, box: Mailbox, _ids: tuple[str, ...]) -> httpx2.Response:
    asked = json.loads(request.content)
    if not asked.get("raw"):
        return refused(400, "invalidArgument", "'raw' RFC822 payload message string or uploading message required")
    box.sent.append(request.content)
    if box.loses_sends:
        raise httpx2.ReadError("cut")  # noqa: EM101
    message = box.send(asked["raw"], asked.get("threadId"))
    if box.loses_answers:
        raise httpx2.ReadError("cut")  # noqa: EM101
    return httpx2.Response(200, json={name: message[name] for name in ("id", "threadId")})


def _send_draft(request: httpx2.Request, box: Mailbox, _ids: tuple[str, ...]) -> httpx2.Response:
    if json.loads(request.content).get("id") not in box.drafts:
        return refused(404, "notFound", "Requested entity was not found.")
    box.sent.append(request.content)
    return httpx2.Response(200, json={"id": "sent"})


def _vacation(_request: httpx2.Request, box: Mailbox, _ids: tuple[str, ...]) -> httpx2.Response:
    return httpx2.Response(200, json=box.vacation)


def _set_vacation(request: httpx2.Request, box: Mailbox, _ids: tuple[str, ...]) -> httpx2.Response:
    asked = json.loads(request.content)
    says = asked.get("responseSubject") or asked.get("responseBodyPlainText") or asked.get("responseBodyHtml")
    if asked.get("enableAutoReply") and not says:
        return refused(400, "invalidArgument", "A response subject or body is required")
    box.vacation = {name: value for name, value in asked.items() if value}
    return httpx2.Response(200, json=box.vacation)


_ID = r"([^/]+)"
_ROUTES: tuple[tuple[str, str, set[str], _Answer], ...] = (
    ("GET", "profile", {READ, DRAFTS}, _profile),
    ("GET", "history", {READ}, _history),
    ("GET", "messages", {READ}, _list),
    ("GET", f"messages/{_ID}", {READ}, _message),
    ("POST", "messages/batchModify", {MODIFY}, _organize),
    ("GET", f"messages/{_ID}/attachments/{_ID}", {READ}, _attachment),
    ("GET", f"threads/{_ID}", {READ}, _thread),
    ("GET", "labels", {READ, LABELS, MODIFY}, _labels),
    ("POST", "labels", {LABELS}, _new_label),
    ("GET", f"drafts/{_ID}", {READ, DRAFTS}, _draft),
    ("POST", "drafts", {DRAFTS}, _write_draft),
    ("PUT", f"drafts/{_ID}", {DRAFTS}, _write_draft),
    ("DELETE", f"drafts/{_ID}", {DRAFTS}, _delete_draft),
    ("POST", "messages/send", {SEND}, _send_message),
    ("POST", "drafts/send", {SEND}, _send_draft),
    ("GET", "settings/vacation", {READ, SETTINGS}, _vacation),
    ("PUT", "settings/vacation", {SETTINGS}, _set_vacation),
)
