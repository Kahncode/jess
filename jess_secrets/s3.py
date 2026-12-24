"""
The backup bucket's S3 API, and nothing else of its provider (tech §2.8, D65).

The few calls backups need, signed with AWS Signature Version 4 and sent to the bucket's own host only, over HTTPS. There
is no call that deletes: nothing here can lose a backup (D73).
An answer that isn't the expected one raises `S3Error`, with the status and S3's own code, never the provider's words.
"""

import base64
import hashlib
import hmac
import re
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http import HTTPStatus
from pathlib import Path
from urllib.parse import quote
from xml.etree import ElementTree as ET

import httpx2
from starlette.concurrency import run_in_threadpool

from shared.secrets_contract import Bucket

# Where backups go in the bucket, the setup's test object too
BACKUPS_PREFIX = "jess/"
_CHUNK = 1024 * 1024
_MAX_ANSWER_BYTES = 8 * 1024 * 1024
_EMPTY = hashlib.sha256(b"").hexdigest()
# `s3.<region>.<provider>`, as S3 hosts are named; any other is signed for the default region
_REGION = re.compile(r"^s3[.-](?P<region>[a-z]+(?:-[a-z0-9]+)+)\.")
_DEFAULT_REGION = "us-east-1"


class S3Error(Exception):
    """The bucket's refusal: its status, None when it didn't answer, and S3's code, empty when it gave none."""

    def __init__(self, status: int | None, code: str = "") -> None:
        super().__init__(f"{status or 'no answer'} {code}".strip())
        self.status = status
        self.code = code


@dataclass(frozen=True)
class Content:
    """What an object will hold, with the hashes the bucket checks it against."""

    source: bytes | Path = field(repr=False)
    size: int
    sha256: str
    md5: bytes

    @classmethod
    def of(cls, source: bytes | Path) -> Content:
        """Read a file through once, a chunk at a time: it may be larger than the memory there is."""
        sha256, md5, size = hashlib.sha256(), hashlib.md5(usedforsecurity=False), 0
        if isinstance(source, bytes):
            sha256.update(source)
            md5.update(source)
            return cls(source, len(source), sha256.hexdigest(), md5.digest())
        with source.open("rb") as file:
            while chunk := file.read(_CHUNK):
                sha256.update(chunk)
                md5.update(chunk)
                size += len(chunk)
        return cls(source, size, sha256.hexdigest(), md5.digest())

    async def chunks(self) -> AsyncIterator[bytes]:
        if isinstance(self.source, bytes):
            yield self.source
            return
        with await run_in_threadpool(self.source.open, "rb") as file:
            while chunk := await run_in_threadpool(file.read, _CHUNK):
                yield chunk


@dataclass(frozen=True)
class Listed:
    key: str
    size: int
    written_at: datetime

    @classmethod
    def of(cls, contents: ET.Element) -> Listed:
        texts = {name: contents.findtext(f"{{*}}{name}") or "" for name in ("Key", "Size", "LastModified")}
        return cls(texts["Key"], int(texts["Size"]), datetime.fromisoformat(texts["LastModified"]))


@dataclass(frozen=True)
class Signer:
    key_id: str
    key: str = field(repr=False)
    region: str

    def authorization(self, method: str, path: str, query: str, headers: Mapping[str, str]) -> str:
        """`path` and `query` as sent, already encoded and in order; `headers` with lowercase names, all signed."""
        at, names = headers["x-amz-date"], sorted(headers)
        lines = [f"{name}:{headers[name].strip()}" for name in names]
        signed = ";".join(names)
        request = "\n".join([method, path, query, *lines, "", signed, headers["x-amz-content-sha256"]])
        scope = f"{at[:8]}/{self.region}/s3/aws4_request"
        text = "\n".join(["AWS4-HMAC-SHA256", at, scope, hashlib.sha256(request.encode()).hexdigest()])
        secret = f"AWS4{self.key}".encode()
        for part in (*scope.split("/"), text):
            secret = hmac.digest(secret, part.encode(), "sha256")
        return f"AWS4-HMAC-SHA256 Credential={self.key_id}/{scope},SignedHeaders={signed},Signature={secret.hex()}"


