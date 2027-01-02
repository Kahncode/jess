"""A connected account whose Jess calendar a test sets up and writes in, as planning will."""

import uuid
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor
from jess.commands.calendars.commands import BlockEvent, LinkBlocks, example_block
from jess.commands.calendars.jess_calendar import jess_calendar, main_calendar
from jess.commands.calendars.writes import EventWrite
from jess.commands.calendars.writing import write_events
from jess.commands.layer import Done
from jess.db.database import Database
from jess.db.models import PlannedBlock
from jess.providers.writing import EventContent
from jess.settings import JessSettings
from tests.calendar_copy import NOW, Copy
from tests.connected_jess import connected_jess
from tests.fake_calendar_writes import FakeWrites
from tests.fake_google.accounts import Account
from tests.fake_openrouter import FakeOpenRouter


def content(title: str, hour: int = 9, item: UUID | None = None) -> EventContent:
    starts_at = NOW.replace(hour=hour) + timedelta(days=7)
    return EventContent(
        item_id=item or uuid.uuid7(), title=title, starts_at=starts_at, ends_at=starts_at + timedelta(hours=1)
    )


@dataclass
class Desk:
    """A connected account with its Jess calendar, and a planned block for each event written."""

    copy: Copy
    jess: str

    @property
    def google(self) -> FakeWrites:
        return self.copy.jess.google.writes

    @property
    def account(self) -> Account:
        """The account at Google."""
        return self.copy.jess.google.accounts["1001"]

    def add_calendars(self, *entries: dict[str, Any]) -> None:
        for each in entries:
            self.account.calendars.put(each["id"], each)

    def says(self, calendar: str) -> dict[str, str]:
        """Each event's title at Google, by id."""
        return {key: each["summary"] for key, each in self.google.events.kept(calendar).items()}

    async def set_up(self, **answer: Any) -> dict[str, Any]:  # noqa: ANN401
        done = await self.copy.jess.write(f"/api/connections/{self.copy.account}/jess-calendar", answer)
        assert done.status_code == 200, done.text
        return done.json()["value"]

    async def write(self, *wanted: tuple[str, EventContent | None], main: Sequence[str] = ()) -> UUID:
        """Bring each event to its content, those in `main` in the main calendar. The change set."""
        async with self.copy.database.transaction(user_id=self.copy.user) as session:
            own, yours = await jess_calendar(session), await main_calendar(session, self.copy.account)
            assert own is not None
            assert yours is not None
            writes, links = [], []
            for event_id, to in wanted:
                calendar = yours if event_id in main else own
                kept = self.google.events.kept(calendar.external_id).get(event_id)
                writes.append(EventWrite(calendar, event_id, to, etag=kept["etag"] if kept else None))
                query = select(PlannedBlock.id).where(PlannedBlock.google_event_id == event_id)
                block = (await session.execute(query)).scalar_one_or_none() or await example_block(session)
                calendar_id = calendar.external_id if to else None
                links.append(BlockEvent(block_id=block, calendar_id=calendar_id, event_id=event_id if to else None))
            client = self.copy.jess.secrets
            command = _Plan(links=tuple(links), summary="Planned your week")
            done = await write_events(session, client, writes, command, actor=Actor.JESS, now=NOW)
        assert done.change_set_id is not None
        return done.change_set_id

    async def undo(self, change_set_id: UUID) -> httpx2.Response:
        return await self.copy.jess.write(f"/api/activity/{change_set_id}/undo")

    async def rows(self, table: Any) -> list[Any]:  # noqa: ANN401
        async with self.copy.database.transaction(user_id=self.copy.user) as session:
            return list((await session.execute(select(table).order_by(table.id))).scalars())


class _Plan(LinkBlocks):
    """As planning will: the block's own row changes with its event."""

    async def apply(self, session: AsyncSession) -> Done[None]:
        done = await super().apply(session)
        for link in self.links:
            moved = text("UPDATE blocks SET on_date = on_date + 1 WHERE id = :id")
            await session.execute(moved, {"id": link.block_id})
        return done


@asynccontextmanager
async def calendar_desk(  # noqa: PLR0913 - what a desk is made of
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    folder: Path,
    models: FakeOpenRouter | None = None,
    *,
    tells_guests: bool = False,
) -> AsyncIterator[Desk]:
    async with connected_jess(settings, database, user_id, folder, models) as jess:
        yield Desk(await Copy.connect(jess, database, user_id), "")
        # Google's default is to email the guests. A test of a change they are told of looks at it itself
        written = [each.url for each in jess.google.requests if each.method != "GET" and "/events" in each.url.path]
        said = [dict(url.params).get("sendUpdates") for url in written]
        assert all(each == "none" or (tells_guests and each == "all") for each in said)
