"""
Signing in to a Google account (tech §5.1), from the app's client ID and secret to the sign-in's token in the vault.

Starting one gives Google's address, with a state and a PKCE challenge. The state is good once, for ten minutes, and
only for the connection it was made for; they live in memory, so a restart forgets them and the page starts again. The
redirect brings it back with a code, which is exchanged here. The account must be the connection's own, and no other
connection's: a sign-in with another one is refused, and its tokens are forgotten.

One more permission is asked for alone, and Google adds all that was ever granted to the project. So that is done only
when none of it is off, and a sign-in that still comes back with more is refused (D141).
"""

import hashlib
import secrets
import threading
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from uuid import UUID

from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from jess_secrets.errors import InvalidValueError, SecretNotFoundError, WrongConnectionError
from jess_secrets.google import oauth
from jess_secrets.google.access import AccessTokens, SignIn, read_client
from jess_secrets.google.allowlist import CALENDAR_HOST, GMAIL_HOST, PEOPLE_HOST, is_google
from jess_secrets.google.drive_limits import DriveChoices
from jess_secrets.google.oauth import Exchanged, SignInError
from jess_secrets.google.permissions import SCOPES
from jess_secrets.google.permissions import asked as scopes_asked
from jess_secrets.vault import Vault
from shared.secrets_contract import Access, Kind, SecretDetails
from shared.sign_in_contract import (
    MAIL,
    REDIRECT_PATH,
    AccountRef,
    FinishSignIn,
    OAuthClient,
    Permission,
    SignedInAccount,
    SignInRefusal,
    StartedSignIn,
    StartSignIn,
    project_of,
)

VALID_FOR = timedelta(minutes=10)
# More under way at once than one person starts: the oldest goes
_MAX_OPEN = 20


@dataclass(frozen=True)
class _Started:
    asked: StartSignIn
    client_secret_id: UUID
    client: OAuthClient = field(repr=False)
    verifier: str = field(repr=False)
    until: datetime
    # How often the connection's account had been removed: one removed since takes no token
    removals: int


