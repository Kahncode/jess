"""
The runs with a way out of the sandbox, kept in the vault's file so that a restart forgets none (tech §1.4).

One is kept with its run's lease: once that ended, or `jess` said the run was stopped (`jess_secrets.runs`), the proxy is
told to refuse it. Its keys are in the vault, read again for each answer, so one replaced or deleted counts at once.
"""

import secrets as randomness
import sqlite3
from datetime import UTC, datetime, timedelta
from uuid import UUID

from pydantic import BaseModel

from jess_secrets.effects import AllowedEffects, Opening
from jess_secrets.egress.policies import GivenKey, OpenedKey, config_for
from jess_secrets.egress.tokens import RunTokens
from jess_secrets.errors import (
    DamagedSecretError,
    EffectNotAllowedError,
    EgressNotAllowedError,
    RunRevokedError,
    SecretNotFoundError,
    WrongConnectionError,
)
from jess_secrets.google import allowlist, maps
from jess_secrets.runs import RevokedRuns
from jess_secrets.store import transaction
from jess_secrets.vault import Vault
from shared.egress_contract import Egress, Reach, RunKey, StartEgress, WidenEgress
from shared.forward_contract import RunLease
from shared.models_contract import PLACE_HOSTS
from shared.secrets_contract import Kind

_SCHEMA = """CREATE TABLE IF NOT EXISTS egress_runs (
    run TEXT PRIMARY KEY,
    user_id TEXT NOT NULL,
    fence INTEGER NOT NULL,
    expires_at TEXT NOT NULL,
    token TEXT NOT NULL UNIQUE,
    policy TEXT NOT NULL
)"""
# As long as a report of what it reached may still come
_KEPT = timedelta(days=1)
# As `StartEgress` allows
_MOST_HOSTS = 100
# What Jess itself uses is never a run's: it goes through Jess's tools (D166)
_FOR_RUNS = frozenset({Kind.API_KEY, Kind.BOT_TOKEN})


class Policy(BaseModel):
    reach: Reach
    hosts: list[str]
    domains: list[str]
    keys: list[GivenKey]


class KnownRun(BaseModel):
    user: UUID
    policy: Policy


