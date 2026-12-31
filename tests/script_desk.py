"""Scripts that use Jess's tools and reach services, kept by a run and run by another, on the library's desk."""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import insert, text

from jess.commands import Actor, execute
from jess.commands.decisions.answering import answer_card
from jess.commands.decisions.templates import ApproveAnswer
from jess.commands.layer import Command
from jess.commands.workspaces.hosts import AllowHost
from jess.db.decision_models import Decision
from jess.db.secret_models import SecretRow
from jess.outside.markers import unmarked
from jess.tools.executor import Answered
from tests.library_desk import LibraryDesk

HOST = "api.ledgerly.example"
_TESTS = '"""Its tests."""\n'
_SCRIPT = '''"""{name} does its work."""

from pydantic import BaseModel

{jess}from library.needs import Needs

NEEDS = Needs(tools={tools!r}, hosts={hosts!r}, keys={keys!r})


class Given(BaseModel):
    text: str = ""


class Answer(BaseModel):
    said: list[str]


def run(given: Given) -> Answer:
    said: list[str] = []
{body}
    return Answer(said=said)
'''
FOLLOWS = '''"""Adds a task to follow up on another."""

from uuid import UUID

from pydantic import BaseModel

from library.jess import AddedThing, items_create
from library.needs import Needs

NEEDS = Needs(tools=("items_create",))


class Given(BaseModel):
    title: str
    space: UUID


class Answer(BaseModel):
    added: str


def run(given: Given) -> Answer:
    added = items_create(title=f"Follow up on {given.title}", space_id=given.space)
    if not isinstance(added, AddedThing):
        msg = "It was there already"
        raise TypeError(msg)
    return Answer(added=added.title)
'''
FOLLOWS_TEST = """from uuid import UUID

import pytest

from library.jess import AddedThing
from library.scripts import follow
from library.scripts.follow import Given, run


def test_names_the_other(monkeypatch: pytest.MonkeyPatch) -> None:
    given: dict[str, str] = {}

    def stand_in(**said: str) -> AddedThing:
        given.update(said)
        return AddedThing.model_construct(title=said["title"])

    monkeypatch.setattr(follow, "items_create", stand_in)
    assert run(Given(title="the fence", space=UUID(int=1))).added == given["title"] == "Follow up on the fence"
"""
FOLLOW_FILES = [
    {"path": "library/scripts/follow.py", "text": FOLLOWS},
    {"path": "library/scripts/follow_test.py", "text": FOLLOWS_TEST},
]


def script(
    name: str, body: str, tools: Sequence[str] = (), hosts: Sequence[str] = (), keys: Sequence[str] = ()
) -> list[dict[str, Any]]:
    """Its files. `body` has `given`, adds to `said`, and calls `jess.<tool>(…)`."""
    lines = "\n".join(f"    {line}" for line in body.strip().splitlines())
    # Without them where it has none: their types take seconds to write and to read
    jess = "import library.jess as jess\n" if tools or "jess." in body else ""
    code = _SCRIPT.format(name=name, jess=jess, body=lines, tools=tuple(tools), hosts=tuple(hosts), keys=tuple(keys))
    path = f"library/scripts/{name}"
    return [{"path": f"{path}.py", "text": code}, {"path": f"{path}_test.py", "text": _TESTS}]


async def keep(desk: LibraryDesk, name: str, body: str, **needs: Sequence[str]) -> dict[str, Any]:
    """A run writes it, apart from the one that runs it."""
    async with desk.code.run() as held:
        wrote = await desk.write(held, script(name, body, **needs))
    assert wrote.status == "done", wrote.content
    return wrote.content


async def allow(desk: LibraryDesk, host: str = HOST) -> None:
    await you(desk, AllowHost(host=host))


async def you[T](desk: LibraryDesk, command: Command[T]) -> T:
    async with desk.code.work.transaction() as session:
        return (await execute(session, command, actor=Actor.YOU)).value


async def answer(desk: LibraryDesk, decision_id: str, *, yes: bool) -> None:
    async with desk.code.work.transaction() as session:
        card = await session.get_one(Decision, UUID(decision_id))
        await answer_card(session, desk.code.client, card.id, card.version, ApproveAnswer(approved=yes))


async def cards(desk: LibraryDesk) -> list[dict[str, Any]]:
    """Those for a service, each with its lines by their labels."""
    query = "SELECT id, state, payload FROM decisions WHERE kind = 'proposals.code_host' ORDER BY id"
    rows = await desk.rows(query)
    return [{**each, "facts": {one["label"]: one["value"] for one in each["payload"]["facts"]}} for each in rows]


async def save_key(desk: LibraryDesk, name: str, host: str = HOST) -> None:
    async with desk.code.work.transaction() as session:
        user = (await session.execute(text("SELECT id FROM users"))).scalar_one()
        values = {"name": name, "kind": "api_key", "connection": "ledgerly", "allowed_hosts": [host], "purpose": "It"}
        values |= {"id": UUID(int=7), "user_id": user, "standalone": False, "get_again": "There", "scopes": []}
        values |= dict.fromkeys(("created_at", "saved_at"), datetime.now(UTC))
        await session.execute(insert(SecretRow).values(**values))


def answered(ran: Answered) -> Any:  # noqa: ANN401 - as the script gave it
    """What the script gave, without the marks around someone else's words."""
    assert ran.status == "done", ran.content
    return unmarked(ran.content["answer"])["said"]
