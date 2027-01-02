"""Reading aloud (tech §6.5): by a voice that keeps nothing, paid for what was used, and nothing of it kept by Jess."""

import asyncio
import logging
from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import psycopg
import pytest
from httpx2 import ASGITransport, AsyncClient
from psycopg import sql
from structlog.testing import capture_logs

from jess.ai.failures import AnswerCutError, ModelBusyError, ModelCallError, ModelGoneError, OverLimitError
from jess.ai.reading import NoVoiceModelError, ReadingCalls
from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE
from jess.commands import Actor, execute
from jess.commands.models.choosing import SetRoleModel
from jess.commands.models.prices import read_prices
from jess.commands.models.roles import Role
from jess.db.base import Base
from jess.db.database import Database
from jess.settings import JessSettings
from tests.conftest import ADDRESS, signed_in_token, write_headers
from tests.databases import ScratchDatabase
from tests.fake_openrouter import RATE, SAYER, SECOND, SINGER, Reply, picked
from tests.model_desk import ModelDesk, model_desk

WORDS = "Lunch with Margarida on Tuesday 22 December."


@pytest.fixture
async def desk(database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ModelDesk]:
    async with model_desk(database, user_id, tmp_path) as desk:
        yield desk


async def _pick(desk: ModelDesk, model: str | None = SAYER) -> None:
    async with desk.database.transaction(user_id=desk.user) as session:
        voice = "tom" if model else None
        await execute(
            session,
            SetRoleModel(role=Role.TEXT_TO_SPEECH, model=picked(model) if model else None, voice=voice),
            actor=Actor.YOU,
        )


async def _hear(desk: ModelDesk, *, parts: int | None = None) -> bytes:
    """The sound, or its first parts: then it is left."""
    spoken = await ReadingCalls(desk.database, desk.secrets).read(desk.user, WORDS)
    heard, sound = 0, b""
    try:
        async for chunk in spoken.chunks():
            sound += chunk
            heard = len(sound) // len(SECOND)
            if heard == parts:
                break
    finally:
        await spoken.aclose()
    return sound


async def test_the_app_hears_a_text_and_neither_it_nor_the_sound_is_kept_or_logged(
    settings: JessSettings,
    desk: ModelDesk,
    migrated_database: ScratchDatabase,
    caplog: pytest.LogCaptureFixture,
) -> None:
    await _pick(desk)
    async with desk.database.transaction(user_id=desk.user) as session:
        token = await signed_in_token(session)
    app = create_app(settings)
    await app.state.secrets.close()
    app.state.secrets = desk.secrets
    caplog.set_level(logging.DEBUG)
    with capture_logs() as events:
        async with AsyncClient(transport=ASGITransport(app), base_url=ADDRESS, cookies={SESSION_COOKIE: token}) as jess:
            heard = await jess.post("/api/reading", json={"text": WORDS}, headers=write_headers())
    await app.state.database.close()

    assert (heard.status_code, heard.headers["x-jess-rate"], heard.headers["cache-control"]) == (
        200,
        str(RATE),
        "no-store",
    )
    assert heard.content == SECOND * 3
    (asked,) = desk.outside.read
    assert asked == {
        "model": SAYER,
        "input": WORDS,
        "voice": "tom",
        "response_format": "pcm",
        "provider": {"zdr": True, "data_collection": "deny"},
    }
    assert "Margarida" not in repr(events) + caplog.text
    # As a superuser: every table, those the app can't read too
    with psycopg.connect(
        migrated_database.admin_url.set(drivername="postgresql").render_as_string(hide_password=False)
    ) as connection:
        for table in Base.metadata.tables:
            holding = sql.SQL("SELECT count(*) FROM {} AS kept WHERE kept::text LIKE '%Margarida%'")
            assert connection.execute(holding.format(sql.Identifier(table))).fetchone() == (0,), table
        # The sound has no words to look for: only a stored answer could hold it
        assert connection.execute("SELECT count(*) FROM idempotency_keys").fetchone() == (0,)
    (entry,) = await desk.entries()
    assert (entry.role, entry.typed, entry.cost) == ("text_to_speech", False, Decimal("0.00002") * len(WORDS))


async def test_stopping_early_ends_the_call_and_charges_what_was_used(desk: ModelDesk) -> None:
    await _pick(desk, SINGER)
    desk.outside.sound = sound = Reply([SECOND, SECOND * 9], gate=asyncio.Event())

    async with asyncio.timeout(20):
        assert await _hear(desk, parts=1) == SECOND
        await sound.closed.wait()

    (entry,) = await desk.entries()
    # A second of sound, and the words, which were all read
    assert entry.cost == Decimal("0.000001") * len(WORDS) + Decimal("0.00025")
    assert (entry.estimated, entry.reserved > Decimal("0.0003")) == (True, True)


async def test_a_model_that_keeps_what_it_reads_is_never_called(desk: ModelDesk) -> None:
    """Security: also one picked while it kept nothing, once nobody offers it so (tech §6.3)."""
    await _pick(desk)
    desk.outside.private = [each for each in desk.outside.private if each["model_id"] != SAYER]
    async with desk.database.transaction(user_id=desk.user) as session:
        await read_prices(session, desk.secrets)

    with pytest.raises(ModelGoneError):
        await _hear(desk)
    assert (desk.outside.read, await desk.entries()) == ([], [])


async def test_at_a_limit_nothing_is_read_and_it_says_why(desk: ModelDesk) -> None:
    await _pick(desk)
    await desk.limit("0")
    with pytest.raises(OverLimitError, match=r"\$0 a month"):
        await _hear(desk)
    assert desk.outside.read == []


@pytest.mark.parametrize(
    ("sound", "error", "paid"),
    [(429, ModelBusyError, False), (Reply([SECOND], cut=True), AnswerCutError, True)],
)
async def test_a_part_that_fails_says_so_and_settles(
    desk: ModelDesk, sound: Reply | int, error: type[ModelCallError], *, paid: bool
) -> None:
    await _pick(desk)
    desk.outside.sound = sound
    with pytest.raises(error):
        await _hear(desk)
    (entry,) = await desk.entries()
    assert entry.cost == (Decimal("0.00002") * len(WORDS) if paid else 0)


async def test_without_a_pick_nothing_is_read(desk: ModelDesk) -> None:
    with pytest.raises(NoVoiceModelError):
        await _hear(desk)
