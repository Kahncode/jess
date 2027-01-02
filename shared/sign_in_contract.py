"""
Signing in to a provider's account (tech §5.1), as `jess` and the `secrets` container say it to each other.

`secrets` holds the app's client ID and secret, builds the provider's address, exchanges the code and keeps the tokens.
`jess` starts a sign-in, passes on what the redirect brought, and learns which account it was and what it may do. No
token and no client secret is in any of these; the code goes in once, and never comes back out.

Nothing here is Google's own: what each permission is called there is in `jess_secrets.google`.
"""

from collections.abc import Iterable
from enum import StrEnum
from typing import Annotated, Self
from uuid import UUID

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from shared.drive_contract import DriveChoice, DriveSees
from shared.secrets_contract import Connection, Data, KeyText, Line

# Where the provider sends the browser back, under Jess's address. You register the whole of it in your Google app, and
# it is never read from a request
REDIRECT_PATH = "/oauth/google/callback"


class Provider(StrEnum):
    """Stored, and part of what each secret is encrypted with (`connection_name`): never rename one."""

    GOOGLE = "google"


class Permission(StrEnum):
    """What Jess asks an account for, in its own terms. Stored: never rename one."""

    CALENDARS_LIST = "calendars_list"
    EVENTS_READ = "events_read"
    # The calendar Jess makes, and its events
    JESS_CALENDAR = "jess_calendar"
    # Travel time on the main calendar. The provider's permission is wider: the broker narrows it (D39)
    OWN_EVENTS_WRITE = "own_events_write"
    CONTACTS_READ = "contacts_read"
    # All mail, with its labels. Then the labels Jess makes, and its drafts
    MAIL_READ = "mail_read"
    MAIL_LABELS = "mail_labels"
    MAIL_DRAFTS = "mail_drafts"
    MAIL_SEND = "mail_send"
    # Put labels on an email, and archive it
    MAIL_ORGANIZE = "mail_organize"
    # Turn on the mailbox's automatic reply. The provider's permission is wider: the broker narrows it (D207)
    MAIL_AUTO_REPLY = "mail_auto_reply"
    # The files Jess makes
    DRIVE_FILES = "drive_files"
    # The notes of meetings
    DRIVE_MEET = "drive_meet"
    # All of Drive, as no permission is for a folder: `secrets` narrows it (D184)
    DRIVE_READ = "drive_read"
    DRIVE_WRITE = "drive_write"


# Always asked for: calendars and contacts
_ALWAYS = (
    Permission.CALENDARS_LIST,
    Permission.EVENTS_READ,
    Permission.JESS_CALENDAR,
    Permission.OWN_EVENTS_WRITE,
    Permission.CONTACTS_READ,
)
_WITH_MAIL = (Permission.MAIL_READ, Permission.MAIL_LABELS, Permission.MAIL_DRAFTS)
MAIL = frozenset({*_WITH_MAIL, Permission.MAIL_SEND, Permission.MAIL_ORGANIZE, Permission.MAIL_AUTO_REPLY})


class MailChoice(Data):
    """What Jess may do in an account's mailbox (D141): nothing, or read and write drafts, and only then the rest."""

    on: bool = False
    send: bool = False
    organize: bool = False
    auto_reply: bool = False

    @model_validator(mode="after")
    def _only_with_mail(self) -> Self:
        if not self.on and (self.send or self.organize or self.auto_reply):
            msg = "Sending, labelling and automatic replies need mail to be on"
            raise ValueError(msg)
        return self

    def permissions(self) -> tuple[Permission, ...]:
        """What the account is asked for with this choice, calendars and contacts included. Drive's are `drive_permissions`."""
        send = (Permission.MAIL_SEND,) if self.send else ()
        organize = (Permission.MAIL_ORGANIZE,) if self.organize else ()
        auto_reply = (Permission.MAIL_AUTO_REPLY,) if self.auto_reply else ()
        return (*_ALWAYS, *(_WITH_MAIL if self.on else ()), *send, *organize, *auto_reply)


def drive_permissions(choice: DriveChoice) -> tuple[Permission, ...]:
    """What an account is asked for with this choice of what Jess sees in Drive: the files it makes, always."""
    match choice.sees:
        case DriveSees.MADE:
            return (Permission.DRIVE_FILES,)
        case DriveSees.MEET:
            return (Permission.DRIVE_FILES, Permission.DRIVE_MEET)
        case DriveSees.FOLDERS | DriveSees.ALL:
            return (Permission.DRIVE_FILES, Permission.DRIVE_WRITE if choice.write else Permission.DRIVE_READ)


