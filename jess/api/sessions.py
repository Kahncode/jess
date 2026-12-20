"""
Sign-in sessions (tech §1.9): a random token in an httpOnly, Secure, SameSite=Strict cookie.

Only the token's SHA-256 is stored. A session unused for 90 days is refused. The lookup runs as the database's owner
(`jess_signed_in_user`), since no user is set until it answers: knowing the token is what signs in.
"""

import hashlib
import secrets
import uuid
from datetime import timedelta
from uuid import UUID

from sqlalchemy import insert, text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import Response

from jess.db.models import SignInSession
from jess.db.user import require_user

# __Host-: the browser keeps it only when Secure, for the whole site, and from no other domain
SESSION_COOKIE = "__Host-jess_session"
MAX_IDLE = timedelta(days=90)
_TOKEN_BYTES = 32


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


async def create_session(session: AsyncSession) -> str:
    """A new sign-in session for the transaction's user. Returns its token, which is stored nowhere."""
    token = secrets.token_urlsafe(_TOKEN_BYTES)
    user_id = await require_user(session)
    await session.execute(insert(SignInSession).values(id=uuid.uuid7(), user_id=user_id, token_hash=hash_token(token)))
    return token


async def signed_in_user(session: AsyncSession, token: str | None) -> UUID | None:
    """The user of the session with this token, if it was used within 90 days; it counts as used now."""
    if not token:
        return None
    result = await session.execute(
        text("SELECT jess_signed_in_user(:token_hash, :max_idle)"),
        {"token_hash": hash_token(token), "max_idle": MAX_IDLE},
    )
    return result.scalar_one()


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(MAX_IDLE.total_seconds()),
        path="/",
        secure=True,
        httponly=True,
        samesite="strict",
    )
