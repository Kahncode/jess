"""Planning rules in your own words, as a test says, proposes, answers and breaks them."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text

from jess.commands.proposals.own_words import KeepOwnWords
from jess.commands.runs.leases import HeldRun
from jess.commands.scheduling.kinds import OwnWordsRule
from jess.commands.scheduling.rules import list_rules
from jess.tools.executor import Answered, call_tool
from tests.agent_run import agent_run
from tests.conftest import write_headers
from tests.library_desk import LibraryDesk
from tests.planning_desk import PlanningDesk

SAID = "No calls on Friday afternoons"
SCRIPT = '''"""{about}."""

from datetime import time

from library.planning import Times, Week, between


class Given(Week):
    pass


class Answer(Times):
    pass


def run(given: Given) -> Answer:
    {body}
'''
FRIDAYS = "return Answer(refused=[between(each, time(12), time(0)) for each in given.days if each.weekday() == 4])"


def its_tests(name: str) -> str:
    return f"from library.scripts.{name} import run\n\n\ndef test_it() -> None:\n    assert run\n"


@dataclass
class RulesDesk:
    plan: PlanningDesk
    library: LibraryDesk
    # Each run of the sandbox that asked rules: how many
    ran: list[int] = field(default_factory=list)

    @asynccontextmanager
    async def chat(self, said: str = SAID) -> AsyncIterator[HeldRun]:
        async with agent_run(self.plan.work, self.plan.client) as held:
            async with self.plan.work.transaction() as session:
                chat = (
                    "INSERT INTO chats (id, user_id, title) SELECT uuidv7(), user_id, 'Rules' FROM runs WHERE id = :run"
                )
                values = {"run": held.id, "said": said}
                chat_id = (await session.execute(text(f"{chat} RETURNING id"), values)).scalar_one()
                values |= {"chat": chat_id}
                await session.execute(text("UPDATE runs SET chat_id = :chat WHERE id = :run"), values)
                message = (
                    "INSERT INTO messages (id, user_id, chat_id, author, text, run_id)"
                    " SELECT uuidv7(), user_id, :chat, 'you', :said, :run FROM runs WHERE id = :run"
                )
                await session.execute(text(message), values)
            yield held

    async def write(self, held: HeldRun, name: str, body: str, about: str = "When not to call") -> Answered:
        script = SCRIPT.format(body=body, about=about)
        files = [
            {"path": f"library/scripts/{name}.py", "text": script},
            {"path": f"library/scripts/{name}_test.py", "text": its_tests(name)},
        ]
        return await self.library.write(held, files)

    async def propose(self, body: str = FRIDAYS, name: str = "friday_calls", **more: Any) -> Answered:  # noqa: ANN401
        """In a chat where you said it: the script, then the card."""
        async with self.chat() as held:
            written = await self.write(held, name, body)
            assert written.status == "done", written.content
            asked = {"words": SAID, "script": name, "strength": "always", "applies_to": {"mode": "call"}, **more}
            return await call_tool(held, "rules_propose_own_words", asked, lambda: self.plan.now)

    async def card(self) -> dict[str, Any]:
        inbox = (await self.plan.api.api.get("/api/decisions")).json()
        every = [*inbox["today"], *inbox["this_week"], *inbox["no_rush"]]
        [card] = [each for each in every if each["kind"].startswith("proposals.")]
        return card

    async def say_yes(self) -> dict[str, Any]:
        """The rule there is then."""
        card = await self.card()
        body = {"version": card["version"], "answer": {"template": "approve", "approved": True}}
        said = await self.plan.api.write(f"/api/decisions/{card['id']}/answer", body)
        assert said.status_code == 200, said.text
        [rule] = await self.rules()
        return rule

    async def rules(self) -> list[dict[str, Any]]:
        every = (await self.plan.api.api.get("/api/rules")).json()
        return [each for each in every if each["parameters"]["kind"] == "own_words"]

    async def change(self, rule: dict[str, Any], **changes: Any) -> None:  # noqa: ANN401
        path = f"/api/rules/{rule['id']}"
        assert (await self.plan.api.api.patch(path, headers=write_headers(), json=changes)).status_code == 200

    async def swap(self, body: str) -> None:
        """As if a yes had been given to a script that does this: a card for it is never raised."""
        async with self.chat() as held:
            await self.write(held, "bad_rule", body, "It doesn't answer")
        async with self.plan.work.transaction() as session:
            there = "SELECT in_use FROM library_files WHERE path = 'library/scripts/bad_rule.py'"
            version = (await session.execute(text(there))).scalar_one()
            [was] = [each for each in await list_rules(session) if isinstance(each.parameters, OwnWordsRule)]
        said = OwnWordsRule(words=SAID, script="bad_rule", version=version)
        await self.plan.run(KeepOwnWords(parameters=said, strength=was.strength, was=was))