class SignIns:
    def __init__(self, vault: Vault, tokens: AccessTokens, origin: str | None, page: str = oauth.ADDRESS) -> None:
        """
        `origin`: Jess's address, None when it isn't known: nothing can come back from Google then.

        `page`: Google's sign-in page.
        """
        self._page = page
        self._vault = vault
        self._tokens = tokens
        self._redirect = f"{origin}{REDIRECT_PATH}" if origin else None
        self._clock = tokens.clock
        # By the hash of their state. Only ever touched on the event loop, so taking one out is atomic
        self._started: dict[bytes, _Started] = {}
        # Held from the check of whose account it is to its token in the vault: two sign-ins may finish at once, each on
        # its own thread, and nothing else stores a token
        self._saving = threading.Lock()
        self._removals: Counter[str] = Counter()
        # What the sign-ins refused for having more brought, by connection. After a restart, one more may be refused
        self._too_much: dict[str, frozenset[str]] = {}

    def save_client(self, account: AccountRef, value: str, lost_id: UUID | None) -> UUID:
        """Save the app's client ID and secret, in place of the ones there were. Their secret's id."""
        check_connection(account.connection)
        try:
            client = OAuthClient.model_validate_json(value).model_dump_json()
        except ValidationError:
            # Without its cause, which quotes the value
            raise InvalidValueError from None
        held = self._vault.find(user=account.user, connection=account.connection, kind=Kind.OAUTH_CLIENT)
        if held is not None:
            self._vault.replace(held, client, user=account.user)
            return held
        details = _details(account, Kind.OAUTH_CLIENT)
        return self._vault.store(user=account.user, details=details, value=client, secret_id=lost_id)

    async def start(self, asked: StartSignIn) -> StartedSignIn:
        account = asked.account
        check_connection(account.connection)
        removals = self._removals[account.connection]
        secret_id, client = await run_in_threadpool(read_client, self._vault, account.user, account.connection)
        if self._redirect is None:
            raise SignInError(SignInRefusal.NO_ADDRESS, account.connection)
        if asked.adds and not await run_in_threadpool(self._can_add, asked):
            asked = asked.model_copy(update={"adds": ()})
        now, state, verifier = self._clock(), secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        kept = [(key, each) for key, each in self._started.items() if each.until > now]
        self._started = dict(kept[-(_MAX_OPEN - 1) :])
        self._started[_hashed(state)] = _Started(asked, secret_id, client, verifier, now + VALID_FOR, removals)
        address = oauth.sign_in_address(
            client, asked, redirect=self._redirect, state=state, verifier=verifier, at=self._page
        )
        seconds = int(VALID_FOR.total_seconds())
        return StartedSignIn(address=str(address), seconds=seconds, client_id=client.client_id)

    async def finish(self, brought: FinishSignIn) -> SignedInAccount:
        """Take what the redirect brought. A state works once, whatever comes with it."""
        started = self._started.pop(_hashed(brought.state), None)
        if started is None or self._redirect is None or started.until <= self._clock():
            raise SignInError(SignInRefusal.STATE_REFUSED)
        connection = started.asked.account.connection
        if self._was_removed(started):
            raise SignInError(SignInRefusal.STATE_REFUSED)
        try:
            exchanged = await self._exchange(started, brought, self._redirect)
            return await run_in_threadpool(self._save_alone, started, exchanged)
        except SignInError as error:
            raise SignInError(error.refusal, connection) from None

    async def _exchange(self, started: _Started, brought: FinishSignIn, redirect: str) -> Exchanged:
        if brought.code is None:
            raise SignInError(oauth.refusal_of(brought.error or ""))
        connection = started.asked.account.connection
        await run_in_threadpool(
            self._vault.record_use, started.client_secret_id, connection=connection, run=None, host=oauth.TOKEN_HOST
        )
        code = oauth.Code(brought.code, started.verifier, redirect)
        return await oauth.exchange(self._tokens.http, started.client, code, self._clock())

    def account(self, user: UUID, connection: str) -> SignedInAccount:
        """The account the vault holds a sign-in of, whether or not it still works. SecretNotFoundError: none."""
        check_connection(connection)
        held = self._held(user, connection)
        if held is None:
            raise SecretNotFoundError
        return _view(user, connection, *held)

    def _held(self, user: UUID, connection: str) -> tuple[UUID, SignIn] | None:
        secret_id = self._vault.find(user=user, connection=connection, kind=Kind.OAUTH_TOKEN)
        if secret_id is None:
            return None
        return secret_id, SignIn.of(self._vault.use(secret_id, user=user, connection=connection).value)

    def _can_add(self, asked: StartSignIn) -> bool:
        """Whether nothing that is off was ever granted, as far as is known here: Google would add it too."""
        connection = asked.account.connection
        held = self._held(asked.account.user, connection)
        return held is not None and self._ever(connection, held[1]) <= _scopes(asked)

    def _ever(self, connection: str, held: SignIn | None) -> frozenset[str]:
        return (held.ever_granted if held else frozenset()) | self._too_much.get(connection, frozenset())

    def _save_alone(self, started: _Started, exchanged: Exchanged) -> SignedInAccount:
        with self._saving:
            # Removed while Google exchanged the code
            if self._was_removed(started):
                raise SignInError(SignInRefusal.STATE_REFUSED)
            return self._save(started, exchanged)

    def _was_removed(self, started: _Started) -> bool:
        return self._removals[started.asked.account.connection] != started.removals

    def forget(self, user: UUID, connection: str) -> None:
        """Delete all the vault holds of a connection. A sign-in under way for it is refused when it finishes."""
        with self._saving:
            self._removals[connection] += 1
            for secret_id in self._vault.delete_connection(connection, user=user):
                self._tokens.drop(secret_id)
            DriveChoices(self._vault.path).forget(user, connection)

    def _save(self, started: _Started, exchanged: Exchanged) -> SignedInAccount:
        asked, account = started.asked, started.asked.account
        user, connection = account.user, account.connection
        secret_id, held = self._held(user, connection) or (None, None)
        own = {each for each in (asked.expected, held.account_id if held else None) if each is not None}
        if own - {exchanged.account_id}:
            raise SignInError(SignInRefusal.OTHER_ACCOUNT)
        # `others` is as old as the start of this sign-in: another one may have finished since
        if exchanged.account_id in asked.others or self._held_elsewhere(user, connection, exchanged.account_id):
            raise SignInError(SignInRefusal.ACCOUNT_CONNECTED)
        if asked.adds and not exchanged.scopes <= _scopes(asked):
            self._too_much[connection] = self._ever(connection, None) | exchanged.scopes
            raise SignInError(SignInRefusal.MORE_THAN_ON)
        lasts = exchanged.lasts_seconds
        sign_in = SignIn(
            client_id=started.client.client_id,
            refresh_token=exchanged.refresh_token,
            account_id=exchanged.account_id,
            granted=exchanged.granted,
            lets_send=exchanged.lets_send,
            ever_granted=self._ever(connection, held) | exchanged.scopes,
            expires_at=self._clock() + timedelta(seconds=lasts) if lasts else None,
        )
        value = sign_in.model_dump_json()
        if secret_id is not None:
            self._vault.replace(
                secret_id, value, user=user, expires_at=sign_in.expires_at, access=_access(sign_in.granted)
            )
        else:
            access = _access(sign_in.granted)
            details = _details(account, Kind.OAUTH_TOKEN, access=access, expires_at=sign_in.expires_at)
            secret_id = self._vault.store(user=user, details=details, value=value, secret_id=asked.token_id)
        self._tokens.keep(secret_id, exchanged.refresh_token, exchanged.access)
        return _view(user, connection, secret_id, sign_in)

    def _held_elsewhere(self, user: UUID, connection: str, account_id: str) -> bool:
        """Whether the vault holds a sign-in with this account under another of the user's connections."""
        others = self._vault.connections(user, Kind.OAUTH_TOKEN) - {connection}
        return any(self.account(user, each).account_id == account_id for each in others if is_google(each))


