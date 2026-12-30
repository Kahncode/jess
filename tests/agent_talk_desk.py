"""Another agent that talks to Jess with its key, a fake OpenRouter that answers, and a thing outside that it can ask to move."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx2 import AsyncClient

from jess.commands.effects.requesting import RequestEffect
from jess.db.database import Database
from jess.settings import JessSettings
from jess.tools import grants
from jess.tools.effects import EffectResult, run_effect
from jess.tools.labels import NoArguments
from jess.tools.registry import FOR_AGENTS, TOOLS, Call, Result, Tool
from tests.agent_keys_desk import as_agent, make_key, once
from tests.chat_desk import ChatDesk, chat_desk
from tests.effect_desk import EffectDesk, effect_desk
from tests.items import item, space

MOVE = "move_thing"


@dataclass
class Talking:
    desk: ChatDesk
    effects: EffectDesk
    agent: AsyncClient
    key: dict[str, Any]
    secret: str
    work: UUID

    async def send(self, text: str, headers: dict[str, str] | None = None, status: int = 200, **more: Any) -> Any:  # noqa: ANN401
        body = {"text": text, **more}
        answer = await self.agent.post("/api/agent/messages", json=body, headers=headers or once())
        assert answer.status_code == status, answer.text
        return answer.json()

    async def answer(self, message_id: str) -> Any:  # noqa: ANN401
        answer = await self.agent.get(f"/api/agent/messages/{message_id}")
        assert answer.status_code == 200, answer.text
        return answer.json()

    def patience(self, seconds: float) -> None:
        """How long a request waits for the answer."""
        state = self.desk.app.state
        agents = state.settings.agents.model_copy(update={"answer_within_seconds": seconds})
        state.settings = state.settings.model_copy(update={"agents": agents})


@asynccontextmanager
async def talking(
    settings: JessSettings,
    database: Database,
    user: UUID,
    folder: Path,
    patch: pytest.MonkeyPatch,
    **key: Any,  # noqa: ANN401
) -> AsyncIterator[Talking]:
    (things := folder / "things").mkdir()
    async with chat_desk(settings, database, user, folder) as desk:
        effects = await effect_desk(desk.work, things, with_model=False)
        # An effect that touches only you, which your own message would allow at once

        async def move(call: Call, _: NoArguments) -> Result:
            # The thing is behind this desk's own `secrets`
            held = replace(call.held, _client=effects.client)
            return await run_effect(replace(call, held=held), effects.move())

        asks = Tool(
            MOVE, "Move it", NoArguments, move, FOR_AGENTS, frozenset({RequestEffect.command}), answers=EffectResult
        )
        patch.setitem(TOOLS, MOVE, asks)
        patch.setattr(grants, "_YOURS_THERE", grants._YOURS_THERE | {MOVE})  # noqa: SLF001
        async with desk.work.transaction() as session:
            work, home = effects.space_id, await space(session, "Home")
            await item(session, "Send the logo to Northwind", space_id=work)
            await item(session, "Book the clinic", space_id=home)
        made = await make_key(desk.api, work, **{"can_talk": True} | key)
        async with as_agent(desk.app, made["secret"]) as agent:
            yield Talking(desk, effects, agent, made["key"], made["secret"], work)
