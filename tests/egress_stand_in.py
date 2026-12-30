"""
The sandbox's proxy's part, where its program isn't: it asks the real `secrets` what a run may do, and reports to it.

It follows the lists `secrets` answers with as iron-proxy does, in clear alone: how the real one reads them, inside TLS
too, is `tests/test_egress_proxy.py`. Behind it is `outside`, which answers for every host.
"""

import asyncio
import base64
import json
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, override
from urllib.parse import urlsplit

import httpx2
from fastapi import FastAPI
from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.common.v1.common_pb2 import AnyValue, KeyValue, KeyValueList
from opentelemetry.proto.logs.v1.logs_pb2 import LogRecord, ResourceLogs, ScopeLogs
from pydantic import SecretStr

from jess_secrets.api import Proxy
from jess_secrets.callers import PROXY_PATH
from jess_secrets.egress.keys import TOKENS_KEY, create_keys

_CREDENTIAL = "the-proxy-s-credential"


@dataclass(frozen=True)
class Asked:
    """A request that was let out, as the service got it."""

    host: str
    path: str
    headers: dict[str, str]
    body: bytes


# The status, the kind and the content
type Outside = Callable[[Asked], tuple[int, str, bytes]]


@dataclass
class StandInEgress:
    known_as: Proxy
    outside: Outside
    port: int = 0
    # Set by who runs `secrets`
    secrets: FastAPI | None = None
    let_out: list[Asked] = field(default_factory=list)

    def call(self, path: str, **given: Any) -> httpx2.Response:  # noqa: ANN401
        """From a thread of the proxy's own."""
        assert self.secrets is not None
        transport = httpx2.ASGITransport(self.secrets)
        headers = {"Authorization": f"Bearer {_CREDENTIAL}"} | given.pop("headers", {})

        async def ask() -> httpx2.Response:
            async with httpx2.AsyncClient(transport=transport, base_url="http://secrets") as client:
                return await client.post(f"{PROXY_PATH}{path}", headers=headers, **given)

        return asyncio.run(ask())

    def report(self, token: str, host: str, method: str, status: int) -> None:
        def said(text: str) -> AnyValue:
            return AnyValue(string_value=text)

        run = json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))["sub"]
        about = {
            "tenant": AnyValue(kvlist_value=KeyValueList(values=[KeyValue(key="sub", value=said(run))])),
            "host": said(host),
            "method": said(method),
            "action": said("reject" if status == 403 else "allow"),
            "status_code": AnyValue(int_value=status),
        }
        record = LogRecord(
            time_unix_nano=time.time_ns(), attributes=[KeyValue(key=name, value=each) for name, each in about.items()]
        )
        batch = ExportLogsServiceRequest(resource_logs=[ResourceLogs(scope_logs=[ScopeLogs(log_records=[record])])])
        assert self.call("reports", content=batch.SerializeToString()).is_success

    def let(self, token: str, asked: Asked) -> Asked | None:
        """As it goes out, its placeholders swapped. None: refused."""
        answer = self.call("policy", headers={"X-Iron-Tenant-Token": token})
        if not answer.is_success:
            return None
        config = answer.json()
        if asked.host not in {rule["host"] for rule in config["rules"]}:
            return None
        path, headers = asked.path, asked.headers
        for each in config["secrets"]:
            old, new = each["replace"]["proxy_value"], each["source"]["value"]
            there = old in path or any(old in value for value in headers.values())
            if each["replace"]["require"] and not there:
                return None
            path = path.replace(old, new)
            headers = {name: value.replace(old, new) for name, value in headers.items()}
        return Asked(asked.host, path, headers, asked.body)


def _handler(egress: StandInEgress) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        timeout = 10
        # Of the tunnel it opened: who, and where to
        token, host = "", ""

        def do_CONNECT(self) -> None:
            self.token = self._token()
            host = self.path.rpartition(":")[0]
            policy = egress.call("policy", headers={"X-Iron-Tenant-Token": self.token})
            if not policy.is_success or host not in {each["host"] for each in policy.json()["rules"]}:
                egress.report(self.token, host, "CONNECT", 403)
                self._say(403)
                return
            self.host = host
            self.send_response(200)
            self.end_headers()

        def _ask(self) -> None:
            address = urlsplit(self.path)
            host, token = address.hostname or self.host, self.token or self._token()
            path = address.path + (f"?{address.query}" if address.query else "")
            body = self.rfile.read(int(self.headers["Content-Length"] or 0))
            headers = {name.lower(): value for name, value in self.headers.items()}
            out = egress.let(token, Asked(host, path, headers, body))
            if out is None:
                egress.report(token, host, self.command, 403)
                self._say(403)
                return
            egress.let_out.append(out)
            status, kind, content = egress.outside(out)
            egress.report(token, host, self.command, status)
            self._say(status, kind, content)

        def do_GET(self) -> None:
            self._ask()

        def do_POST(self) -> None:
            self._ask()

        def _token(self) -> str:
            return str(self.headers["Proxy-Authorization"]).removeprefix("Bearer ")

        def _say(self, status: int, kind: str = "text/plain", body: bytes = b"") -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(body)

        @override
        def log_message(self, format: str, *args: object) -> None:
            pass

    return Handler


@contextmanager
def stand_in_egress(folder: Path, outside: Outside) -> Iterator[StandInEgress]:
    folders = [folder / "egress" / name for name in ("proxy", "tokens", "sandbox")]
    for each in folders:
        each.mkdir(parents=True)
    create_keys(*folders)
    egress = StandInEgress(Proxy(SecretStr(_CREDENTIAL), folders[1] / TOKENS_KEY), outside)

    with ThreadingHTTPServer(("127.0.0.1", 0), _handler(egress)) as server:
        egress.port = server.server_port
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            yield egress
        finally:
            server.shutdown()
            thread.join(5)
