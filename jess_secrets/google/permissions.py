"""What each permission is called at Google. There is none for mail: this release never asks for it (tech §5.1)."""

from shared.sign_in_contract import Permission

_AUTH = "https://www.googleapis.com/auth"
SCOPES = {
    Permission.CALENDARS_LIST: f"{_AUTH}/calendar.calendarlist.readonly",
    Permission.EVENTS_READ: f"{_AUTH}/calendar.events.readonly",
    Permission.JESS_CALENDAR: f"{_AUTH}/calendar.app.created",
    Permission.OWN_EVENTS_WRITE: f"{_AUTH}/calendar.events.owned",
    Permission.CONTACTS_READ: f"{_AUTH}/contacts.readonly",
}
# The account's stable id, and nothing else of it: no name, no address
_IDENTITY = "openid"


def asked() -> str:
    return " ".join([_IDENTITY, *SCOPES.values()])


def granted(scope: str) -> list[Permission]:
    """The permissions in what Google says it granted: some may have been unticked."""
    given = set(scope.split())
    return [permission for permission, name in SCOPES.items() if name in given]
