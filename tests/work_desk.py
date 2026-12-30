"""A chat that hands work over, and the worker that does it, which a test runs when it wants to."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands.runs import agents
from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.main import run_worker
from tests.chat_desk import ChatDesk, chat_desk
from tests.fake_openrouter import END, Reply, calls, event, says, words

ASKED: dict[str, Any] = {
    "title": "Skis for two",
    "task": "Compare three shops near the hotel",
    "makes": "The comparison",
}


@asynccontextmanager
async def work_desk(
    settings: JessSettings, database: Database, user: UUID, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ChatDesk]:
    """An answer of yours is taken at once: no ten seconds to undo it."""
    from tests.model_desk import reach  # noqa: PLC0415 - as the other desks have it

    async with chat_desk(settings, database, user, folder) as desk:
        reached = settings.model_copy(update={"secrets": reach(desk.models.secrets)})
        monkeypatch.setattr(agents, "get_settings", lambda: reached)
        for module in ("jess.commands.runs.questions", "jess.chat.work_waiting"):
            monkeypatch.setattr(f"{module}.UNDO_FOR", timedelta(0))
        yield desk


async def handed(desk: ChatDesk, *answers: Reply, **more: Any) -> str:  # noqa: ANN401
    """A chat whose turn handed work over, and ended. `answers`: what the model says next, at the work or in the chat."""
    desk.outside.answers = [calls("work_hand_over", **ASKED), says("Started. I report back here."), *answers]
    return (await desk.talk("Find skis for two", **more))["id"]


async def work(desk: ChatDesk) -> None:
    """All that is due, with a pass over what waits: twice, as an answer queues what goes on."""
    for _ in range(2):
        await run_worker(desk.settings, wait=False, install_signal_handlers=False)


def saying(line: str, tool: str, gate: Any = None, cost: float = 0, **arguments: Any) -> Reply:  # noqa: ANN401
    """A step: what it is at, then a tool."""
    used = event(usage={"prompt_tokens": 10, "completion_tokens": 2, "total_tokens": 12, "cost": cost})
    function = {"name": tool, "arguments": json.dumps(arguments)}
    delta = {"tool_calls": [{"index": 0, "id": f"call-{tool}", "type": "function", "function": function}]}
    choice = {"index": 0, "delta": delta, "finish_reason": "tool_calls", "native_finish_reason": "tool_calls"}
    return Reply([words(line), event(choices=[choice]), *([used, END[-1]] if cost else END)], gate=gate)


def reports(said: str, beside: str = "", gate: Any = None) -> Reply:  # noqa: ANN401
    return calls("final_result", gate=gate, text=said, beside=beside)


async def answer(desk: ChatDesk, card: dict[str, Any], **given: Any) -> None:  # noqa: ANN401
    body = {"version": card["version"], "answer": {"template": card["payload"]["template"], **given}}
    await desk.write("POST", f"/decisions/{card['id']}/answer", body)


async def found(desk: ChatDesk, query: str) -> list[tuple[Any, ...]]:
    async with desk.work.transaction() as session:
        return [tuple(row) for row in (await session.execute(text(query))).all()]


def from_jess(chat: dict[str, Any]) -> list[tuple[str, str]]:
    return [(each["ended"], each["text"]) for each in chat["messages"] if each["author"] == "jess"]
