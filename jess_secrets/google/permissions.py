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
    # Google has none for the automatic reply alone: this one is for filters and other settings too (D207)
    Permission.MAIL_AUTO_REPLY: f"{_AUTH}/gmail.settings.basic",
    Permission.DRIVE_FILES: f"{_AUTH}/drive.file",
    Permission.DRIVE_MEET: f"{_AUTH}/drive.meet.readonly",
    # Of the whole Drive: Google has none for a folder. `drive_limits` keeps to what you picked
    Permission.DRIVE_READ: f"{_AUTH}/drive.readonly",
    Permission.DRIVE_WRITE: f"{_AUTH}/drive",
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


def granted(scopes: frozenset[str]) -> list[Permission]:
    """The permissions in what Google says it granted: some may have been unticked."""
    return [permission for permission, name in SCOPES.items() if name in scopes]


def lets_send(scopes: frozenset[str]) -> bool:
    return not _SENDING.isdisjoint(scopes)