class S3:
    def __init__(self, bucket: Bucket, client: httpx2.AsyncClient) -> None:
        """`client`: one that follows no redirect, as the broker's: a redirect would take your data elsewhere."""
        self._bucket = bucket
        self._client = client
        found = _REGION.match(bucket.address)
        self._signer = Signer(bucket.key_id, bucket.key, found["region"] if found else _DEFAULT_REGION)

    async def put(self, key: str, content: Content) -> None:
        """Write an object. The bucket refuses what arrives different."""
        # A bucket that locks what is written may insist on its MD5
        headers = {"content-md5": base64.b64encode(content.md5).decode()}
        await self._send("PUT", key, headers=headers, content=content)

    async def get(self, key: str) -> bytes:
        return (await self._send("GET", key)).content

    async def etag(self, key: str) -> str | None:
        """The object's ETag, the MD5 of what was put in one go; None when there is no such object."""
        try:
            answer = await self._send("HEAD", key)
        except S3Error as error:
            if error.status == HTTPStatus.NOT_FOUND:
                return None
            raise
        return answer.headers.get("etag", "").strip('"')

    async def objects(self, prefix: str) -> list[Listed]:
        """Every object under the prefix."""
        found: list[Listed] = []
        token = ""
        while True:
            query = {"list-type": "2", "prefix": prefix} | ({"continuation-token": token} if token else {})
            answer = await self._send("GET", "", query=query)
            root = _xml(answer)
            try:
                found += [Listed.of(each) for each in root.iterfind("{*}Contents")]
            except ValueError:
                raise S3Error(answer.status_code) from None
            token = root.findtext("{*}NextContinuationToken") or ""
            if not token:
                return found

    async def download(self, key: str, to: Path) -> None:
        """Write an object to a new file, a chunk at a time: a full backup's part is larger than an answer may be."""
        async with self._request("GET", key) as response:
            if not response.is_success:
                await _read(response)
            with to.open("xb") as file:
                async for chunk in response.aiter_bytes(_CHUNK):
                    file.write(chunk)

    async def _send(
        self,
        method: str,
        key: str,
        *,
        query: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
        content: Content | None = None,
    ) -> httpx2.Response:
        async with self._request(method, key, query=query, headers=headers, content=content) as response:
            return await _read(response)

    @asynccontextmanager
    async def _request(
        self,
        method: str,
        key: str,
        *,
        query: Mapping[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
        content: Content | None = None,
    ) -> AsyncIterator[httpx2.Response]:
        path = f"/{quote(self._bucket.name, safe='')}" + (f"/{quote(key, safe='/~')}" if key else "")
        params = "&".join(f"{quote(k, safe='~')}={quote(v, safe='~')}" for k, v in sorted((query or {}).items()))
        signed = {
            "host": self._bucket.address,
            "x-amz-date": datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"),
            "x-amz-content-sha256": content.sha256 if content else _EMPTY,
            **(headers or {}),
        }
        sent = signed | {"authorization": self._signer.authorization(method, path, params, signed)}
        if content is not None:
            sent["content-length"] = str(content.size)
        url = httpx2.URL(f"https://{self._bucket.address}{path}" + (f"?{params}" if params else ""))
        try:
            async with self._client.stream(
                method, url, headers=sent, content=content.chunks() if content else None
            ) as response:
                yield response
        except httpx2.HTTPError:
            # Without its cause, whose words may quote a header
            raise S3Error(None) from None


async def _read(response: httpx2.Response) -> httpx2.Response:
    body = bytearray()
    async for chunk in response.aiter_bytes():
        body += chunk
        if len(body) > _MAX_ANSWER_BYTES:
            raise S3Error(None)
    if response.is_success:
        return httpx2.Response(response.status_code, headers=_plain(response.headers), content=bytes(body))
    raise S3Error(response.status_code, _code(bytes(body)))


def _plain(headers: httpx2.Headers) -> list[tuple[str, str]]:
    """Without what described the body as it was sent, before it was decoded."""
    stale = {"content-encoding", "content-length", "transfer-encoding"}
    return [(name, value) for name, value in headers.multi_items() if name.lower() not in stale]


def _code(body: bytes) -> str:
    try:
        return (ET.fromstring(body).findtext("{*}Code") or "")[:100]  # noqa: S314 - bounded, and expat limits entities
    except ET.ParseError:
        return ""


def _xml(answer: httpx2.Response) -> ET.Element:
    try:
        return ET.fromstring(answer.content)  # noqa: S314 - bounded, and expat limits entities
    except ET.ParseError:
        raise S3Error(answer.status_code) from None
