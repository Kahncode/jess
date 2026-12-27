"""
The sandbox's proxy for tests: the real one, between the real `secrets` and a client in the place of a run.

It runs with the files of `deploy/egress/`.

The program is the one of the image `deploy/compose.yaml` pins, which CI takes out of it: its path in
`JESS_TEST_EGRESS_PROXY`, or `iron-proxy` on the PATH. Without either, the tests are skipped.
"""

import json
import os
import re
import shlex
import shutil
import ssl
import subprocess
import threading
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http.client import HTTPConnection, HTTPResponse, HTTPSConnection
from ipaddress import ip_network
from pathlib import Path
from queue import SimpleQueue
from uuid import UUID, uuid7

import httpx2
import pytest
import yaml
from fastapi import FastAPI, Request, Response
from pydantic import SecretStr

from jess_secrets.api import Proxy, create_app
from jess_secrets.callers import PROXY_PATH
from jess_secrets.crypto import new_key
from jess_secrets.egress.keys import CA_CERTIFICATE, TOKENS_KEY, create_keys
from jess_secrets.vault import Vault
from shared.egress_contract import Egress, Reach, Reached, RunKey
from shared.forward_contract import RunLease
from tests.egress_outside import PUBLIC, Outside, names_server, outside
from tests.secrets_service import TOKEN, details
from tests.serving import served

SHIPPED = Path(__file__).parents[1] / "deploy" / "egress"
CREDENTIAL = "the-proxy-s-credential"
USER = UUID("01900000-0000-7000-8000-000000000001")
VALUE = "sk-invented.8c1e-aa"
NAMES = {
    "api.example.com": PUBLIC,
    "other.example.org": PUBLIC,
    # Public names, and what they turn out to be once resolved
    "loopback.example.net": "127.0.0.1",
    "as-ipv6.example.net": "::ffff:127.0.0.1",
    "tailnet.example.net": "100.100.7.7",
    # A container's name, as Docker's own names' server answers
    "postgres": "172.18.0.3",
}


def program() -> str:
    if given := os.environ.get("JESS_TEST_EGRESS_PROXY"):
        assert Path(given).is_file(), f"JESS_TEST_EGRESS_PROXY names no file: {given}"
        return given
    if found := shutil.which("iron-proxy"):
        return found
    pytest.skip("iron-proxy isn't here: name its program in JESS_TEST_EGRESS_PROXY (docs/as-built/egress.md)")


@dataclass
class Answer:
    status: int
    location: str | None = None
    body: bytes = b""


@dataclass
class ARun:
    """What a run in the sandbox has: the proxy's address, its token, and the authority to trust."""

    lease: RunLease
    given: Egress
    proxy: int
    trusts: Path

    def placeholder(self, key: RunKey) -> str:
        return self.given.placeholders[key.secret_id]

    def get(
        self, host: str, path: str = "/", *, token: str | None = None, method: str = "GET", **headers: str
    ) -> Answer:
        """Over HTTPS, through the proxy. Its own refusal of a tunnel counts as the answer."""
        name, _, port = host.partition(":")
        to = HTTPSConnection(
            "127.0.0.1", self.proxy, timeout=10, context=ssl.create_default_context(cafile=self.trusts)
        )
        token = self.given.token if token is None else token
        to.set_tunnel(name, int(port or 443), {"Proxy-Authorization": f"Bearer {token}"} if token else {})
        try:
            to.request(method, path, headers={name.replace("_", "-"): value for name, value in headers.items()})
        except OSError as error:
            # The status follows, such as 403 Forbidden
            _, _, said = str(error).partition("Tunnel connection failed: ")
            if not said:
                raise
            return Answer(int(said.split()[0]))
        else:
            return _read(to.getresponse())
        finally:
            to.close()

    def get_in_clear(self, host: str, **headers: str) -> Answer:
        to = HTTPConnection("127.0.0.1", self.proxy, timeout=10)
        try:
            to.request(
                "GET", f"http://{host}/", headers={"Proxy-Authorization": f"Bearer {self.given.token}"} | headers
            )
            return _read(to.getresponse())
        finally:
            to.close()


def _read(response: HTTPResponse) -> Answer:
    return Answer(response.status, response.headers["Location"], response.read())


@dataclass
class Bench:
    vault: Vault
    jess: httpx2.Client
    secrets_port: int
    stop_secrets: threading.Event
    secrets_stopped: threading.Event
    # One for each report of the proxy that `secrets` took
    reports: SimpleQueue[None]
    outside: Outside
    folder: Path
    proxy: int = 0
    log: list[str] = field(default_factory=list)

    def key(self, *hosts: str, value: str = VALUE, connection: str = "example") -> RunKey:
        about = details(connection, allowed_hosts=list(hosts))
        return RunKey(secret_id=self.vault.store(user=USER, details=about, value=value), connection=connection)

    def run(self, *hosts: str, keys: tuple[RunKey, ...] = (), reach: Reach | None = None) -> ARun:
        lease = RunLease(run=uuid7(), token=1, expires_at=datetime.now(UTC) + timedelta(minutes=2))
        asked = {
            "user": str(USER),
            "lease": lease.model_dump(mode="json"),
            "reach": reach or (Reach.NAMED if hosts else Reach.NONE),
            "jess_tools": False,
            "hosts": hosts,
            "keys": [key.model_dump(mode="json") for key in keys],
        }
        answer = self.jess.post("/egress", json=asked)
        assert answer.status_code == 201, answer.text
        given = Egress.model_validate_json(answer.content)
        return ARun(lease, given, self.proxy, self.folder / "sandbox" / CA_CERTIFICATE)

    def reached(self, wanted: int) -> list[Reached]:
        """Once the proxy reported that many requests, which it does within a second."""
        while len(answered := self.jess.get("/egress/reached").json()) < wanted:
            self.reports.get(timeout=10)
        found = [Reached.model_validate(each) for each in answered]
        assert len(found) == wanted
        return found


