"""
Where a provider sends the browser back after a sign-in (tech §1.9, §5.1), beside `/api` and its guard.

The browser comes from another site, so it doesn't send the session's cookie (SameSite=Strict). What proves the request
is its state: `secrets` made it for a signed-in user, takes it once, and says whose sign-in it is. Without a good one
nothing is read or written. The code goes to `secrets` unread, and the answer is a redirect to an address without it.
"""

from http import HTTPStatus
from urllib.parse import urlencode
from uuid import UUID

from fastapi import APIRouter, Request
from starlette.responses import RedirectResponse

from jess.commands import CommandError
from jess.commands.accounts.new_home import ask_new_home
from jess.commands.connections.reading import read_account, save_account
from jess.commands.connections.views import read_connection
from jess.commands.mail.opening import wait_for_mail
from jess.commands.mail.setup import try_mail
from jess.commands.mcp.managing import try_server
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.recording import record_secret_events
from jess.commands.secrets.refusals import ServerRefusedError, SignInFailedError
from jess.db.database import Database
from jess.db.pause import refuse_while_read_only
from jess.db.user import set_user
from shared.core.logging import get_logger
from shared.mcp_contract import MCP_REDIRECT_PATH, FinishMcpSignIn, McpRefusal
from shared.sign_in_contract import REDIRECT_PATH, FinishSignIn, SignedInAccount, SignInRefusal

router = APIRouter(tags=["connections"])
_PAGE = "/settings/connections"
# Longer than anything a provider sends: `secrets` would refuse it, with an error that quotes it
_MAX_LENGTH = 4096
_NEVER_KEPT = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"}


@router.get(REDIRECT_PATH, include_in_schema=False)
async def signed_in(request: Request) -> RedirectResponse:
    """
    Finish the sign-in, read the account, and go back to Settings.

    There, `connected` is the connection that signed in, whose setup goes on, `reconnected` one that had been set up
    before; or `sign_in` says why it failed, with its `connection` when the state was good.
    """
    database: Database = request.app.state.database
    client: SecretsClient = request.app.state.secrets
    try:
        connection_id, account, again = await _finish(database, client, _brought(request))
    except SignInFailedError as error:
        whose = {"connection": str(_id_of(error.connection))} if error.connection else {}
        return _back(sign_in=error.refusal.value, **whose)
    except CommandError as error:
        return _back(sign_in=error.code)
    try:
        # Apart from the sign-in, which holds whatever this finds
        async with database.transaction(user_id=account.user) as session:
            await wait_for_mail(session, connection_id)
            await read_account(session, client, connection_id, account)
            # The Jess calendar's account may be back, or this one may hold a new one
            await ask_new_home(session)
            await try_mail(session, client, connection_id)
    except CommandError as error:
        get_logger().warning("An account just signed in to wasn't read", error=error.code)
    return _back(**{"reconnected" if again else "connected": str(connection_id)})


async def _finish(
    database: Database, client: SecretsClient, brought: FinishSignIn
) -> tuple[UUID, SignedInAccount, bool]:
    """The connection, its account, and whether it was set up before: read, with no box left unticked, or broken since."""
    async with database.transaction() as session:
        await refuse_while_read_only(session)
        account = await client.finish_sign_in(brought)
        await set_user(session, account.user)
        connection_id = _id_of(account.connection)
        before = await read_connection(session, connection_id)
        again = before.last_read_at is not None and (before.broken_since is not None or not before.missing)
        await save_account(session, client, connection_id, account)
    return connection_id, account, again


@router.get(MCP_REDIRECT_PATH, include_in_schema=False)
async def server_signed_in(request: Request) -> RedirectResponse:
    """The same for a server you connected by its address: `server` is the one that signed in, whose tools are listed."""
    database: Database = request.app.state.database
    client: SecretsClient = request.app.state.secrets
    given = _given(request, "state", "code", "error", "iss")
    if given is None:
        return _back(sign_in=McpRefusal.STATE_REFUSED.value)
    try:
        async with database.transaction() as session:
            await refuse_while_read_only(session)
            signed_in = await client.finish_server_sign_in(FinishMcpSignIn.model_validate(given))
            await set_user(session, signed_in.user)
            await record_secret_events(session, client)
    except ServerRefusedError as error:
        whose = {"server": str(_id_of(error.connection))} if error.connection else {}
        return _back(sign_in=error.refusal.value, **whose)
    except CommandError as error:
        return _back(sign_in=error.code)
    server_id = _id_of(signed_in.connection)
    try:
        async with database.transaction(user_id=signed_in.user) as session:
            await try_server(session, client, server_id)
    except CommandError as error:
        get_logger().warning("A server just signed in to didn't list its tools", error=error.code)
    return _back(server=str(server_id))


def _given(request: Request, *names: str) -> dict[str, str | None] | None:
    """What the redirect brought. None: no state, or longer than anything a service sends."""
    given = {name: request.query_params.get(name) for name in names}
    if not given["state"] or any(len(value) > _MAX_LENGTH for value in given.values() if value):
        return None
    return given


def _brought(request: Request) -> FinishSignIn:
    if (given := _given(request, "state", "code", "error")) is None:
        raise SignInFailedError(SignInRefusal.STATE_REFUSED)
    return FinishSignIn.model_validate(given)


def _id_of(connection: str) -> UUID:
    return UUID(connection.partition(":")[2])


def _back(**said: str) -> RedirectResponse:
    return RedirectResponse(f"{_PAGE}?{urlencode(said)}", status_code=HTTPStatus.SEE_OTHER, headers=_NEVER_KEPT)
