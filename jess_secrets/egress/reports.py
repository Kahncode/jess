"""
What the runs reached, as the proxy reports it (tech §1.4, §6.1): OpenTelemetry log records, one for each request.

Of each, the host, the method and what came of it are kept until `jess` recorded them with the run, never the path or
anything a request held. One that carried a key is also a use of it, in the vault's record of uses. The proxy reports
within a second, after the request: unlike the broker, `secrets` hears of a use once it was made.
"""

import sqlite3
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from uuid import UUID, uuid7

from google.protobuf.message import DecodeError
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.common.v1.common_pb2 import AnyValue, KeyValue
from opentelemetry.proto.logs.v1.logs_pb2 import LogRecord

from jess_secrets.egress.leases import EgressRuns, KnownRun
from jess_secrets.errors import InvalidValueError, VaultError
from jess_secrets.store import transaction
from jess_secrets.vault import Vault
from shared.core.logging import get_logger
from shared.egress_contract import REACHED_PAGE, Reached, ReachResult

_SCHEMA = """CREATE TABLE IF NOT EXISTS egress_reached (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    run TEXT NOT NULL,
    at TEXT NOT NULL,
    host TEXT NOT NULL,
    method TEXT NOT NULL,
    result TEXT NOT NULL,
    status INTEGER NOT NULL
)"""
_RESULTS = {"allow": ReachResult.REACHED, "reject": ReachResult.REFUSED}
# A host's longest name, with its port; and longer than any method there is
_MAX_HOST, _MAX_METHOD = 260, 32
_HTTPS = ":443"


class EgressReports:
    def __init__(self, vault: Vault, runs: EgressRuns) -> None:
        self._vault = vault
        self._runs = runs

    def take(self, body: bytes) -> None:
        """Keep a batch of the proxy's reports. `InvalidValueError` when it isn't one."""
        try:
            batch = ExportLogsServiceRequest.FromString(body)
        except DecodeError:
            raise InvalidValueError from None
        for record in (each for by in batch.resource_logs for scope in by.scope_logs for each in scope.log_records):
            self._take(record)

    def _take(self, record: LogRecord) -> None:
        about = {each.key: each.value for each in record.attributes}
        run = _run_of(about)
        if run is None or _is_opening(about) or (known := self._runs.known(run)) is None:
            return
        host, method = about["host"].string_value.lower(), about["method"].string_value
        host = _plain(host.removesuffix(_HTTPS), _MAX_HOST)
        at = datetime.fromtimestamp(record.time_unix_nano / 1e9, UTC)
        if _carried_a_key(about):
            self._note_uses(known, run, host)
        result = _RESULTS.get(about["action"].string_value, ReachResult.FAILED)
        row = (str(uuid7()), str(known.user), str(run), at.isoformat(), host, _plain(method, _MAX_METHOD), result)
        with transaction(self._vault.path) as db:
            _ready(db).execute(
                "INSERT INTO egress_reached (id, user_id, run, at, host, method, result, status)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (*row, about["status_code"].int_value),
            )

    def _note_uses(self, known: KnownRun, run: UUID, host: str) -> None:
        try:
            for key in self._runs.keys_at(known, host):
                self._vault.record_use(key.secret_id, connection=key.connection, run=run, host=host)
        except VaultError as error:
            # Deleted since: its history can't have more
            get_logger().warning("A use of a run's key can't be recorded", run=str(run), error=type(error).__name__)

    def reached(self, after: int) -> list[Reached]:
        """The requests after that one, the oldest first, a page at most."""
        with transaction(self._vault.path) as db:
            rows = _ready(db).execute(
                "SELECT seq, id, user_id, run, at, host, method, result, status FROM egress_reached"
                " WHERE seq > ? ORDER BY seq LIMIT ?",
                (after, REACHED_PAGE),
            )
            names = ("seq", "id", "user", "run", "at", "host", "method", "result", "status")
            return [Reached.model_validate(dict(zip(names, row, strict=True))) for row in rows]

    def forget(self, up_to: int) -> None:
        with transaction(self._vault.path) as db:
            _ready(db).execute("DELETE FROM egress_reached WHERE seq <= ?", (up_to,))


def _run_of(about: dict[str, AnyValue]) -> UUID | None:
    """The run it was for. None: refused before the proxy knew whose request it was."""
    if not {"tenant", "host", "method", "action", "status_code"} <= about.keys():
        return None
    try:
        return UUID(_named(about["tenant"].kvlist_value.values, "sub").string_value)
    except ValueError:
        return None


def _is_opening(about: dict[str, AnyValue]) -> bool:
    """Of a tunnel, let through: each request inside it is reported by itself."""
    opening = about["method"].string_value == "CONNECT" and about["action"].string_value == "allow"
    return opening and "response_transforms" not in about


def _carried_a_key(about: dict[str, AnyValue]) -> bool:
    return any(_named(annotations, "swapped").ByteSize() for annotations in _annotations(about))


def _annotations(about: dict[str, AnyValue]) -> Iterator[list[KeyValue]]:
    steps = about["request_transforms"].array_value.values if "request_transforms" in about else []
    for step in steps:
        yield list(_named(step.kvlist_value.values, "annotations").kvlist_value.values)


def _named(pairs: Iterable[KeyValue], name: str) -> AnyValue:
    return next((pair.value for pair in pairs if pair.key == name), AnyValue())


def _plain(text: str, longest: int) -> str:
    """What code in the sandbox wrote, to keep: printable, and no longer than one can be."""
    return "".join(each if each.isprintable() else "?" for each in text[:longest])


def _ready(db: sqlite3.Connection) -> sqlite3.Connection:
    db.execute(_SCHEMA)
    return db
