"""Jess with a mailbox where you write to people, and the routine that follows up, run at a time of the test's own."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from jess.commands.mail.polling import poll_mailbox
from jess.commands.mail_follow_ups import routine
from tests.conftest import write_headers
from tests.fake_openrouter import Reply, calls
from tests.mail_replies_desk import ADA, writes
from tests.mail_sorting_desk import SortingMail

ME = "Me <me@example.com>"
AWAY = {"Auto-Submitted": "auto-replied"}


def asks(*, waits: bool = True) -> Reply:
    """What the model says of the one email you sent."""
    return calls("final_result", emails=[{"number": 0, "waits_for_answer": waits}])


@dataclass
class Following:
    mail: SortingMail
    monkeypatch: pytest.MonkeyPatch

    def send(self, words: str = "Can you send me the plan?", *, thread: str | None = None, **given: Any) -> str:  # noqa: ANN401
        """You write to Ada in Gmail, a minute ago. Its thread."""
        given = {"at": datetime.now(UTC) - timedelta(minutes=1)} | given
        to = {"To": ADA}
        sent = self.mail.box.receive(
            "The floor", words, sender=ME, headers=to, labels=("SENT",), thread=thread, **given
        )
        return self.mail.box.messages[sent]["threadId"]

    def answer(self, thread: str, words: str = "Here it is.", *, at: datetime | None = None, **given: Any) -> None:  # noqa: ANN401
        self.mail.box.receive("Re: The floor", words, sender=ADA, thread=thread, at=at or datetime.now(UTC), **given)

    async def poll(self, at: datetime | None = None) -> None:
        async with self.mail.session() as session:
            await poll_mailbox(session, self.mail.jess.secrets, self.mail.account, at or datetime.now(UTC))

    async def wake(self, *answers: Reply, days: float = 0, poll: bool = True) -> None:
        """The mailbox is read and the routine runs, this many days from now. `answers`: the models'."""
        now = datetime.now(UTC) + timedelta(days=days)
        if poll:
            await self.poll(now)

        async def later(_: object) -> datetime:
            return now

        self.monkeypatch.setattr(routine, "database_now", later)
        self.mail.models.answers = list(answers)
        async with self.mail.session() as session:
            await routine.ROUTINE.script(session)
        await self.mail.work()
        assert self.mail.models.answers == []

    async def ask(self) -> str:
        """An email of yours that asks for something, looked at. Its thread."""
        thread = self.send()
        await self.wake(asks())
        return thread

    async def cards(self, kind: str = "effects.approve") -> list[dict[str, Any]]:
        return await self.mail.cards(kind)

    async def lines(self) -> list[dict[str, Any]]:
        listed = (await self.mail.jess.api.get("/api/automations")).json()
        return [each for each in listed if each["follow_id"]]

    async def label(self, thread: str, name: str, *, on: bool = True) -> None:
        """You put Jess's label on every email of the thread, or take it off."""
        label = next(key for key, each in self.mail.box.labels.items() if each == name)
        for each in [e for e in self.mail.box.messages.values() if e["threadId"] == thread]:
            if not on and label not in each["labelIds"]:
                # A draft of Jess's, written since
                continue
            self.mail.box.move(each["id"], **{"add" if on else "take": label})
        await self.poll()

    async def item(self, title: str, **given: Any) -> str:  # noqa: ANN401
        body = {"title": title, "space_id": str(self.mail.jess.space)} | given
        made = await self.mail.jess.api.post("/api/items", json=body, headers=write_headers())
        assert made.is_success, made.text
        return made.json()["value"]["id"]

    async def status(self, item_id: str) -> str:
        query = "SELECT status FROM items WHERE id = :id"
        return (await self.mail.run(query, id=item_id)).scalar_one()

    async def undo(self, command: str) -> None:
        query = "SELECT id FROM change_sets WHERE command = :command ORDER BY id DESC LIMIT 1"
        change_set = (await self.mail.run(query, command=command)).scalar_one()
        assert (await self.mail.jess.write(f"/api/activity/{change_set}/undo")).is_success


FOLLOW_UP = writes("Did you have time to look at the plan?")
