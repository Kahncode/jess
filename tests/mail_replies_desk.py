"""Jess with a mailbox that may send, the run of a chat to write emails in, and a fake OpenRouter that writes them."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import httpx2
import pytest

from jess.commands.effects import doing, looking
from jess.commands.effects.doing import make_approved
from jess.commands.mail_replies import following, leaving
from jess.commands.mail_replies.following import follow
from jess.commands.people.addresses import AddAddress, NewAddress
from jess.commands.people.persons import AddPerson
from jess.commands.people.views import Channel
from jess.commands.runs.leases import HeldRun
from jess.db.database import Database
from jess.jobs import Work
from jess.settings import DataSettings, JessSettings
from jess.tools import mail as mail_tools
from jess.tools.executor import call_tool
from shared.sign_in_contract import Provider, connection_name
from tests.brain_desk import data_folder
from tests.effect_desk import EffectDesk, Things, verdict
from tests.fake_openrouter import FakeOpenRouter, Reply, calls
from tests.items import run
from tests.mail_sorting_desk import SortingMail, sorting_mail

ADA, TOM = "ada@example.com", "tom@example.net"
WANTS_AN_ANSWER = {"needs_user": True, "calls_for": ["reply"]}


def writes(text: str, *, subject: str = "", to_everyone: bool = False) -> Reply:
    return calls("final_result", subject=subject, text=text, to_everyone=to_everyone)


@dataclass
class Replies:
    mail: SortingMail
    effects: EffectDesk
    folder: Path

    @property
    def connection(self) -> str:
        return connection_name(Provider.GOOGLE, self.mail.account)

    @property
    def sent(self) -> list[dict[str, Any]]:
        return [each for each in self.mail.box.messages.values() if "SENT" in each["labelIds"]]

    @property
    def sends(self) -> list[httpx2.Request]:
        """Every request to send something, unlike the probe's two, which have nothing to."""
        return [e for e in self.mail.jess.google.requests if e.url.path.endswith("/send") and b'"raw"' in e.content]

    def draft(self) -> str:
        """The only one in the mailbox."""
        (draft_id,) = self.mail.box.drafts
        return draft_id

    def edit(self, text: str, to: str = ADA) -> None:
        """You change it in Gmail."""
        self.mail.box.put_draft(self.draft(), {"To": to, "Subject": "Re: The floor"}, text)

    @asynccontextmanager
    async def chat(self, said: str = "Answer Ada") -> AsyncIterator[HeldRun]:
        async with self.effects.run("chat", said=said) as held:
            yield held

    async def receive(self, words: str = "Can you come on Monday to see the floor?", **given: Any) -> UUID:  # noqa: ANN401
        external_id = await self.mail.receive("The floor", words, at=datetime.now(UTC), **given)
        query = "SELECT id FROM emails WHERE external_id = :id"
        return (await self.mail.run(query, id=external_id)).scalar_one()

    async def write(self, held: HeldRun, text: str, **wanted: Any) -> dict[str, Any]:  # noqa: ANN401
        """`text`: what the model writes."""
        self.mail.models.answers = [writes(text)]
        answered = await call_tool(held, "mail_write", {"say": "Say yes", **wanted})
        assert self.mail.models.answers == []
        return answered.content

    async def ask(self, text: str = "Monday works.", said: str = "Answer Ada", **wanted: Any) -> dict[str, Any]:  # noqa: ANN401
        """A reply to an email of Ada's, asked for in a chat. Its card."""
        email_id = wanted.pop("email_id", None) or await self.receive()
        async with self.chat(said) as held:
            assert (await self.write(held, text, email_id=str(email_id), **wanted))["state"] == "asked"
        return await self.card()

    async def card(self, kind: str = "effects.approve") -> dict[str, Any]:
        (card,) = await self.mail.cards(kind)
        return card

    async def yes(self, card: dict[str, Any]) -> str:
        """You approve it, and ten seconds go by. How it ended."""
        await self.mail.answer(card, approved=True)
        return (await self.effects.carry_out()).state

    async def again(self) -> str:
        """Its job once more, as after a restart."""
        effect = (await self.effects.effects())[-1]
        await make_approved(self.effects.work, self.effects.client, effect.id)
        return (await self.effects.effects())[-1].state

    async def follow(self) -> None:
        await follow(self.effects.work, self.effects.client, self.mail.account)

    async def later(self) -> None:
        """Undo is no longer offered: the jobs that waited for that are done."""
        await self.mail.run("UPDATE procrastinate_jobs SET scheduled_at = now() WHERE status = 'todo'")
        await self.mail.work()

    def keep_file(self, name: str, content: bytes) -> None:
        path = self.folder / "files" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def shown(card: dict[str, Any]) -> dict[str, list[str]]:
    lines: dict[str, list[str]] = {}
    for each in card["payload"]["facts"]:
        lines.setdefault(each["label"], []).append(each["value"])
    return lines


def told(request: httpx2.Request) -> str:
    """What a model was given."""
    return "\n".join(str(each["content"]) for each in json.loads(request.content)["messages"])


@asynccontextmanager
async def replies_desk(  # noqa: PLR0913 - what a desk is made of, and its choice
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    folder: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    send: bool = True,
) -> AsyncIterator[Replies]:
    root = data_folder(folder)
    kept = settings.model_copy(update={"data": DataSettings(root=root)})
    async with sorting_mail(kept, database, user_id, folder, monkeypatch, send=send) as mail:
        work, jess = Work(database, user_id), mail.jess
        mail.models.answer = verdict()
        for module in (doing, following, leaving, looking):
            # Their jobs, with the desk's own `secrets`
            monkeypatch.setattr(module, "SecretsClient", lambda _: jess.secrets)
        monkeypatch.setattr(mail_tools, "data_root", lambda _: root)
        async with work.transaction() as session:
            for name, address in (("Ada", ADA), ("Tom", TOM)):
                person = (await run(session, AddPerson(name=name))).id
                email = NewAddress(channel=Channel.EMAIL, address=address)
                await run(session, AddAddress(person_id=person, new=email))
        effects = EffectDesk(work, jess.secrets, Things(), FakeOpenRouter(), jess.space, uuid7())
        yield Replies(mail, effects, root)
