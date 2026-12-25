"""What the tests of sorting do and read: something added and sorted, its review, the items, the Inbox and the plan."""

import json
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from jess.commands import Actor, execute
from jess.commands.items.create import CreateItem
from jess.commands.planning.tasks import read_wanted
from tests.capture_desk import Capturing
from tests.conftest import write_headers
from tests.fake_openrouter import Reply
from tests.sorting_model import asks, option


async def there(desk: Capturing, title: str, **fields: Any) -> str:  # noqa: ANN401
    async with desk.desk.database.transaction(user_id=desk.desk.user) as session:
        command = CreateItem(title=title, space_id=UUID(desk.space), **fields)
        return str((await execute(session, command, actor=Actor.YOU)).value.id)


async def add(desk: Capturing, words: str, *answers: Reply | int, **given: Any) -> str:  # noqa: ANN401
    """What was added, once it was sorted with these answers of the model."""
    desk.desk.outside.answers = list(answers)
    added = await desk.line(words, **given)
    assert added.status_code == 200, added.text
    await desk.work()
    return added.json()["value"]["id"]


async def review(desk: Capturing, capture_id: str) -> dict[str, Any]:
    return (await desk.api.get(f"/api/captures/{capture_id}/review")).json()


async def items(desk: Capturing) -> dict[str, dict[str, Any]]:
    return {each["title"]: each for each in (await desk.api.get("/api/items")).json()["items"]}


async def write(desk: Capturing, method: str, path: str, body: Any = None) -> Any:  # noqa: ANN401
    answer = await desk.api.request(method, f"/api{path}", json=body, headers=write_headers())
    assert answer.status_code == 200, answer.text
    return answer.json()["value"]


async def inbox(desk: Capturing) -> list[dict[str, Any]]:
    groups = (await desk.api.get("/api/decisions")).json()
    return [each for name in ("today", "this_week", "no_rush") for each in groups[name]]


def asked(desk: Capturing, number: int = -1) -> str:
    return json.dumps(json.loads(desk.desk.outside.calls[number].content)["messages"])


async def to_plan(desk: Capturing, first: date | None = None) -> set[str]:
    async with desk.desk.database.transaction(user_id=desk.desk.user) as session:
        wanted = await read_wanted(session, first or datetime.now(UTC).date(), 1, ZoneInfo("UTC"))
    return {each.title for each in wanted}


MARC = asks(
    "What about Marc?",
    option("Call him", title="Call Marc", mode="call", minutes=15),
    option("Write to him", title="Write to Marc", mode="email", minutes=10),
)