class EgressRuns:
    def __init__(self, vault: Vault, tokens: RunTokens) -> None:
        self._vault = vault
        self._tokens = tokens
        self._revoked = RevokedRuns(vault.path)
        self._effects = AllowedEffects(vault.path)

    def start(self, asked: StartEgress) -> Egress:
        """Give the run its way out, once: the same lease again is given anew, which voids what it had."""
        if asked.reach is Reach.EXTERNAL and asked.jess_tools:
            raise EgressNotAllowedError
        self._revoked.check(asked.lease)
        keys = [self._given(asked.user, key) for key in asked.keys]
        policy = Policy(reach=asked.reach, hosts=asked.hosts, domains=asked.domains, keys=keys)
        self._config(asked.user, policy)  # raises for a key that can't go to its hosts
        if asked.effect is not None:
            # Last, as it uses the yes up: a second browser is never opened for it
            if asked.effect.grant is None:
                raise EffectNotAllowedError
            self._effects.take(Opening(asked.user, asked.lease), asked.effect)
        lease, token = asked.lease, self._tokens.sign(asked.lease)
        now = datetime.now(UTC)
        with transaction(self._vault.path) as db:
            _ready(db).execute("DELETE FROM egress_runs WHERE expires_at < ?", (_text(now - _KEPT),))
            newer = "SELECT 1 FROM egress_runs WHERE run = ? AND fence > ?"
            if db.execute(newer, (str(lease.run), lease.token)).fetchone():
                raise RunRevokedError
            db.execute(
                "INSERT OR REPLACE INTO egress_runs VALUES (?, ?, ?, ?, ?, ?)",
                (
                    str(lease.run),
                    str(asked.user),
                    lease.token,
                    _text(lease.expires_at),
                    token,
                    policy.model_dump_json(),
                ),
            )
        return Egress(token=token, placeholders={key.secret_id: key.placeholder for key in keys})

    def renew(self, lease: RunLease) -> None:
        """The run goes on. `RunRevokedError` when it was stopped, or its lease ended: an ended one never comes back."""
        self._revoked.check(lease)
        current = "run = ? AND fence = ? AND expires_at > ?"
        values = (_text(lease.expires_at), str(lease.run), lease.token, _text(datetime.now(UTC)))
        with transaction(self._vault.path) as db:
            renewed = _ready(db).execute(f"UPDATE egress_runs SET expires_at = ? WHERE {current}", values)  # noqa: S608
            if renewed.rowcount == 0:
                raise RunRevokedError

    def widen(self, asked: WidenEgress) -> None:
        """More of the same, for a run that goes on. Never for one with a key, which goes to its own hosts alone."""
        self._revoked.check(asked.lease)
        current = "run = ? AND fence = ? AND expires_at > ?"
        values = (str(asked.lease.run), asked.lease.token, _text(datetime.now(UTC)))
        with transaction(self._vault.path) as db:
            found = _ready(db).execute(f"SELECT policy FROM egress_runs WHERE {current}", values).fetchone()  # noqa: S608
            if found is None:
                raise RunRevokedError
            policy = Policy.model_validate_json(found[0])
            hosts = list(dict.fromkeys([*policy.hosts, *asked.hosts]))
            if policy.reach is not Reach.NAMED or policy.keys or len(hosts) > _MOST_HOSTS:
                raise EgressNotAllowedError
            widened = policy.model_copy(update={"hosts": hosts}).model_dump_json()
            db.execute("UPDATE egress_runs SET policy = ? WHERE run = ?", (widened, str(asked.lease.run)))

    def config(self, token: str) -> dict[str, object]:
        """What the proxy lets this token do now. An error for one that may do nothing any more."""
        if not self._tokens.check(token):
            raise RunRevokedError
        with transaction(self._vault.path) as db:
            query = "SELECT run, fence, expires_at, user_id, policy FROM egress_runs WHERE token = ?"
            found = _ready(db).execute(query, (token,)).fetchone()
        if found is None:
            raise RunRevokedError
        self._revoked.check(RunLease(run=found[0], token=found[1], expires_at=found[2]))
        user, policy = UUID(found[3]), Policy.model_validate_json(found[4])
        return self._config(user, policy)

    def known(self, run: UUID) -> KnownRun | None:
        """A run there was, also once it ended."""
        with transaction(self._vault.path) as db:
            query = "SELECT user_id, policy FROM egress_runs WHERE run = ?"
            found = _ready(db).execute(query, (str(run),)).fetchone()
        return KnownRun(user=found[0], policy=Policy.model_validate_json(found[1])) if found else None

    def keys_at(self, known: KnownRun, host: str) -> list[GivenKey]:
        """The run's keys a request to this host was sent with: all those it lists, as the proxy requires each."""
        return [key for key in known.policy.keys if host in self._opened(known.user, key).allowed_hosts]

    def _config(self, user: UUID, policy: Policy) -> dict[str, object]:
        keys = [self._opened(user, key) for key in policy.keys]
        return config_for(policy.reach, policy.hosts, keys, policy.domains)

    def _given(self, user: UUID, key: RunKey) -> GivenKey:
        given = GivenKey(key.secret_id, key.connection, _random("jess-placeholder-"), _random("jess-stage-"))
        opened = self._opened(user, given)
        # The proxy puts it in a header as it is
        if not opened.value or not opened.value.isprintable():
            raise EgressNotAllowedError
        return given

    def _opened(self, user: UUID, key: GivenKey) -> OpenedKey:
        connection = key.connection
        if connection in PLACE_HOSTS or maps.is_maps(connection) or allowlist.is_google(connection):
            raise EgressNotAllowedError
        try:
            if self._vault.kind_of(key.secret_id, user=user) not in _FOR_RUNS:
                raise EgressNotAllowedError
            secret = self._vault.use(key.secret_id, user=user, connection=connection)
        except SecretNotFoundError, WrongConnectionError, DamagedSecretError:
            raise EgressNotAllowedError from None
        return OpenedKey(key, secret.value, secret.allowed_hosts)


def _random(prefix: str) -> str:
    return prefix + randomness.token_urlsafe(32)


def _ready(db: sqlite3.Connection) -> sqlite3.Connection:
    db.execute(_SCHEMA)
    return db


def _text(at: datetime) -> str:
    return at.astimezone(UTC).isoformat()
