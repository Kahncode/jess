"""Tasks given to Jess, on the desk of a chat's work: its runs, and what became of them."""

from typing import Any
from uuid import UUID

from jess.commands.item_work.keeping_up import keep_up
from jess.commands.items.common import Owner
from jess.commands.layer import Command
from tests.chat_desk import ChatDesk
from tests.fake_openrouter import Reply, calls
from tests.items import item, run, space
from tests.work_desk import found


def ends(how: str, result: str = "", gate: Any = None, **more: Any) -> Reply:  # noqa: ANN401
    return calls("final_result", gate=gate, how=how, result=result, **more)


async def given(desk: ChatDesk, title: str, **fields: Any) -> UUID:  # noqa: ANN401
    """A task, Jess's unless its `owner` says otherwise."""
    fields = {"owner": Owner.JESS, **fields}
    async with desk.work.transaction() as session:
        if "space_id" not in fields:
            fields["space_id"] = await space(session, f"Of {title}")
        return (await item(session, title, **fields)).id


async def do(desk: ChatDesk, command: Command[Any]) -> None:
    async with desk.work.transaction() as session:
        await run(session, command)


async def pass_over(desk: ChatDesk) -> None:
    """The worker's pass, alone."""
    async with desk.work.transaction() as session:
        await keep_up(session)


async def runs_on(desk: ChatDesk, item_id: UUID) -> list[str]:
    """How each of its runs ended, or is."""
    query = f"SELECT coalesce(result, status) FROM runs WHERE item_id = '{item_id}' ORDER BY id"  # noqa: S608
    return [how for (how,) in await found(desk, query)]


async def notes(desk: ChatDesk, item_id: UUID) -> list[str]:
    log = (await desk.read(f"/items/{item_id}"))["log"]
    return [each["text"] for each in log if each["kind"] == "note"]


async def cards(desk: ChatDesk) -> list[dict[str, Any]]:
    """The open ones, from the Inbox."""
    ids = await found(desk, "SELECT id FROM decisions WHERE state = 'open' ORDER BY id")
    return [await desk.read(f"/decisions/{card_id}") for (card_id,) in ids]


async def beside(desk: ChatDesk) -> list[tuple[str, str | None]]:
    """What the Inbox shows beside the cards of its work."""
    shown = [each["beside"] for each in (await desk.read("/decisions"))["no_rush"]]
    return [(each["state"], each["found"]) for each in shown]
