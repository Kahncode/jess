"""Jess with a mailbox, a fake OpenRouter that sorts, and the routine "Sort new mail" run at a time of the test's own."""

import itertools
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import Result, text

from jess.commands.mail.polling import poll_mailbox
from jess.commands.mail_sorting import routine
from jess.commands.runs import agents
from jess.commands.runs.registry import Outcome
from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.main import run_worker
from tests.conftest import write_headers
from tests.connected_jess import ConnectedJess, connected_jess
from tests.fake_google import mailbox
from tests.fake_mcp import FakeMcp
from tests.fake_openrouter import FakeOpenRouter, Reply, calls

ACCOUNT = "1001"
ADA = "Ada Example <ada@example.com>"
MALLORY = "Mallory <mallory@example.org>"


def tomorrow(hour: int = 12) -> datetime:
    """A day that isn't over yet, whenever the test runs."""
    return datetime.combine(datetime.now(UTC).date() + timedelta(days=1), time(hour), UTC)


def read(*emails: dict[str, Any]) -> Reply:
    """What the model says of the emails, in the order it was given them."""
    said = [{"number": number, "needs_user": False} | each for number, each in enumerate(emails)]
    return calls("final_result", emails=said)


def to_do(*titles: str) -> dict[str, Any]:
    return {"needs_user": True, "calls_for": ["task"], "to_do": [{"title": each} for each in titles]}


@dataclass
class SortingMail:
    jess: ConnectedJess
    models: FakeOpenRouter
    settings: JessSettings
    database: Database
    user: UUID
    account: UUID
    monkeypatch: pytest.MonkeyPatch
    now: datetime = field(default_factory=tomorrow)

    @property
    def box(self) -> mailbox.Mailbox:
        return self.jess.google.accounts[ACCOUNT].mail

    def session(self) -> Any:  # noqa: ANN401
        return self.database.transaction(user_id=self.user)

    async def choose(self, **choice: bool) -> None:
        path = f"/api/connections/{self.account}/mail"
        assert (await self.jess.api.put(path, headers=write_headers(), json=choice)).is_success

    async def receive(self, subject: str, words: str = "Hello.", sender: str = ADA, **given: Any) -> str:  # noqa: ANN401
        """It arrives an hour before now, and is found."""
        given = {"at": self.now - timedelta(hours=1)} | given
        external_id = self.box.receive(subject, words, sender=sender, **given)
        async with self.session() as session:
            await poll_mailbox(session, self.jess.secrets, self.account, self.now)
        return external_id

    async def wake(self, *answers: Reply | int) -> Outcome:
        """The routine's script, then all the jobs it queued. `answers`: the model's, one for each call."""
        self.models.answers = list(answers)
        async with self.session() as session:
            outcome = await routine.ROUTINE.script(session)
        await self.work()
        assert self.models.answers == []
        return outcome

    async def work(self) -> None:
        due = "SELECT count(*) FROM procrastinate_jobs WHERE status = 'todo' AND coalesce(scheduled_at <= now(), true)"
        while (await self.run(due)).scalar_one():
            await run_worker(self.settings, wait=False, install_signal_handlers=False)

    async def sorted(self) -> list[dict[str, Any]]:
        answer = await self.jess.api.get("/api/mail/sorted")
        assert answer.status_code == 200, answer.text
        return answer.json()

    async def correct(self, subject: str, *, matters: bool) -> str:
        email = next(each for each in await self.sorted() if each["subject"] == subject)
        path = f"/api/mail/sorted/{email['email_id']}/correction"
        done = await self.jess.api.put(path, headers=write_headers(), json={"matters": matters})
        assert done.status_code == 200, done.text
        return done.json()["change_set_id"]

    async def cards(self, kind: str) -> list[dict[str, Any]]:
        return [each for each in await self.jess.cards() if each["kind"] == kind]

    async def answer(self, card: dict[str, Any], **answer: Any) -> None:  # noqa: ANN401
        body = {"version": card["version"], "answer": {"template": card["payload"]["template"], **answer}}
        done = await self.jess.write(f"/api/decisions/{card['id']}/answer", body)
        assert done.status_code == 200, done.text

    async def run(self, statement: str, **values: object) -> Result[Any]:
        async with self.session() as session:
            return await session.execute(text(statement), values)

    def asked(self) -> int:
        """How often a model was asked anything, the checks for orders included."""
        return len(self.models.calls) + len(self.models.checks)


async def _nothing() -> None:
    """The desk closes its client itself."""


@asynccontextmanager
async def sorting_mail(  # noqa: PLR0913 - what a desk is made of
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    server: FakeMcp | None = None,
    **choice: bool,
) -> AsyncIterator[SortingMail]:
    models = FakeOpenRouter()
    async with connected_jess(settings, database, user_id, folder, models, server=server) as jess:
        desk = SortingMail(jess, models, settings, database, user_id, UUID(await jess.add()), monkeypatch)

        async def now(_: object) -> datetime:
            # Each a little later, so that what came first is told from what came next
            return desk.now + timedelta(microseconds=next(ticks))

        ticks = itertools.count()
        monkeypatch.setattr(routine, "database_now", now)
        monkeypatch.setattr(agents, "SecretsClient", lambda _: jess.secrets)
        monkeypatch.setattr(jess.secrets, "close", _nothing)
        await desk.choose(**{"on": True} | choice)
        await jess.sign_in(str(desk.account), ACCOUNT)
        yield desk
        monkeypatch.undo()
