"""Jess with a mailbox and a Drive of a few files, and the run of a chat that uses it."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.runs.leases import HeldRun
from jess.db.database import Database
from jess.settings import JessSettings
from jess.tools.executor import Answered, call_tool
from tests.conftest import write_headers
from tests.fake_google.drive_api import FOLDER, FakeDrive
from tests.mail_replies_desk import Replies, replies_desk
from tests.mail_sorting_desk import ACCOUNT

FOLDERS = {"sees": "folders", "write": True, "folders": ["ski"]}
TABLES = "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE'"


@dataclass
class DriveDesk:
    replies: Replies

    @property
    def drive(self) -> FakeDrive:
        return self.replies.mail.jess.google.accounts[ACCOUNT].drive

    def ref(self, file_id: str) -> dict[str, str]:
        return {"connection_id": str(self.replies.mail.account), "file_id": file_id}

    async def choose(self, **choice: Any) -> None:  # noqa: ANN401
        """In Settings, then at Google."""
        jess, account = self.replies.mail.jess, self.replies.mail.account
        chosen = await jess.api.put(f"/api/connections/{account}/drive", headers=write_headers(), json=choice)
        assert chosen.status_code == 200, chosen.text
        await jess.sign_in(str(account), ACCOUNT)

    @asynccontextmanager
    async def chat(self) -> AsyncIterator[HeldRun]:
        async with self.replies.chat("Look in my Drive") as held:
            yield held

    async def call(self, tool: str, **given: Any) -> Answered:  # noqa: ANN401
        """In a chat of its own."""
        async with self.chat() as held:
            return await call_tool(held, tool, given)

    async def asked(self, tool: str, **given: Any) -> dict[str, Any]:  # noqa: ANN401
        """The card it raises."""
        answered = await self.call(tool, **given)
        assert answered.content.get("state") == "asked", answered.content
        return await self.replies.card()

    async def tables(self) -> str:
        """Every row of every table."""
        said = ""
        for table in (await self.replies.mail.run(TABLES)).scalars().all():
            query = f"SELECT t::text FROM {table} t"  # noqa: S608 - the database's own names
            said += "\n".join((await self.replies.mail.run(query)).scalars())
        return said


@asynccontextmanager
async def drive_desk(
    settings: JessSettings, database: Database, user_id: UUID, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[DriveDesk]:
    """You picked the folder "Ski": what is in "Other" isn't for Jess."""
    async with replies_desk(settings, database, user_id, folder, monkeypatch) as replies:
        desk = DriveDesk(replies)
        await desk.choose(**FOLDERS)
        desk.drive.put("ski", "Ski", kind=FOLDER)
        desk.drive.put("other", "Other", kind=FOLDER)
        desk.drive.put("cabins", "Cabins", kind=FOLDER, parents=("ski",))
        desk.drive.put("team", "Team", kind=FOLDER, parents=("ski",), shared=True)
        desk.drive.put("plan", "Plan", content=b"The cabin has a Zanzibar stove", parents=("ski",))
        desk.drive.put("letter", "Letter", content=b"The cabin costs a Quetzal", parents=("other",))
        yield desk
