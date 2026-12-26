"""What each permission is called at Google (tech §5.1), and which of Google's could send mail."""

from collections.abc import Iterable

from shared.sign_in_contract import Permission

_AUTH = "https://www.googleapis.com/auth"
SCOPES = {
    Permission.CALENDARS_LIST: f"{_AUTH}/calendar.calendarlist.readonly",
    Permission.EVENTS_READ: f"{_AUTH}/calendar.events.readonly",
    Permission.JESS_CALENDAR: f"{_AUTH}/calendar.app.created",
    Permission.OWN_EVENTS_WRITE: f"{_AUTH}/calendar.events.owned",
    Permission.CONTACTS_READ: f"{_AUTH}/contacts.readonly",
    Permission.MAIL_READ: f"{_AUTH}/gmail.readonly",
    Permission.MAIL_LABELS: f"{_AUTH}/gmail.labels",
    # `gmail.drafts.create` can't change a draft (D142). No send method lists either: the send probe checks it
    Permission.MAIL_DRAFTS: f"{_AUTH}/gmail.drafts",
    Permission.MAIL_SEND: f"{_AUTH}/gmail.send",
    Permission.MAIL_ORGANIZE: f"{_AUTH}/gmail.messages.modify",
}
# Google's send methods list these
_SENDING = frozenset(
    {
        "https://mail.google.com/",
        f"{_AUTH}/gmail.modify",
        f"{_AUTH}/gmail.compose",
        f"{_AUTH}/gmail.send",
        f"{_AUTH}/gmail.send.self",
    }
)
# The account's stable id, and nothing else of it: no name, no address
_IDENTITY = "openid"


def asked(permissions: Iterable[Permission]) -> str:
    return " ".join([_IDENTITY, *(SCOPES[each] for each in permissions)])


def granted(scope: str) -> list[Permission]:
    """The permissions in what Google says it granted: some may have been unticked."""
    given = set(scope.split())
    return [permission for permission, name in SCOPES.items() if name in given]


def lets_send(scope: str) -> bool:
    return not _SENDING.isdisjoint(scope.split())
