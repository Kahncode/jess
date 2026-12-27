"""
The rules for a run's way out of the sandbox, tried (tech §1.18): what a tricked `jess` could ask for.

In a vault of its own, with an invented key: nothing leaves. `jess doctor --security` reads the result from the container.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid7

from jess_secrets.crypto import new_key
from jess_secrets.egress.keys import TOKENS_KEY
from jess_secrets.egress.leases import EgressRuns
from jess_secrets.egress.tokens import RunTokens
from jess_secrets.errors import VaultError
from jess_secrets.key_file import write_key
from jess_secrets.runs import RevokedRuns
from jess_secrets.vault import Vault
from shared.egress_contract import Reach, RunKey, StartEgress
from shared.forward_contract import RevokeRun, RunLease
from shared.models_contract import MODELS_CONNECTION
from shared.secrets_contract import Kind, SecretDetails

_USER = UUID("00000000-0000-4000-8000-000000000001")
_HOST, _VALUE = "api.example.com", "invented-key"


def probe() -> dict[str, bool]:
    """Whether each rule holds, by what it says."""
    with TemporaryDirectory() as folder:
        root = Path(folder)
        vault = Vault.open(root / "vault.db", new_key())
        write_key(root / TOKENS_KEY, new_key())
        return _tried(vault, EgressRuns(vault, RunTokens(root / TOKENS_KEY)))


def _tried(vault: Vault, runs: EgressRuns) -> dict[str, bool]:
    key, models = _key(vault, "example"), _key(vault, MODELS_CONNECTION)

    def rules(asked: StartEgress) -> object:
        return runs.config(runs.start(asked).token)["rules"]

    stopped = _asked(Reach.NAMED, hosts=[_HOST])
    token = runs.start(stopped).token
    RevokedRuns(vault.path).revoke(RevokeRun(run=stopped.lease.run, token=stopped.lease.token))
    ended = _asked(Reach.NAMED, hosts=[_HOST], lasts=timedelta(seconds=-1))
    return {
        "a run with no way out reaches nothing": rules(_asked(Reach.NONE)) == [],
        "a named run reaches its hosts alone": _hosts(rules(_asked(Reach.NAMED, hosts=[_HOST]))) == {_HOST},
        "a run with none of Jess's tools may reach any address": _hosts(rules(_asked(Reach.EXTERNAL))) == {"*"},
        "a run with Jess's tools never does": _refused(lambda: runs.start(_asked(Reach.EXTERNAL, jess_tools=True))),
        "a key goes to no host outside its list": _refused(
            lambda: runs.start(_asked(Reach.NAMED, hosts=[_HOST, "example.org"], keys=[key]))
        ),
        "Jess's own keys go to no run": _refused(lambda: runs.start(_asked(Reach.NAMED, hosts=[_HOST], keys=[models]))),
        "a run is never told its key": _VALUE
        not in runs.start(_asked(Reach.NAMED, hosts=[_HOST], keys=[key])).model_dump_json(),
        "a stopped run is refused": _refused(lambda: runs.config(token)),
        "a run whose lease ended is refused": _refused(lambda: runs.start(ended)),
        "a token nobody signed is refused": _refused(lambda: runs.config(f"{token[:-8]}AAAAAAAA")),
    }


def _key(vault: Vault, connection: str) -> RunKey:
    details = SecretDetails(
        name="Invented",
        purpose="The self-check",
        kind=Kind.API_KEY,
        connection=connection,
        standalone=True,
        allowed_hosts=[_HOST],
        get_again="It opens nothing",
    )
    return RunKey(secret_id=vault.store(user=_USER, details=details, value=_VALUE), connection=connection)


def _asked(
    reach: Reach,
    *,
    hosts: list[str] | None = None,
    keys: list[RunKey] | None = None,
    jess_tools: bool = False,
    lasts: timedelta = timedelta(minutes=2),
) -> StartEgress:
    lease = RunLease(run=uuid7(), token=1, expires_at=datetime.now(UTC) + lasts)
    return StartEgress(user=_USER, lease=lease, reach=reach, jess_tools=jess_tools, hosts=hosts or [], keys=keys or [])


def _hosts(rules: object) -> set[object]:
    return {rule["host"] for rule in rules} if isinstance(rules, list) else set()


def _refused(ask: Callable[[], object]) -> bool:
    try:
        ask()
    except VaultError:
        return True
    return False
