"""
The setup code (tech §1.9): printed on the server by `jess setup-code`, it creates a passkey without one.

It looks like `4F7K-29QM`, works once, for 15 minutes, and stops working after five wrong tries, the right code
included; a new one replaces the old one. Only its SHA-256 is stored, and the database checks it
(`jess_redeem_setup_code`), locking the code's row so tries sent together count one after the other. The code itself is
printed once and never logged.
"""

import hashlib
import secrets
from datetime import timedelta
from enum import StrEnum
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# Crockford's base 32: no I, L, O or U, so nothing reads as another character
ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
LENGTH = 8
VALID_FOR = timedelta(minutes=15)
MAX_WRONG_TRIES = 5
# What a person may type instead: a lowercase letter, O for zero, I or L for one, spaces and dashes anywhere
_READ_AS = str.maketrans({"O": "0", "I": "1", "L": "1", " ": None, "-": None})


class Redeemed(StrEnum):
    OK = "ok"
    # No code, a used or expired one, or a wrong one, which counts as a wrong try
    REFUSED = "refused"
    # Five wrong tries: even the right code is refused until a new one
    LOCKED = "locked"


def new_code() -> str:
    """A random code, `4F7K-29QM`: 40 bits."""
    code = "".join(secrets.choice(ALPHABET) for _ in range(LENGTH))
    return f"{code[:4]}-{code[4:]}"


def code_hash(typed: str) -> bytes:
    """The hash of a code as typed, read the way the server printed it. Anything else hashes as a wrong code."""
    return hashlib.sha256(typed.upper().translate(_READ_AS).encode()).digest()


async def create_setup_code(session: AsyncSession) -> str:
    """A new code, replacing the one before. Returns it: it is stored only as its hash."""
    code = new_code()
    await session.execute(
        text("SELECT jess_new_setup_code(:code_hash, :valid)"), {"code_hash": code_hash(code), "valid": VALID_FOR}
    )
    return code


async def redeem(session: AsyncSession, typed: str) -> tuple[Redeemed, UUID | None]:
    """
    Try a code. When it is right, it is used now and the instance's user comes with it: None before the first passkey.

    A wrong try counts only if the transaction commits.
    """
    row = (
        await session.execute(
            text("SELECT outcome, user_id FROM jess_redeem_setup_code(:code_hash, :max_wrong)"),
            {"code_hash": code_hash(typed), "max_wrong": MAX_WRONG_TRIES},
        )
    ).one()
    return Redeemed(row.outcome), row.user_id


async def instance_is_fresh(session: AsyncSession) -> bool:
    """Whether no setup code has created the instance's user yet: a fresh Jess opens the onboarding's first step."""
    return bool((await session.execute(text("SELECT jess_instance_fresh()"))).scalar_one())
