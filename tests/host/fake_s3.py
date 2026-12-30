# ruff: noqa: T201 - a CI tool: it prints when it listens
"""
For CI's `install` job: the tests' stand-in for a bucket (tests/fake_bucket.py), served over HTTPS to the containers.

    python -m tests.host.fake_s3 certificate <folder> <ip>    # ca.crt, for the image to trust, and server.pem
    python -m tests.host.fake_s3 serve <folder> <ip> <port>   # with that server.pem, until it is stopped

`serve` prints `Listening on <ip>:<port>` once it takes connections: wait for it before anything calls the bucket.

What it holds is in memory, and it lets nothing go: it outlives the server it is a backup of. While its folder has a file
named `damaged`, it answers with other bytes for the database's changes, as a bucket whose content went bad would.
"""

import argparse
import ssl
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import ip_address
from pathlib import Path
from threading import Lock

import httpx2
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

from tests.fake_bucket import FakeBucket

DAMAGED = "damaged"
_NAME = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Jess CI")])


def _signed(
    key: ec.EllipticCurvePrivateKey, by: ec.EllipticCurvePrivateKey, *extra: x509.ExtensionType, authority: bool
) -> x509.Certificate:
    now = datetime.now(UTC)
    subject = _NAME if authority else x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "bucket")])
    builder = (
        x509.CertificateBuilder(subject_name=subject, issuer_name=_NAME, public_key=key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(hours=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=authority, path_length=None), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(by.public_key()), critical=False)
    )
    for extension in extra:
        builder = builder.add_extension(extension, critical=isinstance(extension, x509.KeyUsage))
    return builder.sign(by, hashes.SHA256())


def certificate(folder: Path, ip: str) -> None:
    authority, server = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    signs = x509.KeyUsage(
        digital_signature=False, content_commitment=False, key_encipherment=False, data_encipherment=False,
        key_agreement=False, key_cert_sign=True, crl_sign=True, encipher_only=False, decipher_only=False,
    )  # fmt: skip
    pem = serialization.Encoding.PEM
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "ca.crt").write_bytes(_signed(authority, authority, signs, authority=True).public_bytes(pem))
    name = x509.SubjectAlternativeName([x509.IPAddress(ip_address(ip))])
    private = server.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    (folder / "server.pem").write_bytes(private + _signed(server, authority, name, authority=False).public_bytes(pem))


def server(folder: Path, ip: str, port: int) -> ThreadingHTTPServer:
    lock = Lock()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def _answer(self) -> None:
            body = self.rfile.read(int(self.headers.get("content-length", 0)))
            url = f"https://{self.headers['host']}{self.path}"
            with lock:
                asked = httpx2.Request(self.command, url, headers=list(self.headers.items()), content=body)
                answer = bucket(asked)
                if self.command == "PUT" and answer.is_success:
                    bucket.stored_at[asked.url.path.split("/", 2)[2]] = datetime.now(UTC)
            content = answer.content
            if self.command == "GET" and "/db/wal_005/" in self.path and (folder / DAMAGED).exists():
                content = bytes(len(content))
            self.send_response(answer.status_code)
            if "etag" in answer.headers:
                self.send_header("etag", answer.headers["etag"])
            self.send_header("content-length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        do_GET = do_PUT = do_HEAD = _answer  # noqa: N815 - http.server's names

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(folder / "server.pem")
    listening = ThreadingHTTPServer((ip, port), Handler)
    listening.socket = context.wrap_socket(listening.socket, server_side=True)
    bucket = FakeBucket(address=ip)
    return listening


def main() -> None:
    parser = argparse.ArgumentParser(description="The tests' bucket over HTTPS, for CI's install job.")
    commands = parser.add_subparsers(dest="command", required=True)
    making = commands.add_parser("certificate")
    serving = commands.add_parser("serve")
    for command in (making, serving):
        command.add_argument("folder", type=Path)
        command.add_argument("ip")
    serving.add_argument("port", type=int)
    args = parser.parse_args()
    if args.command == "certificate":
        certificate(args.folder, args.ip)
    else:
        listening = server(args.folder, args.ip, args.port)
        print(f"Listening on {args.ip}:{listening.server_port}", flush=True)
        listening.serve_forever()


if __name__ == "__main__":
    main()
