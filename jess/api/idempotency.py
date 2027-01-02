"""
Idempotency keys (tech §1.16): every write under `/api` carries one in the `Idempotency-Key` header.

The key, a hash of the request and the response are stored in the write's own transaction, and kept 30 days. A repeat
gets the first response; the same key with another request is refused. Requests with one key wait for each other, so
two that arrive together apply once. Only a success is stored: a refused write left nothing, and can be sent again.
"""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import delete, func, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from jess.db.idempotency_models import IdempotencyKey
from jess.db.user import require_user

IDEMPOTENCY_HEADER = "Idempotency-Key"
KEEP_FOR = timedelta(days=30)
MAX_KEY_LENGTH = 255


@dataclass(frozen=True)
class StoredResponse:
    status_code: int
    content_type: str | None
    body: bytes


class KeyReusedError(Exception):
    def __init__(self) -> None:
        super().__init__("This idempotency key was used for another request")


def request_hash(request: Request, body: bytes) -> bytes:
    digest = hashlib.sha256()
    for part in (request.method.encode(), request.url.path.encode(), request.url.query.encode(), body):
        digest.update(len(part).to_bytes(8, "big"))
        digest.update(part)
    return digest.digest()


async def claim(session: AsyncSession, key: str, hashed: bytes) -> StoredResponse | None:
    """
    Hold the key until the transaction ends, and return the response stored for it, or None for a new key.

    Raises `KeyReusedError` when the key was stored with another request.
    """
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:lock, 0))"),
        {"lock": f"idempotency:{await require_user(session)}:{key}"},
    )
    await session.execute(delete(IdempotencyKey).where(IdempotencyKey.created_at < func.now() - KEEP_FOR))
    stored = (await session.execute(select(IdempotencyKey).where(IdempotencyKey.key == key))).scalar_one_or_none()
    if stored is None:
        return None
    if stored.request_hash != hashed:
        raise KeyReusedError
    return StoredResponse(stored.status_code, stored.content_type, stored.body)


async def store(session: AsyncSession, key: str, hashed: bytes, response: StoredResponse) -> None:
    await session.execute(
        insert(IdempotencyKey).values(
            id=uuid.uuid7(),
            user_id=await require_user(session),
            key=key,
            request_hash=hashed,
            status_code=response.status_code,
            content_type=response.content_type,
            body=response.body,
        )
    )
