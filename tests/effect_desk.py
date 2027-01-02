"""An effect made for the tests, with the real `secrets` service between it and the service it changes."""

import json
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar, Literal
from uuid import UUID, uuid7

import httpx2
from sqlalchemy import insert, select, text, update

from jess.commands import Actor, execute
from jess.commands.decisions.answering import AnswerDecision
from jess.commands.decisions.templates import ApproveAnswer, Fact
from jess.commands.decisions.views import DecisionView
from jess.commands.effects.actions import (
    OWN,
    Declared,
    Doing,
    Effect,
    EffectFailedError,
    Recipient,
    TargetState,
    register_effect,
)
from jess.commands.effects.doing import Acted, act, make_approved
from jess.commands.effects.limits import Limit
from jess.commands.effects.trust import SetTrustRule
from jess.commands.layer import ChangeSetRow, Executed, recording
from jess.commands.models.choosing import PickModels
from jess.commands.models.prices import read_prices
from jess.commands.runs.leases import HeldRun
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.recording import record_secret_events
from jess.db.chat_models import Chat, Message
from jess.db.effect_models import EffectRow
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.jobs import Work
from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from shared.effect_contract import Level
from shared.forward_contract import ForwardRequest
from shared.sign_in_contract import Provider
from tests.agent_run import Trigger, agent_run
from tests.fake_domains import FakeDomains
from tests.fake_openrouter import KEY, LARGE, SMALL, FakeOpenRouter, Reply, calls, picked
from tests.items import space
from tests.secrets_service import HOST, client_of, details, service

COMMAND = frozenset({"effects.request"})


class MoveThing(Effect):
    """Move a thing at the service, and tell its guests."""

    action = "tests.move"
    provider: ClassVar[Provider | None] = None
    does = "move things"
    does_for = "move things with"
    happened = "It moved"
    did_not = "It didn't"
    yes_label = "Move it"
    no_label = "Leave it"
    space_id: UUID
    secret_id: UUID
    thing: str = "dentist"
    to: str = "Thursday"
    guests: tuple[str, ...] = ()
    lasting: bool = False
    # What a run wrote, which its guests get
    words: str | None = None

    def _request(self, user_id: UUID, method: Literal["GET", "PATCH"], body: bytes = b"") -> ForwardRequest:
        url = f"https://{HOST}/{self.thing}"
        return ForwardRequest(user=user_id, connection=OWN, secret_id=self.secret_id, method=method, url=url, body=body)

    async def read_target(self, doing: Doing) -> TargetState | None:
        said = json.loads((await doing.client.forward(self._request(doing.user_id, "GET"))).body)
        return TargetState(version=str(said["version"]), facts={"When": said["when"]})

    def declare(self, target: TargetState | None) -> Declared:  # noqa: ARG002
        recipients = tuple(Recipient(address=each) for each in self.guests)
        return Declared(
            connection=OWN,
            space_id=self.space_id,
            target=self.thing,
            recipients=recipients,
            text=self.words,
            reaches_others=bool(recipients),
            undoable=not self.lasting,
        )

    def title(self) -> str:
        return f"Move {self.thing} to {self.to}"

    def facts(self, target: TargetState | None) -> list[Fact]:
        return [Fact(label="From", value=target.facts["When"] if target else "?"), Fact(label="To", value=self.to)]

    def for_checker(self, target: TargetState | None) -> list[Fact]:
        return [Fact(label="Thing", value=self.thing), *self.facts(target)]

    async def perform(self, doing: Doing) -> None:
        # The body a `Base64Bytes` field takes is encoded already
        answer = await doing.client.forward(self._request(doing.user_id, "PATCH", _encoded({"when": self.to})))
        if answer.status != httpx2.codes.OK:
            words = "It was refused"
            raise EffectFailedError(words)


class RenameThing(MoveThing):
    """Another action on the same things."""

    action = "tests.rename"


class PayThing(MoveThing):
    action = "tests.pay"
    limit = Limit.MONEY


class DeleteThing(MoveThing):
    action = "tests.delete"
    limit = Limit.DELETES


for each in (MoveThing, RenameThing, PayThing, DeleteThing):
    register_effect(each)


def _encoded(body: dict[str, Any]) -> bytes:
    import base64  # noqa: PLC0415

    return base64.b64encode(json.dumps(body).encode())


@dataclass
class Things:
    """The service: each thing has a version, which moves on with each change."""

    when: str = "Monday"
    version: int = 1
    moves: list[str] = field(default_factory=list)
    # What happens in place of its answer to a move
    instead: Callable[[], httpx2.Response] | None = None
    # It answers a page of its proxy's, in place of the thing
    unreadable: bool = False

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        if self.unreadable:
            return httpx2.Response(503, text="<h1>Unavailable</h1>")
        if request.method == "PATCH":
            self.moves.append(json.loads(request.content)["when"])
            if self.instead is not None:
                return self.instead()
            self.edit(self.moves[-1])
        return httpx2.Response(200, json={"when": self.when, "version": self.version})

    def edit(self, when: str) -> None:
        self.when, self.version = when, self.version + 1