def check_connection(connection: str) -> None:
    if not is_google(connection):
        raise WrongConnectionError


def _scopes(asked: StartSignIn) -> frozenset[str]:
    """All that is on, in Google's names."""
    return frozenset(scopes_asked(asked.asked).split())


def _hashed(state: str) -> bytes:
    return hashlib.sha256(state.encode()).digest()


def _view(user: UUID, connection: str, secret_id: UUID, sign_in: SignIn) -> SignedInAccount:
    return SignedInAccount(
        user=user,
        connection=connection,
        secret_id=secret_id,
        account_id=sign_in.account_id,
        granted=sign_in.granted,
        project=project_of(sign_in.client_id),
        expires_at=sign_in.expires_at,
    )


def _access(granted: list[Permission]) -> Access:
    """What the sign-in may do, and where it may go: to Gmail only once you allowed mail."""
    mail = [GMAIL_HOST] if any(each in MAIL for each in granted) else []
    return Access(
        scopes=[SCOPES[each] for each in granted],
        allowed_hosts=[CALENDAR_HOST, PEOPLE_HOST, *mail, oauth.TOKEN_HOST],
        purpose=f"To read your {'mail, ' if mail else ''}calendars and contacts, and write "
        f"{'drafts, ' if mail else ''}the Jess calendar and files in Drive",
    )


def _details(
    account: AccountRef, kind: Kind, *, access: Access | None = None, expires_at: datetime | None = None
) -> SecretDetails:
    given = access or Access(scopes=[], allowed_hosts=[oauth.TOKEN_HOST], purpose="To sign in to your Google account")
    client = access is None
    return SecretDetails(
        name=f"{account.label}, app" if client else account.label,
        purpose=given.purpose,
        kind=kind,
        connection=account.connection,
        standalone=False,
        space_id=account.space_id,
        scopes=given.scopes,
        allowed_hosts=given.allowed_hosts,
        expires_at=expires_at,
        get_again="Google Cloud, Clients, a new secret for your app" if client else "Sign in again at Google",
    )