@contextmanager
def egress_bench(folder: Path, answers_last: str | None = None) -> Iterator[Bench]:
    """`answers_last`: how long the proxy uses an answer of `secrets`, in the place of what is shipped."""
    binary = program()
    keys = {name: folder / name for name in ("proxy", "tokens", "sandbox")}
    for each in keys.values():
        each.mkdir()
    create_keys(keys["proxy"], keys["tokens"], keys["sandbox"])
    vault = Vault.open(folder / "vault.db", new_key())
    public = [name for name, address in NAMES.items() if address == PUBLIC]
    proxy = Proxy(SecretStr(CREDENTIAL), keys["tokens"] / TOKENS_KEY)
    app = create_app(vault, SecretStr(TOKEN), Path("no backups folder"), proxy=proxy)
    reports = _reports_of(app)
    with outside(folder, public) as service, names_server(NAMES) as names, _secrets(app) as secrets:
        address, stop, stopped = secrets
        headers = {"Authorization": f"Bearer {TOKEN}"}
        with httpx2.Client(base_url=address, headers=headers, timeout=10) as jess:
            port = int(address.rpartition(":")[2])
            bench = Bench(vault, jess, port, stop, stopped, reports, service, folder)
            with _proxy(bench, binary, address, names, answers_last):
                yield bench


def _reports_of(app: FastAPI) -> SimpleQueue[None]:
    taken: SimpleQueue[None] = SimpleQueue()

    @app.middleware("http")
    async def tell(request: Request, answer: Callable[[Request], Awaitable[Response]]) -> Response:
        answered = await answer(request)
        if request.url.path == f"{PROXY_PATH}reports":
            taken.put(None)
        return answered

    return taken


@contextmanager
def _secrets(app: FastAPI) -> Iterator[tuple[str, threading.Event, threading.Event]]:
    """Its address, what stops it before the end, and whether it has."""
    stop, stopped, ready = threading.Event(), threading.Event(), threading.Event()
    addresses: list[str] = []

    def serve() -> None:
        with served(app) as address:
            addresses.append(address)
            ready.set()
            stop.wait()
        stopped.set()

    thread = threading.Thread(target=serve)
    thread.start()
    try:
        assert ready.wait(10)
        yield addresses[0], stop, stopped
    finally:
        stop.set()
        thread.join(10)


@contextmanager
def _proxy(bench: Bench, binary: str, secrets: str, names: str, answers_last: str | None) -> Iterator[None]:
    """The shipped files, with the container's paths and addresses replaced, and `answers_last` if given."""
    credential = bench.folder / "egress_token"
    credential.write_text(CREDENTIAL, encoding="utf-8")
    config = (SHIPPED / "config.yaml").read_text(encoding="utf-8")
    if answers_last:
        config, replaced = re.subn(r'(fresh_for|stale_for): "\w+"', rf'\1: "{answers_last}"', config)
        assert replaced == 2
    ours = bench.folder / "config.yaml"
    ours.write_text(
        config.replace("/run/jess/egress-keys", str(bench.folder / "proxy")).replace("http://secrets:8082", secrets),
        encoding="utf-8",
    )
    start = (SHIPPED / "start.sh").read_text(encoding="utf-8").replace("http://secrets:8082", secrets)
    for path, here in (
        ("/run/secrets/egress_token", credential),
        ("/run/jess/egress-keys/run-tokens.pub", bench.folder / "proxy" / "run-tokens.pub"),
        ("/etc/jess/egress/config.yaml", ours),
    ):
        assert path in start
        start = start.replace(path, shlex.quote(str(here)))
    start = start.replace("exec iron-proxy", f"exec {shlex.quote(binary)}")
    denied = yaml.safe_load(config)["proxy"]["upstream_deny_cidrs"]
    environment = {
        "PATH": os.environ["PATH"],
        "SSL_CERT_FILE": str(bench.folder / "outside.crt"),
        "IRON_DNS_UPSTREAM_RESOLVER": names,
        "IRON_PROXY_UPSTREAM_DENY_CIDRS": ",".join(_without_the_outside(denied)),
        "IRON_LOG_LEVEL": "debug",
        "OTEL_BLRP_SCHEDULE_DELAY": "50",
    } | dict.fromkeys(
        ("IRON_PROXY_TUNNEL_LISTEN", "IRON_PROXY_HTTP_LISTEN", "IRON_PROXY_HTTPS_LISTEN", "IRON_METRICS_LISTEN"),
        "127.0.0.1:0",
    )
    with subprocess.Popen(  # noqa: S603 - the shipped script
        ["/bin/sh", "-c", start], env=environment, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    ) as process:
        listening = threading.Event()

        def read() -> None:
            for line in process.stdout or ():
                bench.log.append(line)
                if "tunnel proxy starting" in line:
                    bench.proxy = int(json.loads(line)["addr"].rpartition(":")[2])
                    listening.set()
            listening.set()

        reader = threading.Thread(target=read)
        reader.start()
        try:
            assert listening.wait(10)
            assert bench.proxy, "".join(bench.log)
            yield
        finally:
            process.terminate()
            reader.join(10)


def _without_the_outside(denied: list[str]) -> list[str]:
    """The shipped list, but for the one address that stands for the public ones."""
    loopback, public = ip_network("127.0.0.0/8"), ip_network(f"{PUBLIC}/32")
    assert str(loopback) in denied
    return [each for each in denied if each != str(loopback)] + [str(each) for each in loopback.address_exclude(public)]  # type: ignore[arg-type]
