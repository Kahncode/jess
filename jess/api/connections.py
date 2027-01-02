"""`/api/connections`: your connected accounts, their sign-ins and their calendars (features §18b, tech §5.1)."""

from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.guard import USER_STATE
from jess.api.secrets import SecureField
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.accounts.catching_up import CaughtUp, catch_up
from jess.commands.accounts.removing import RemovedAccount, remove_account
from jess.commands.calendars.jess_calendar import JessCalendarSetup, YourAnswer, set_up_jess_calendar
from jess.commands.calendars.trying import WritesTest, try_writes
from jess.commands.connections.commands import AddConnection
from jess.commands.connections.drive_limit import tell
from jess.commands.connections.reading import ProblemView, try_connection, try_contacts
from jess.commands.connections.setup import ChangeAccount
from jess.commands.connections.signing_in import change_account, open_client_field, start_sign_in
from jess.commands.connections.views import AccountKind, ConnectionView, list_connections, read_connection
from jess.commands.drive.choosing import ChooseDrive
from jess.commands.drive.showing import DriveTest, try_drive
from jess.commands.mail.choosing import ChooseMail
from jess.commands.mail.opening import wait_for_mail
from jess.commands.mail.setup import MailTest, try_mail
from jess.commands.people.looking_back import Back, LookBack
from jess.commands.secrets.client import SecretsClient
from jess.providers.problems import OF_THE_SIGN_IN
from shared.drive_contract import DriveChoice
from shared.sign_in_contract import MailChoice

router = APIRouter(prefix="/connections", tags=["connections"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such connection"},
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "The vault doesn't answer, or can't be opened"},
}
_NO_CLIENT: dict[int | str, dict[str, Any]] = {
    HTTPStatus.CONFLICT: {"description": "`sign_in_failed`: `refusal` says why, such as `client_refused` with no app"}
}


class SignInAddress(BaseModel):
    """The provider's address to open in this window: good once, within `seconds`."""

    address: str
    seconds: int


class TriedConnection(BaseModel):
    connection: ConnectionView
    # What is wrong, None once it was read
    problem: ProblemView | None
    # What is wrong with its contacts alone, None once one request worked. The connection works without them
    contacts: ProblemView | None
    # What its mail's test found, None when mail is off. The connection works without it
    mail: MailTest | None


class ChangedAccount(BaseModel):
    kind: AccountKind
    space_id: UUID


class HowFarBack(BaseModel):
    back: Back


def _client(request: Request) -> SecretsClient:
    return request.app.state.secrets


@router.get("")
async def get_connections(session: Session) -> list[ConnectionView]:
    """Every connected account, the oldest first, with its calendars and what its secrets are."""
    return await list_connections(session)


@router.post("", responses={HTTPStatus.NOT_FOUND: {"description": "No such space"}})
async def add_connection(session: Session, body: AddConnection) -> Written[ConnectionView]:
    """Add an account to connect. Then its app's client ID and secret, and the sign-in."""
    done = await execute(session, body, actor=Actor.YOU)
    view = await read_connection(session, done.value)
    return Written(change_set_id=done.change_set_id, summary=done.summary, value=view)


@router.patch(
    "/{connection_id}",
    responses=_REFUSED | {HTTPStatus.CONFLICT: {"description": "`signed_in_already`: it is that account's for good"}},
)
async def change_connection(
    request: Request, session: Session, connection_id: UUID, body: ChangedAccount
) -> Written[ConnectionView]:
    """Change the kind or the space of an account that never signed in. Another kind needs another app's codes."""
    change = ChangeAccount(connection_id=connection_id, kind=body.kind, space_id=body.space_id)
    await change_account(session, _client(request), change)
    return Written(change_set_id=None, value=await read_connection(session, connection_id))


@router.put("/{connection_id}/mail", responses={HTTPStatus.NOT_FOUND: _REFUSED[HTTPStatus.NOT_FOUND]})
async def choose_mail(session: Session, connection_id: UUID, body: MailChoice) -> Written[ConnectionView]:
    """What Jess may do in the mailbox. What is turned on is then in `missing`, until a sign-in asks for it."""
    done = await execute(session, ChooseMail(connection_id=connection_id, choice=body), actor=Actor.YOU)
    view = await read_connection(session, connection_id)
    return Written(change_set_id=done.change_set_id, summary=done.summary, value=view)


