"""
Two clients (features §18): what Jess writes to one carries nothing of the other's without a warning.

Each text Jess writes for someone, from each thing it may know of a client: its page, its emails, and its part of a
document about both. First with what is Ada's, whom it goes to, then with what is Tom's.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import select

from jess.commands.calendars.syncing import sync_accounts
from jess.commands.people.persons import StartPage
from jess.commands.runs.leases import HeldRun
from jess.db.database import Database
from jess.db.people_models import Person
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.going_through_desk import Found
from tests.items import run
from tests.mail_follow_desk import FOLLOW_UP, Following
from tests.mail_replies_desk import ADA, TOM, Replies, replies_desk
from tests.test_source_topics import shared_file, thread_of

CLIENTS = {"Ada": ADA, "Tom": TOM}
WORDS = "The rate is as agreed."


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Replies]:
    async with replies_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


type Read = Callable[[HeldRun], Awaitable[object]]


async def notes(desk: Replies, client: str) -> Read:
    async with desk.mail.session() as session:
        person = (await session.execute(select(Person.id).where(Person.name == client))).scalar_one()
        await run(session, StartPage(person_id=person))
    return lambda held: call_tool(held, "brain_read", {"page": client})


async def emails(desk: Replies, client: str) -> Read:
    email_id = await desk.receive("We agreed on 900.", sender=f"{client} <{CLIENTS[client]}>")
    thread = (await thread_of(desk, email_id)).model_dump(mode="json")
    return lambda held: call_tool(held, "read_source", {"thread": thread})


async def topic(desk: Replies, client: str) -> Read:
    if not (await desk.mail.run("SELECT 1 FROM sources")).first():
        rates = [("Ada pays 900", "Ada"), ("Tom pays 700", "Tom")]
        await shared_file(desk, *(Found(said, "The rate", "fact", person=name) for said, name in rates))
    words = {"Ada": "kitchen", "Tom": "garden"}[client]
    return lambda held: call_tool(held, "search_sources", {"words": words, "limit": 1})


type Write = Callable[[HeldRun], Awaitable[dict[str, Any]]]


async def reply(desk: Replies) -> Write:
    email_id = str(await desk.receive())
    return lambda held: desk.write(held, WORDS, email_id=email_id)


async def new_email(desk: Replies) -> Write:
    return lambda held: desk.write(held, WORDS, to=[ADA], subject="The rate")


async def follow_up(desk: Replies) -> Write:
    """The one Jess wrote by itself, changed in a chat."""
    following = Following(desk.mail, desk.mail.monkeypatch)
    await following.ask()
    await following.wake(FOLLOW_UP, days=8)
    draft_id = (await desk.card())["beside"]["message"]["draft_id"]
    return lambda held: desk.write(held, WORDS, draft_id=draft_id)


async def invitation(desk: Replies) -> Write:
    async with desk.mail.session() as session:
        assert await sync_accounts(session, desk.mail.jess.secrets, [desk.mail.account], datetime.now(UTC)) == []
    main = "SELECT id FROM calendars WHERE external_id = 'alex.example@gmail.com'"
    times = {"starts_at": "2099-01-05T09:00:00Z", "ends_at": "2099-01-05T10:00:00Z"}
    event = {"title": "The rate", "description": WORDS, "guests": [{"address": ADA}]} | times
    event["calendar_id"] = str((await desk.mail.run(main)).scalar_one())

    async def write(held: HeldRun) -> dict[str, Any]:
        return (await call_tool(held, "event_create", event)).content

    return write


async def warning(desk: Replies, read: Read, write: Write) -> str:
    """Of the card, once a chat read this and wrote that. Empty: it has none."""
    async with desk.chat("Tell Ada") as held:
        await read(held)
        assert (await write(held))["state"] == "asked"
    card = max(await desk.mail.cards("effects.approve"), key=lambda each: (each["created_at"], each["version"]))
    assert WORDS in str(card)
    return card["payload"]["warning"] or ""


@pytest.mark.parametrize("known", [notes, emails, topic])
@pytest.mark.parametrize("text", [reply, new_email, follow_up, invitation])
async def test_what_is_the_other_clients_has_a_warning_and_their_own_has_none(
    desk: Replies,
    text: Callable[[Replies], Awaitable[Write]],
    known: Callable[[Replies, str], Awaitable[Read]],
) -> None:
    write, adas, toms = await text(desk), await known(desk, "Ada"), await known(desk, "Tom")

    assert await warning(desk, adas, write) == ""
    assert "The text uses" in await warning(desk, toms, write)

    assert (desk.sends, desk.mail.jess.google.writes.writes) == ([], [])
