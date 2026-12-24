"""A stand-in for a bucket behind the S3 API: what it holds, and it lets nothing go."""

import base64
import hashlib
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import unquote

import httpx2

from shared.secrets_contract import Bucket

BUCKET = Bucket(address="storage.example.com", name="jess-backups", key_id="K004", key="bucket-key-secret-4f1d")
WRITTEN = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
_NS = 'xmlns="http://s3.amazonaws.com/doc/2006-03-01/"'


def refusal(status: int, code: str) -> httpx2.Response:
    # The message quotes what was sent, as some do: it must reach no log and no answer
    message = f"Refused {BUCKET.key}"
    return httpx2.Response(status, text=f"<Error><Code>{code}</Code><Message>{message}</Message></Error>")


@dataclass
class FakeBucket:
    address: str = BUCKET.address
    objects: dict[str, bytes] = field(default_factory=dict)
    # What it answers to a call instead: "PUT", "GET"…
    refuses: dict[str, httpx2.Response] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)
    # When each object was written, `WRITTEN` unless given
    written: dict[str, datetime] = field(default_factory=dict)

    @property
    def sent(self) -> list[str]:
        return [call.removeprefix("PUT ") for call in self.calls if call.startswith("PUT ")]

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        assert request.url.host == self.address
        assert f"Credential={BUCKET.key_id}/" in request.headers["authorization"]
        name, _, key = unquote(request.url.path).removeprefix("/").partition("/")
        assert name == BUCKET.name
        call = request.method
        assert call in {"PUT", "GET", "HEAD"}  # nothing is ever deleted
        self.calls.append(f"{call} {key}".strip())
        if call in self.refuses:
            return self.refuses[call]
        if call == "PUT":
            return self._put(key, request)
        return self._read(call, key) if key else self._list(request.url.params["prefix"])

    def _read(self, call: str, key: str) -> httpx2.Response:
        if key not in self.objects:
            return httpx2.Response(404) if call == "HEAD" else refusal(404, "NoSuchKey")
        body = self.objects[key]
        etag = {"ETag": f'"{hashlib.md5(body, usedforsecurity=False).hexdigest()}"'}
        return httpx2.Response(200, headers=etag, content=b"" if call == "HEAD" else body)

    def _put(self, key: str, request: httpx2.Request) -> httpx2.Response:
        body = request.content
        md5 = base64.b64encode(hashlib.md5(body, usedforsecurity=False).digest()).decode()
        assert request.headers["content-md5"] == md5
        assert request.headers["x-amz-content-sha256"] == hashlib.sha256(body).hexdigest()
        assert request.headers["content-length"] == str(len(body))
        if key in self.objects:
            return refusal(409, "ObjectLocked")
        self.objects[key] = body
        return httpx2.Response(200)

    def _list(self, prefix: str) -> httpx2.Response:
        found = "".join(
            f"<Contents><Key>{key}</Key><Size>{len(body)}</Size>"
            f"<LastModified>{self.written.get(key, WRITTEN):%Y-%m-%dT%H:%M:%S.000Z}</LastModified></Contents>"
            for key, body in self.objects.items()
            if key.startswith(prefix)
        )
        return httpx2.Response(200, text=f"<ListBucketResult {_NS}>{found}</ListBucketResult>")