@router.put("/{connection_id}/drive", responses=_REFUSED)
async def choose_drive(
    request: Request, session: Session, connection_id: UUID, body: DriveChoice
) -> Written[ConnectionView]:
    """
    What Jess sees in Drive, with the folders by Google's ids, as their addresses end.

    Less is so at once: the vault refuses the rest before this answers. More is in `missing` until a sign-in asks for it.
    """
    done = await execute(session, ChooseDrive(connection_id=connection_id, choice=body), actor=Actor.YOU)
    await tell(session, _client(request), connection_id)
    view = await read_connection(session, connection_id)
    return Written(change_set_id=done.change_set_id, summary=done.summary, value=view)


@router.get("/{connection_id}/drive", responses=_REFUSED)
async def read_drive(request: Request, connection_id: UUID) -> DriveTest:
    """
    Drive's test: what stops it, if anything does, and the folders you picked, by the names they have now.

    Apart from the account's test, whose transaction would keep you from choosing less while Google is asked.
    """
    user_id: UUID = request.scope["state"][USER_STATE]
    return await try_drive(request.app.state.database, user_id, _client(request), connection_id)


@router.put(
    "/{connection_id}/people",
    responses={
        HTTPStatus.NOT_FOUND: _REFUSED[HTTPStatus.NOT_FOUND],
        HTTPStatus.CONFLICT: {"description": "`mail_off`: it reads what you sent"},
    },
)
async def look_for_people(session: Session, connection_id: UUID, body: HowFarBack) -> Written[None]:
    """How far back to look for the people you wrote to. From then on, those you write to are added as you do."""
    done = await execute(session, LookBack(connection_id=connection_id, back=body.back), actor=Actor.YOU)
    return Written(change_set_id=done.change_set_id, summary=done.summary, value=None)


@router.post("/{connection_id}/client/fields", responses=_REFUSED)
async def open_client(request: Request, session: Session, connection_id: UUID) -> SecureField:
    """Open a secure field for the app's client ID and secret, as the JSON `{"client_id": …, "client_secret": …}`."""
    return SecureField.of(await open_client_field(session, _client(request), connection_id))


@router.post("/{connection_id}/sign-in", responses=_REFUSED | _NO_CLIENT)
async def sign_in(request: Request, session: Session, connection_id: UUID) -> SignInAddress:
    """Start a sign-in, the first one or another. The provider sends the browser back to Settings, Connections."""
    started = await start_sign_in(session, _client(request), connection_id)
    return SignInAddress(address=started.address, seconds=started.seconds)


@router.post("/{connection_id}/test", responses=_REFUSED)
async def try_now(request: Request, session: Session, connection_id: UUID) -> Written[TriedConnection]:
    """Read the account now: its calendars are updated, or what is wrong is said and kept."""
    await wait_for_mail(session, connection_id)
    problem = await try_connection(session, _client(request), connection_id)
    whole = problem is not None and problem.problem in OF_THE_SIGN_IN
    contacts = problem if whole else await try_contacts(session, _client(request), connection_id)
    mail = await try_mail(session, _client(request), connection_id, drafts=True)
    view = await read_connection(session, connection_id)
    tried = TriedConnection(connection=view, problem=problem, contacts=contacts, mail=mail)
    return Written(change_set_id=None, value=tried)


@router.post("/{connection_id}/catch-up", responses=_REFUSED)
async def catch_up_now(request: Request, session: Session, connection_id: UUID) -> Written[CaughtUp]:
    """After signing in again: find the Jess calendar, read what changed meanwhile, and say if planning goes on."""
    done = await catch_up(session, _client(request), connection_id, datetime.now(UTC))
    return Written(change_set_id=None, value=done)


@router.delete("/{connection_id}", responses=_REFUSED)
async def remove(request: Request, session: Session, connection_id: UUID) -> Written[RemovedAccount]:
    """Remove the account with its sign-in, its app's client and the copy of its events. The provider keeps everything."""
    return Written(change_set_id=None, value=await remove_account(session, _client(request), connection_id))


@router.post("/{connection_id}/jess-calendar", responses=_REFUSED)
async def set_up_calendar(
    request: Request, session: Session, connection_id: UUID, answer: YourAnswer
) -> Written[JessCalendarSetup]:
    """Find the Jess calendar in the account, or make it. `ask`: say which of the candidates it is, or `make_new`."""
    done = await set_up_jess_calendar(session, _client(request), connection_id, answer)
    return Written(change_set_id=None, value=done)


@router.post("/{connection_id}/test-writes", responses=_REFUSED)
async def try_writing(request: Request, session: Session, connection_id: UUID) -> Written[WritesTest]:
    """Write an event to the Jess calendar and remove it, and check that travel time is allowed."""
    test = await try_writes(session, _client(request), connection_id, datetime.now(UTC))
    return Written(change_set_id=None, value=test)
