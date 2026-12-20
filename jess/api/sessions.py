"""
Sign-in sessions (tech §1.9): a random token in an httpOnly, Secure, SameSite=Strict cookie.

Only the token's SHA-256 is stored. A session unused for 90 days is refused. The lookup runs as the database's owner
(`jess_signed_in_user`), since no user is set until it answers: knowing the token is what signs in. Each session
belongs to the passkey that opened it, and ends when that passkey is removed.
"""

import hashlib
import secrets
import uuid
from datetime import timedelta
from uuid import UUID

from sqlalchemy import delete, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import Response

from jess.db.access_tables import SignInSession
from jess.db.user import require_user

# __Host-: the browser keeps it only when Secure, for the whole site, and from no other domain
SESSION_COOKIE = "__Host-jess_session"
MAX_IDLE = timedelta(days=90)
_TOKEN_BYTES = 32
USER_AGENT_MAX_LENGTH = 500


def hash_token(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


async def create_session(session: AsyncSession, passkey_id: UUID, user_agent: str | None = None) -> str:
    """
    A new sign-in session for the transaction's user, opened by this passkey. Returns its token, stored nowhere.

    `user_agent`: the browser, as it names itself, for the list of devices.
    """
    token = secrets.token_urlsafe(_TOKEN_BYTES)
    user_id = await require_user(session)
    await session.execute(
        insert(SignInSession).values(
            id=uuid.uuid7(),
            user_id=user_id,
            token_hash=hash_token(token),
            passkey_id=passkey_id,
            user_agent=user_agent[:USER_AGENT_MAX_LENGTH] if user_agent else None,
        )
    )
    return token


async def current_session(session: AsyncSession, token: str | None) -> UUID | None:
    """The id of the session with this token, in a transaction acting for its user."""
    if not token:
        return None
    query = select(SignInSession.id).where(SignInSession.token_hash == hash_token(token))
    return (await session.execute(query)).scalar_one_or_none()


async def end_session(session: AsyncSession, token: str | None) -> None:
    """Sign out: the session with this token is removed, so the token no longer signs in anywhere."""
    if token:
        await session.execute(delete(SignInSession).where(SignInSession.token_hash == hash_token(token)))


async def signed_in_user(session: AsyncSession, token: str | None) -> UUID | None:
    """The user of the session with this token, if it was used within 90 days; it counts as used now."""
    if not token:
        return None
    result = await session.execute(
        text("SELECT jess_signed_in_user(:token_hash, :max_idle)"),
        {"token_hash": hash_token(token), "max_idle": MAX_IDLE},
    )
    return result.scalar_one()


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", secure=True, httponly=True, samesite="strict")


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
