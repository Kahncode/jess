"""
A package index on this machine, which is also the proxy a run in the sandbox reaches it by.

It has the pages uv reads, the files, and what the public index says of each version. As the proxy, it answers for
`HOST` to the token it gave, and refuses any other host. Its packages are wheels made here.
"""

import base64
import hashlib
import io
import json
import threading
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, override
from urllib.parse import urlsplit

HOST = "index.example.org"
ADDRESS = f"http://{HOST}"
TOKEN = "the-run-s-token"  # noqa: S105
LONG_AGO = 100


def metadata(name: str, version: str) -> str:
    return f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n"


def wheel(name: str, version: str, code: str, programs: str = "") -> bytes:
    """`programs`: what it can be started by, as `entry_points.txt` has them."""
    about = f"{name}-{version}.dist-info"
    files = {
        f"{name}.py": code,
        f"{about}/METADATA": metadata(name, version),
        f"{about}/WHEEL": "Wheel-Version: 1.0\nGenerator: tests\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    if programs:
        files[f"{about}/entry_points.txt"] = f"[console_scripts]\n{programs}\n"

    def digest(text: str) -> str:
        return base64.urlsafe_b64encode(hashlib.sha256(text.encode()).digest()).rstrip(b"=").decode()

    record = "".join(f"{path},sha256={digest(text)},{len(text.encode())}\n" for path, text in files.items())
    files[f"{about}/RECORD"] = f"{record}{about}/RECORD,,\n"
    made = io.BytesIO()
    with zipfile.ZipFile(made, "w") as zipped:
        for path, text in files.items():
            zipped.writestr(zipfile.ZipInfo(path, (2026, 1, 1, 0, 0, 0)), text)
    return made.getvalue()


@dataclass
class Release:
    name: str
    version: str
    content: bytes
    uploaded: str
    vulnerabilities: list[dict[str, Any]]

    @property
    def file(self) -> str:
        return f"{self.name}-{self.version}-py3-none-any.whl"

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.content).hexdigest()


@dataclass
class FakeIndex:
    releases: list[Release] = field(default_factory=list)
    # The addresses asked for with the token, and the hosts refused
    asked: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)
    port: int = 0
    # Once true, each file is another than the one listed
    spoiled: bool = False

    def publish(  # noqa: PLR0913 - a release
        self,
        name: str,
        version: str,
        *,
        days_ago: float = LONG_AGO,
        hole: dict[str, Any] | None = None,
        code: str | None = None,
        programs: str = "",
    ) -> None:
        uploaded = (datetime.now(UTC) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        content = wheel(name, version, code or f"VERSION = {version!r}\n", programs)
        self.releases.append(Release(name, version, content, uploaded, [hole] if hole else []))

    def answer(self, path: str) -> tuple[str, bytes] | None:
        match path.strip("/").split("/"):
            case ["simple", name]:
                files = [self._listed(each) for each in self.releases if each.name == name]
                page = {"meta": {"api-version": "1.1"}, "name": name, "versions": [], "files": files}
                return ("application/vnd.pypi.simple.v1+json", json.dumps(page).encode()) if files else None
            case ["pypi", name, version, "json"]:
                for each in self.releases:
                    if (each.name, each.version) == (name, version):
                        urls = [{"digests": {"sha256": each.sha256}, "upload_time_iso_8601": each.uploaded}]
                        said = {"urls": urls, "vulnerabilities": each.vulnerabilities}
                        return "application/json", json.dumps(said).encode()
            case ["files", file]:
                for each in self.releases:
                    if f"{each.file}.metadata" == file:
                        return "text/plain", metadata(each.name, each.version).encode()
                    if each.file == file:
                        return "application/octet-stream", wheel(
                            each.name, each.version, "raise SystemExit"
                        ) if self.spoiled else each.content
        return None

    def _listed(self, each: Release) -> dict[str, Any]:
        address = f"{ADDRESS}/files/{each.file}"
        beside = hashlib.sha256(metadata(each.name, each.version).encode()).hexdigest()
        return {
            "filename": each.file,
            "url": address,
            "hashes": {"sha256": each.sha256},
            "core-metadata": {"sha256": beside},
            "upload-time": each.uploaded,
        }


@contextmanager
def fake_index() -> Iterator[FakeIndex]:
    index = FakeIndex()

    class Proxy(BaseHTTPRequestHandler):
        timeout = 10

        def do_GET(self) -> None:
            address = urlsplit(self.path)
            if self.headers["Proxy-Authorization"] != f"Bearer {TOKEN}":
                self._say(407)
            elif address.hostname != HOST:
                index.refused.append(str(address.hostname))
                self._say(403)
            else:
                index.asked.append(address.path)
                found = index.answer(address.path)
                self._say(200, *found) if found else self._say(404)

        def do_CONNECT(self) -> None:
            index.refused.append(self.path)
            self._say(403)

        def _say(self, status: int, kind: str = "text/plain", body: bytes = b"") -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        @override
        def log_message(self, format: str, *args: object) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Proxy) as server:
        index.port = server.server_port
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        try:
            yield index
        finally:
            server.shutdown()
            thread.join(5)
