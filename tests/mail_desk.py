"""A connected account with its mail on, read at a time of its own: Jess's API, the real `secrets` and a fake Google."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.mail.polling import poll_mailbox
from jess.db.database import Database
from jess.db.mail_models import EmailRow, Mailbox
from jess.settings import JessSettings
from tests.conftest import write_headers
from tests.connected_jess import ConnectedJess, connected_jess
from tests.fake_google import mailbox

ACCOUNT = "1001"
NOW = datetime(2026, 12, 24, 10, tzinfo=UTC)
SECRETS_OF_AN_EMAIL = ("the wedding is off", "Nobody knows yet", "%PDF-the-whole-story")


@dataclass
class MailDesk:
    jess: ConnectedJess
    database: Database
    user: UUID
    account: UUID

    @property
    def box(self) -> mailbox.Mailbox:
        return self.jess.google.accounts[ACCOUNT].mail

    def session(self) -> Any:  # noqa: ANN401
        return self.database.transaction(user_id=self.user)

    async def choose(self, **choice: bool) -> dict[str, Any]:
        path = f"/api/connections/{self.account}/mail"
        chosen = await self.jess.api.put(path, headers=write_headers(), json=choice)
        assert chosen.status_code == 200, chosen.text
        return chosen.json()["value"]

    async def sign_in(self, **given: Any) -> dict[str, str]:  # noqa: ANN401
        return await self.jess.sign_in(str(self.account), ACCOUNT, **given)

    async def test(self) -> dict[str, Any]:
        return (await self.jess.test(str(self.account)))["mail"]

    async def read(self, now: datetime = NOW) -> None:
        async with self.session() as session:
            await poll_mailbox(session, self.jess.secrets, self.account, now)

    async def subjects(self) -> list[str]:
        """Of the emails found, in the order they came."""
        async with self.session() as session:
            return list((await session.execute(select(EmailRow.subject).order_by(EmailRow.at))).scalars())

    async def mailbox(self) -> Mailbox | None:
        async with self.session() as session:
            return await _mailbox(session, self.account)


async def _mailbox(session: AsyncSession, account: UUID) -> Mailbox | None:
    return await session.get(Mailbox, account)


@asynccontextmanager
async def mail_desk(
    settings: JessSettings, database: Database, user_id: UUID, folder: Path, **choice: bool
) -> AsyncIterator[MailDesk]:
    async with connected_jess(settings, database, user_id, folder) as jess:
        desk = MailDesk(jess, database, user_id, UUID(await jess.add()))
        await desk.choose(**{"on": True} | choice)
        await desk.sign_in()
        yield desk


def ago(**given: int) -> datetime:
    return NOW - timedelta(**given)
