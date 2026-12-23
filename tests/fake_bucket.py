"""A stand-in for a bucket behind the S3 API: what it holds, its lock, its versions and its lifecycle rules."""

import base64
import hashlib
from dataclasses import dataclass, field
from urllib.parse import unquote

import httpx2

from shared.secrets_contract import Bucket

BUCKET = Bucket(address="storage.example.com", name="jess-backups", key_id="K004", key="bucket-key-secret-4f1d")
KEPT_UPLOADS_RULE = (
    "<Rule><Status>Enabled</Status><AbortIncompleteMultipartUpload><DaysAfterInitiation>7</DaysAfterInitiation>"
    "</AbortIncompleteMultipartUpload></Rule>"
)
EXPIRY_RULE = "<Rule><Status>Enabled</Status><Expiration><Days>90</Days></Expiration></Rule>"
_NS = 'xmlns="http://s3.amazonaws.com/doc/2006-03-01/"'


def refusal(status: int, code: str) -> httpx2.Response:
    # The message quotes what was sent, as some do: it must reach no log and no answer
    message = f"Refused {BUCKET.key}"
    return httpx2.Response(status, text=f"<Error><Code>{code}</Code><Message>{message}</Message></Error>")


@dataclass
class FakeBucket:
    address: str = BUCKET.address
    objects: dict[str, bytes] = field(default_factory=dict)
    locked: bool = True
    versions: bool = False
    # The lifecycle configuration's rules; None: the bucket has no configuration
    rules: str | None = None
    # What it answers to a call instead: "PUT", "GET", "DELETE", "lifecycle"…
    refuses: dict[str, httpx2.Response] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)

    @property
    def sent(self) -> list[str]:
        return [call.removeprefix("PUT ") for call in self.calls if call.startswith("PUT ")]

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        assert request.url.host == self.address
        assert f"Credential={BUCKET.key_id}/" in request.headers["authorization"]
        name, _, key = unquote(request.url.path).removeprefix("/").partition("/")
        assert name == BUCKET.name
        call = "lifecycle" if "lifecycle" in request.url.params else request.method
        self.calls.append(f"{call} {key}".strip())
        if call in self.refuses:
            return self.refuses[call]
        if call == "lifecycle":
            return self._lifecycle()
        if call == "PUT":
            return self._put(key, request)
        if call == "DELETE":
            return self._delete(key, request.url.params.get("versionId"))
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
        if self.locked and key in self.objects:
            return refusal(409, "ObjectLocked")
        self.objects[key] = body
        return httpx2.Response(200, headers={"x-amz-version-id": "v1"} if self.versions else {})

    def _delete(self, key: str, version: str | None) -> httpx2.Response:
        if self.versions and version is None:
            return httpx2.Response(204)  # hidden only, whatever the lock
        if self.locked:
            return refusal(403, "AccessDenied")
        del self.objects[key]
        return httpx2.Response(204)

    def _lifecycle(self) -> httpx2.Response:
        if self.rules is None:
            return refusal(404, "NoSuchLifecycleConfiguration")
        return httpx2.Response(200, text=f"<LifecycleConfiguration {_NS}>{self.rules}</LifecycleConfiguration>")

    def _list(self, prefix: str) -> httpx2.Response:
        found = "".join(
            f"<Contents><Key>{key}</Key><Size>{len(body)}</Size></Contents>"
            for key, body in self.objects.items()
            if key.startswith(prefix)
        )
        return httpx2.Response(200, text=f"<ListBucketResult {_NS}>{found}</ListBucketResult>")
