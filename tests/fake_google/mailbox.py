"""A Gmail mailbox. What a test does to it is done "in Gmail"."""

import re
from base64 import urlsafe_b64decode, urlsafe_b64encode
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from email import message_from_bytes
from email.message import EmailMessage
from email.policy import SMTP, default
from email.utils import format_datetime, parsedate_to_datetime
from itertools import count

from tests.fake_google.synced import Item

_NEVER_LISTED = frozenset({"SPAM", "TRASH"})


class HistoryForgottenError(Exception):
    """Google keeps a mailbox's history for a week or so."""


def coded(text: str | bytes) -> str:
    return urlsafe_b64encode(text.encode() if isinstance(text, str) else text).decode()


def plain_of(email: EmailMessage) -> str:
    body = email.get_body(("plain",))
    return body.get_content() if body else ""


@dataclass
class Mailbox:
    messages: dict[str, Item] = field(default_factory=dict)
    attachments: dict[str, str] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=lambda: {"INBOX": "INBOX", "SENT": "SENT"})
    # The id of the message each draft is now
    drafts: dict[str, str] = field(default_factory=dict)
    # What left, by any way
    sent: list[bytes] = field(default_factory=list)
    # A send cut short: before Gmail made it, or after
    loses_sends: bool = False
    loses_answers: bool = False
    # The messages whose headers or text were given, in order
    given: list[str] = field(default_factory=list)
    # The automatic reply, as Google gives it: what is off or empty is left out
    vacation: Item = field(default_factory=dict)
    _history: list[Item] = field(default_factory=list)
    _oldest: int = 0
    _numbers: count = field(default_factory=lambda: count(1))

    @property
    def position(self) -> str:
        return str(1000 + len(self._history))

    def forget_history(self) -> None:
        self._oldest = len(self._history)
        self._record({})

    def since(self, position: str) -> list[Item]:
        start = int(position) - 1000
        if start < self._oldest:
            raise HistoryForgottenError
        return [each | {"id": str(1001 + start + number)} for number, each in enumerate(self._history[start:])]

    def _record(self, change: Item) -> None:
        self._history.append(change)

    def _told(self, message: Item) -> Item:
        return {name: message[name] for name in ("id", "threadId", "labelIds")}

    def receive(  # noqa: PLR0913 - what an email has
        self,
        subject: str = "Kick-off",
        text: str = "Shall we meet on Monday?",
        *,
        sender: str = "Marta Example <marta@example.com>",
        labels: tuple[str, ...] = ("INBOX", "UNREAD"),
        thread: str | None = None,
        at: datetime | None = None,
        headers: dict[str, str] | None = None,
        attachment: tuple[str, bytes] | None = None,
        html: str | None = None,
    ) -> str:
        """An email arrives, or with the label `SENT`, you sent it. Its id."""
        given = {"From": sender, "To": "alex.example@gmail.com", "Subject": subject} | (headers or {})
        parts: list[Item] = [{"mimeType": "text/plain", "filename": "", "body": {"data": coded(text)}}] if text else []
        if html:
            parts.append({"mimeType": "text/html", "filename": "", "body": {"data": coded(html)}})
        if attachment:
            name, content = attachment
            attachment_id = f"ATT{next(self._numbers)}"
            self.attachments[attachment_id] = coded(content)
            body = {"attachmentId": attachment_id, "size": len(content)}
            parts.append({"mimeType": "application/pdf", "filename": name, "body": body})
        message = self._put(given, {"mimeType": "multipart/mixed", "filename": "", "parts": parts}, labels, thread, at)
        self._record({"messagesAdded": [{"message": self._told(message)}]})
        return message["id"]

    def _put(
        self, headers: dict[str, str], payload: Item, labels: tuple[str, ...], thread: str | None, at: datetime | None
    ) -> Item:
        number = next(self._numbers)
        message_id = f"18f{number:013x}"
        payload["headers"] = [{"name": name, "value": value} for name, value in headers.items()]
        message = {
            "id": message_id,
            "threadId": thread or message_id,
            "labelIds": list(labels),
            "snippet": "The beginning of the text",
            "internalDate": str(int((at or datetime.now(UTC)).timestamp() * 1000)),
            "payload": payload,
        }
        self.messages[message_id] = message
        return message

    def pass_days(self, days: int) -> None:
        """As many days go by with nothing new: every email is that much older. Nothing of it is a change to read."""
        by = timedelta(days=days)
        for message in self.messages.values():
            message["internalDate"] = str(int(message["internalDate"]) - by // timedelta(milliseconds=1))
            for header in message["payload"]["headers"]:
                if header["name"].lower() == "date":
                    header["value"] = format_datetime(parsedate_to_datetime(header["value"]) - by)

    def move(self, message_id: str, *, add: str | None = None, take: str | None = None) -> None:
        """Put a label on an email, or take one off: `TRASH`, `SPAM`."""
        message = self.messages[message_id]
        if add:
            message["labelIds"].append(add)
            self._record({"labelsAdded": [{"message": self._told(message), "labelIds": [add]}]})
        if take:
            message["labelIds"].remove(take)
            self._record({"labelsRemoved": [{"message": self._told(message), "labelIds": [take]}]})

    def search(self, query: str) -> list[Item]:
        """
        `after:`, `before:`, `from:`, `to:`, `list:`, `in:`, `-in:` and words of the subject; the newest first.

        Asked for, it gives Spam and the trash.
        """
        before = re.search(r"\bbefore:(\d+)", query)
        sender, of_list = re.search(r"\bfrom:(\S+)", query), re.search(r"\blist:(\S+)", query)
        after, to = re.search(r"\bafter:(\d+)", query), re.search(r'\bto:"?([^\s"]+)', query)
        places = {each.upper() for each in re.findall(r"(?<!-)\bin:(\w+)", query)}
        words = [each.lower() for each in query.split() if ":" not in each]

        def matches(each: Item) -> bool:
            labels = set(each["labelIds"])
            headers = {one["name"]: one["value"] for one in each["payload"]["headers"]}
            subject = headers["Subject"].lower()
            return (
                "DRAFT" not in labels
                and (not after or int(each["internalDate"]) >= int(after[1]) * 1000)
                and (not before or int(each["internalDate"]) < int(before[1]) * 1000)
                and (not sender or sender[1].lower() in headers["From"].lower())
                and (not to or to[1].lower() in f"{headers.get('To')} {headers.get('Cc')}".lower())
                and (
                    not of_list or of_list[1].replace("@", ".") in headers.get("List-Id", "").lower().replace("@", ".")
                )
                and (not places or bool(labels & places))
                and (bool(places & _NEVER_LISTED) or not labels & _NEVER_LISTED)
                and all(word in subject for word in words)
            )

        return sorted(filter(matches, self.messages.values()), key=lambda each: -int(each["internalDate"]))

    def add_label(self, name: str) -> str:
        label_id = f"Label_{next(self._numbers)}"
        self.labels[label_id] = name
        return label_id

    def raw_of(self, message: Item) -> str:
        """The bytes of a draft you wrote in Gmail."""
        email = EmailMessage(policy=SMTP)
        for each in message["payload"]["headers"]:
            email[each["name"]] = each["value"]
        email.set_content(urlsafe_b64decode(message["payload"]["body"]["data"]).decode())
        return coded(email.as_bytes())

    def send(self, raw: str, thread: str | None) -> Item:
        """An email leaves: it is in Sent."""
        email = message_from_bytes(urlsafe_b64decode(raw), policy=default)
        text = plain_of(email)
        payload: Item = {"mimeType": "text/plain", "filename": "", "body": {"data": coded(text)}}
        message = self._put({name: str(value) for name, value in email.items()}, payload, ("SENT",), thread, None)
        message["payload"]["headers"].append({"name": "From", "value": "Alex Example <alex.example@gmail.com>"})
        self._record({"messagesAdded": [{"message": self._told(message)}]})
        return message

    def sent_texts(self) -> list[str]:
        sent = [each for each in self.messages.values() if "SENT" in each["labelIds"]]
        return [urlsafe_b64decode(each["payload"]["body"]["data"]).decode().strip() for each in sent]

    def text_of(self, draft_id: str) -> str:
        return urlsafe_b64decode(self.messages[self.drafts[draft_id]]["payload"]["body"]["data"]).decode().strip()

    def put_draft(
        self,
        draft_id: str | None,
        headers: dict[str, str],
        text: str,
        thread: str | None = None,
        raw: str | None = None,
    ) -> str:
        """A draft written or changed, by Jess or by you: each time, another message takes its place."""
        draft_id = draft_id or f"r-{next(self._numbers)}"
        payload: Item = {"mimeType": "text/plain", "filename": "", "body": {"data": coded(text)}}
        old = self.messages.pop(self.drafts.get(draft_id, ""), None)
        thread = thread or (old["threadId"] if old else None)
        message = self._put({"Subject": ""} | headers, payload, ("DRAFT",), thread, None)
        message["raw"] = raw
        self.drafts[draft_id] = message["id"]
        self._record({"messagesAdded": [{"message": self._told(message)}]})
        return draft_id

    def delete_draft(self, draft_id: str) -> None:
        del self.messages[self.drafts.pop(draft_id)]
        self._record({})