# Drive's permissions that a wider one has in it
_WITHIN = {
    Permission.DRIVE_FILES: frozenset({Permission.DRIVE_WRITE}),
    Permission.DRIVE_MEET: frozenset({Permission.DRIVE_READ, Permission.DRIVE_WRITE}),
    Permission.DRIVE_READ: frozenset({Permission.DRIVE_WRITE}),
}


def lacking(asked: Iterable[Permission], granted: Iterable[Permission]) -> tuple[Permission, ...]:
    """What of `asked` nothing granted gives."""
    held = frozenset(granted)
    return tuple(each for each in asked if each not in held and held.isdisjoint(_WITHIN.get(each, ())))


# The account's stable id at its provider, never an address, which can change
AccountId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,255}$")]


def connection_name(provider: Provider, connection_id: UUID) -> str:
    """How the vault names an account's connection. The broker reads its rules from the part before the colon."""
    return f"{provider}:{connection_id}"


class OAuthClient(Data):
    """The app you made at the provider, as the value of its secret (`Kind.OAUTH_CLIENT`), in JSON."""

    client_id: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, pattern=r"^[0-9]{6,20}(-[a-z0-9_]{1,100})?\.apps\.googleusercontent\.com$"
        ),
    ]
    client_secret: Annotated[KeyText, Field(repr=False)]


def project_of(client_id: str) -> str:
    """The number of the project an app belongs to, which begins its id."""
    return client_id.partition(".")[0].partition("-")[0]


class AccountRef(Data):
    """
    The account a connection is for, as `jess` knows it.

    `label`: what its secrets are called in the inventory, "Google, work account".
    """

    user: UUID
    connection: Connection
    label: Annotated[Line, Field(max_length=60)]
    space_id: UUID | None = None


class OpenClient(Data):
    """
    A secure field for the client ID and secret of a connection's app. They take the place of the ones there were.

    `id`: of the ones the inventory knows and the vault lost.
    """

    account: AccountRef
    id: UUID | None = None


class StartSignIn(Data):
    """
    `asked`: all that is on. The sign-in may have nothing else.

    `adds`: what of it to ask for alone, added to what the account allowed before (D141). `secrets` asks for all of
    `asked` instead when that would bring back something that is off.
    """

    account: AccountRef
    asked: Annotated[tuple[Permission, ...], Field(min_length=1)]
    adds: tuple[Permission, ...] = ()
    # The account it must be, None for a connection that never signed in
    expected: AccountId | None = None
    # The accounts of the other connections: it can't be one of them
    others: Annotated[tuple[AccountId, ...], Field(max_length=100)] = ()
    # Of the token the inventory knows and the vault lost
    token_id: UUID | None = None


class StartedSignIn(Data):
    """The provider's address to open: good once, within `seconds`."""

    address: str
    seconds: int
    # The app it signs in with. An app's id isn't secret: it is in the address too
    client_id: str


# As the provider's redirect brought them: checked by `secrets`, so of any form but their length
_Brought = Annotated[str, Field(max_length=4096)]


class FinishSignIn(Data):
    state: _Brought
    # Exactly one of the two is there
    code: Annotated[_Brought | None, Field(repr=False)] = None
    error: _Brought | None = None


class SignedInAccount(Data):
    """What the vault holds of a connection's sign-in: which account, and what it allowed. Never a token."""

    user: UUID
    connection: Connection
    # The token's secret, which requests name
    secret_id: UUID
    account_id: AccountId
    granted: list[Permission]
    # The provider's project the app belongs to: where its APIs are switched on
    project: str
    # When the sign-in ends by itself, if the provider said so
    expires_at: AwareDatetime | None = None


class SignInRefusal(StrEnum):
    """Why a sign-in, or a request with one, failed. The `error` code `secrets` answers."""

    # Used already, too old, or never given by this Jess
    STATE_REFUSED = "state_refused"
    # You pressed Cancel
    CANCELLED = "sign_in_cancelled"
    OTHER_ACCOUNT = "other_account"
    ACCOUNT_CONNECTED = "account_connected"
    # The provider refuses the client ID or secret: mistyped, replaced or deleted
    CLIENT_REFUSED = "client_refused"
    # The provider refused the exchange, or left out what Jess needs
    SIGN_IN_REFUSED = "sign_in_refused"
    # The provider added a permission that is off, granted some other time. The next sign-in asks for all that is on
    MORE_THAN_ON = "more_than_on"
    ORGANIZATION = "refused_by_organization"
    # The sign-in ended: revoked, expired, or its password changed
    ENDED = "sign_in_ended"
    # `secrets` doesn't know Jess's address, so there is nowhere to come back to
    NO_ADDRESS = "no_address"
