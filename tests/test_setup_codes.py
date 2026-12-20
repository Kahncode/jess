"""The setup code's rules, held by the database: it works once, for 15 minutes, until five wrong tries or a new code."""

import asyncio
from datetime import timedelta

import pytest

from jess.access.setup_codes import Redeemed, code_hash, create_setup_code, redeem
from jess.db.database import Database
from tests.conftest import ScratchDatabase

WRONG = "ZZZZ-ZZZZ"


async def new_code(database: Database) -> str:
    async with database.transaction() as session:
        return await create_setup_code(session)


async def attempt(database: Database, typed: str) -> Redeemed:
    """A try in a transaction of its own, as each request has."""
    async with database.transaction() as session:
        return (await redeem(session, typed))[0]


@pytest.mark.parametrize(
    ("before", "outcome"),
    [
        (None, Redeemed.OK),
        ("used", Redeemed.REFUSED),
        ("expires in a minute", Redeemed.OK),
        ("expired", Redeemed.REFUSED),
        ("replaced", Redeemed.REFUSED),
        ("four wrong tries", Redeemed.OK),
        ("five wrong tries", Redeemed.LOCKED),
    ],
)
async def test_the_code_works_once_for_15_minutes_until_five_wrong_tries_or_a_new_one(
    database: Database, migrated_database: ScratchDatabase, before: str | None, outcome: Redeemed
) -> None:
    code = await new_code(database)
    with migrated_database.owner_connection() as owner:
        match before:
            case "used":
                assert await attempt(database, code) is Redeemed.OK
            case "expires in a minute" | "expired":
                when = timedelta(minutes=1) if before == "expires in a minute" else timedelta(seconds=-1)
                owner.execute("UPDATE setup_codes SET expires_at = now() + %s", (when,))
            case "replaced":
                await new_code(database)
            case "four wrong tries" | "five wrong tries":
                for _ in range(4 if before.startswith("four") else 5):
                    await attempt(database, WRONG)
            case _:
                pass
    assert await attempt(database, code) is outcome


async def test_five_wrong_tries_sent_together_lock_the_code(database: Database) -> None:
    code = await new_code(database)
    tries = await asyncio.gather(*(attempt(database, WRONG) for _ in range(5)))
    assert sorted(tries) == sorted([Redeemed.REFUSED] * 4 + [Redeemed.LOCKED])
    assert await attempt(database, code) is Redeemed.LOCKED


def test_a_code_reads_as_printed_whatever_the_case_spaces_and_lookalikes() -> None:
    assert code_hash("4f7k 29qm") == code_hash("4F7K-29QM")
    assert code_hash("1OL0-ABCD") == code_hash("1010-ABCD")
    assert code_hash("4F7K-29QN") != code_hash("4F7K-29QM")
