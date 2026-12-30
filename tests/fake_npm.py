"""Node's package index for tests: the pages npm reads, its packages made here, and what is known against them."""

import base64
import hashlib
import io
import json
import tarfile
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import unquote

HOST = "registry.example.org"
ADDRESS = f"http://{HOST}"
LONG_AGO = 100


@dataclass
class FakeNpm:
    # By name, then by version: its page, its file and when it was published
    packages: dict[str, dict[str, tuple[dict[str, Any], bytes, str]]] = field(default_factory=dict)
    # By name, what is known against it
    holes: dict[str, dict[str, Any]] = field(default_factory=dict)

    def publish(  # noqa: PLR0913 - a release
        self,
        name: str,
        version: str,
        code: str = "",
        *,
        needs: dict[str, str] | None = None,
        days_ago: float = LONG_AGO,
        scripts: dict[str, str] | None = None,
    ) -> None:
        about: dict[str, Any] = {"name": name, "version": version, "type": "module", "bin": {name: "index.js"}}
        about |= {"dependencies": needs or {}, "scripts": scripts or {}}
        made = io.BytesIO()
        with tarfile.open(fileobj=made, mode="w:gz") as packed:
            for path, content in (("package.json", json.dumps(about).encode()), ("index.js", code.encode())):
                entry = tarfile.TarInfo(f"package/{path}")
                entry.size = len(content)
                packed.addfile(entry, io.BytesIO(content))
        integrity = "sha512-" + base64.b64encode(hashlib.sha512(made.getvalue()).digest()).decode()
        dist = {"tarball": f"{ADDRESS}/{name}/-/{name}-{version}.tgz", "integrity": integrity}
        uploaded = (datetime.now(UTC) - timedelta(days=days_ago)).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        self.packages.setdefault(name, {})[version] = (about | {"dist": dist}, made.getvalue(), uploaded)

    def answer(self, path: str) -> tuple[int, str, bytes]:
        match unquote(path.partition("?")[0]).strip("/").split("/"):
            case ["-", "npm", "v1", "security", "advisories", "bulk"]:
                return self._said({name: [hole] for name, hole in self.holes.items()})
            case [name, "-", file] if name in self.packages:
                for version, (_, content, _) in self.packages[name].items():
                    if file == f"{name}-{version}.tgz":
                        return 200, "application/octet-stream", content
            case [name] if name in self.packages:
                its = self.packages[name]
                times = {version: uploaded for version, (_, _, uploaded) in its.items()}
                page = {"name": name, "dist-tags": {"latest": list(its)[-1]}, "time": times}
                return self._said(page | {"versions": {version: about for version, (about, _, _) in its.items()}})
        return 404, "application/json", b"{}"

    @staticmethod
    def _said(what: dict[str, Any]) -> tuple[int, str, bytes]:
        return 200, "application/json", json.dumps(what).encode()
