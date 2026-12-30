"""What the sandbox's proxy finds outside, in its tests: a service behind invented names, and the names' server."""

import json
import socketserver
import ssl
import struct
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from pathlib import Path
from typing import override

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

# Loopback too, but on no port of the machine's own: the tests' deny list leaves it out, as if it were public
PUBLIC = "127.77.0.1"


@dataclass(frozen=True)
class Received:
    host: str
    method: str
    path: str
    headers: dict[str, str]
    # The address it was called from
    caller: str


@dataclass
class Outside:
    """One service that answers for every name, at the port it was given."""

    port: int
    received: list[Received] = field(default_factory=list)

    def at(self, name: str) -> str:
        return f"{name}:{self.port}"


@contextmanager
def outside(folder: Path, names: list[str], *, tls: bool = True) -> Iterator[Outside]:
    """`folder` gets `outside.crt`, which whoever calls it over TLS must trust. `/to/<host>` sends on there, key and all."""

    class Service(BaseHTTPRequestHandler):
        timeout = 5
        # It keeps connections open, as sites do
        protocol_version = "HTTP/1.1"

        def do_GET(self) -> None:
            headers = {name.lower(): value for name, value in self.headers.items()}
            service.received.append(Received(headers["host"], self.command, self.path, headers, self.client_address[0]))
            to = self.path.removeprefix("/to/") if self.path.startswith("/to/") else None
            self.send_response(302 if to else 200)
            if to:
                self.send_header("Location", f"https://{to}/?key={headers['authorization'].removeprefix('Bearer ')}")
            body = json.dumps({"path": self.path}).encode()
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        @override
        def log_message(self, format: str, *args: object) -> None:
            pass

    with ThreadingHTTPServer((PUBLIC, 0), Service) as server:
        service = Outside(server.server_port)
        if tls:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(_certificate(folder, names))
            server.socket = context.wrap_socket(server.socket, server_side=True, do_handshake_on_connect=False)
        with _running(server):
            yield service


@contextmanager
def names_server(names: dict[str, str]) -> Iterator[str]:
    """A DNS server that knows these names alone, and its address."""

    class Answers(socketserver.BaseRequestHandler):
        @override
        def handle(self) -> None:
            query, socket = self.request
            socket.sendto(_answer(query, names), self.client_address)

    with socketserver.UDPServer(("127.0.0.1", 0), Answers) as server, _running(server):
        yield f"127.0.0.1:{server.server_address[1]}"


@contextmanager
def _running(server: socketserver.BaseServer) -> Iterator[None]:
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    try:
        yield
    finally:
        server.shutdown()
        thread.join(5)


def _answer(query: bytes, names: dict[str, str]) -> bytes:
    labels, at = [], 12
    while length := query[at]:
        labels.append(query[at + 1 : at + 1 + length].decode())
        at += 1 + length
    question = query[12 : at + 5]
    asked = struct.unpack("!H", query[at + 1 : at + 3])[0]
    known = names.get(".".join(labels).lower())
    address = ip_address(known) if known else None
    # 1: an IPv4 address, 28: an IPv6 one. A name that isn't known: 3
    found = address.packed if address and asked == (1 if address.version == 4 else 28) else b""
    flags = 0x8180 | (0 if address else 3)
    head = query[:2] + struct.pack("!HHHHH", flags, 1, 1 if found else 0, 0, 0)
    record = b"\xc0\x0c" + struct.pack("!HHIH", asked, 1, 0, len(found)) + found if found else b""
    return head + question + record


def _certificate(folder: Path, names: list[str]) -> Path:
    key, now = ec.generate_private_key(ec.SECP256R1()), datetime.now(UTC)
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "The tests' outside")])
    signed = (
        x509.CertificateBuilder(subject_name=name, issuer_name=name, public_key=key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(hours=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(each) for each in names]), critical=False)
        .sign(key, hashes.SHA256())
    )
    pem = serialization.Encoding.PEM
    public = signed.public_bytes(pem)
    (folder / "outside.crt").write_bytes(public)
    both = folder / "outside.pem"
    both.write_bytes(key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()) + public)
    return both