@dataclass
class EffectDesk:
    work: Work
    client: SecretsClient
    things: Things
    # The safety checker's model: it says a clear yes, unless told otherwise
    model: FakeOpenRouter
    space_id: UUID
    secret_id: UUID
    domains: FakeDomains = field(default_factory=FakeDomains)

    def move(self, kind: type[MoveThing] = MoveThing, **given: Any) -> MoveThing:  # noqa: ANN401
        return kind(space_id=self.space_id, secret_id=self.secret_id, **given)

    @asynccontextmanager
    async def run(
        self, trigger: Trigger = "background", *, tainted: bool = False, said: str = "Move it"
    ) -> AsyncIterator[HeldRun]:
        """A chat's answers a message written now, `said`."""
        async with agent_run(self.work, self.client, trigger) as held:
            async with self.work.transaction() as session:
                await session.execute(update(Run).where(Run.id == held.id).values(tainted=tainted))
                if trigger == "chat":
                    shared = {"user_id": await require_user(session)}
                    chat_id = uuid7()
                    await session.execute(insert(Chat).values(id=chat_id, title="Move it", **shared))
                    await session.execute(update(Run).where(Run.id == held.id).values(chat_id=chat_id))
                    message = {"id": uuid7(), "chat_id": chat_id, "author": "you", "text": said}
                    await session.execute(insert(Message).values(run_id=held.id, **message, **shared))
            yield held

    async def allow(
        self,
        recipient: str | None = None,
        level: Level = Level.TELL,
        action: str = "tests.move",
        connection: str = "jess",
    ) -> None:
        rule = {"connection": connection, "action": action, "space_id": self.space_id, "recipient": recipient}
        async with self.work.transaction() as session:
            await execute(session, SetTrustRule.model_validate(rule | {"level": level}), actor=Actor.YOU)

    async def want(self, held: HeldRun, effect: Effect) -> Acted:
        return await act(held.work(COMMAND), held.client, effect)

    async def asked(self, effect: Effect) -> DecisionView:
        """The card background work raises for it."""
        async with self.run() as held:
            acted = await self.want(held, effect)
        assert acted.card is not None
        return acted.card

    async def answer(self, card: DecisionView, *, approved: bool = True, **more: Any) -> Executed[Any]:  # noqa: ANN401
        answer = ApproveAnswer(approved=approved, **more)
        async with self.work.transaction() as session:
            command = AnswerDecision(decision_id=card.id, version=card.version, answer=answer)
            return await execute(session, command, actor=Actor.YOU)

    async def effects(self) -> list[EffectRow]:
        async with self.work.transaction() as session:
            return list((await session.execute(select(EffectRow).order_by(EffectRow.id))).scalars())

    async def carry_out(self) -> EffectRow:
        """Ten seconds later: the job of the last effect you said yes to."""
        effect_id = (await self.effects())[-1].id
        await self.set_effect(effect_id, not_before="now() - interval '1 second'")
        await make_approved(self.work, self.client, effect_id)
        return next(row for row in await self.effects() if row.id == effect_id)

    async def set_effect(self, effect_id: UUID, **columns: str) -> None:
        values = ", ".join(f"{name} = {value}" for name, value in columns.items())
        await self.write(f"UPDATE effects SET {values} WHERE id = '{effect_id}'")  # noqa: S608 - the tests' own

    async def write(self, statement: str) -> None:
        async with self.work.transaction() as session, recording(session, ChangeSetRow(Actor.SYSTEM, "Later")):
            await session.execute(text(statement))

    async def open_cards(self) -> list[dict[str, Any]]:
        async with self.work.transaction() as session:
            query = text("SELECT id, kind, payload, version FROM decisions WHERE state = 'open' ORDER BY id")
            return [dict(row) for row in (await session.execute(query)).mappings()]


def verdict(*, as_asked: bool = True, probability: float = 0.98) -> Reply:
    return calls("final_result", as_asked=as_asked, probability=probability)


async def effect_desk(work: Work, folder: Path, *, with_model: bool = True) -> EffectDesk:
    """Without a model of its own, for a desk that has one."""
    vault, things, model = Vault.open(folder / "vault.db", new_key()), Things(), FakeOpenRouter()
    model.answer = verdict()

    domains = FakeDomains()

    def outside(request: httpx2.Request) -> httpx2.Response:
        if domains.answers_for(request):
            return domains(request)
        return model(request) if request.url.path.startswith("/api/v1/") else things(request)

    async with work.transaction() as session:
        user_id, space_id = await require_user(session), await space(session, "Work")
    secret_id = vault.store(user=user_id, details=details(OWN), value="sk-things")
    if with_model:
        vault.store(user=user_id, details=details(), value=KEY)
    client = client_of(service(vault, outside), folder)
    if not with_model:
        return EffectDesk(work, client, things, model, space_id, secret_id, domains)
    async with work.transaction() as session:
        await record_secret_events(session, client)
        await read_prices(session, client)
        await execute(session, PickModels(main=picked(LARGE), cheap=picked(SMALL)), actor=Actor.YOU)
    return EffectDesk(work, client, things, model, space_id, secret_id, domains)
