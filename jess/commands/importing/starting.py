"""Starting to go through an import, pausing it, going on with it, and stopping it for good (features §4b)."""

from typing import Literal, Self
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.views import DecisionState
from jess.commands.importing import in_chat
from jess.commands.importing.looking import to_group
from jess.commands.importing.moving import AT_WORK, MATTER, held, note, parts_of, queue_next
from jess.commands.imports.views import DumpDeletedError, DumpMissingError, dump_state, get_import
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.runs.stopping import stop_run
from jess.commands.secrets.client import SecretsClient
from jess.db.import_models import ImportRow
from jess.db.import_part_models import ImportPart
from jess.db.models import Decision

type GoingTo = Literal["start", "pause", "go_on", "stop"]
type Started = Literal["started", "under_way", "nothing_new"]


class ImportNotReadyError(CommandError):
    code = "not_ready"

    def __init__(self) -> None:
        super().__init__("I haven't read what you added yet")


class NotGoingError(CommandError):
    code = "not_going"

    def __init__(self) -> None:
        super().__init__("Nothing goes through this import now")


async def start(session: AsyncSession, client: SecretsClient, import_id: UUID) -> Started:
    """Start going through it, or go on with one that is paused. Another of the same source ends: this one is newer."""
    row = await held(session, import_id)
    if row.state != "ready":
        raise ImportNotReadyError
    if (dump := await dump_state(row)) != "there":
        raise DumpDeletedError if dump == "deleted" else DumpMissingError
    if row.going in {*AT_WORK, "done"}:
        return "under_way" if row.going != "done" else "nothing_new"
    if row.going == "stopped":
        raise NotGoingError
    if row.going is None:
        if not await to_group(session, import_id):
            await note(session, import_id, going="done")
            return "nothing_new"
        same = func.lower(ImportRow.source) == func.lower(row.source)
        older = select(ImportRow.id).where(same, ImportRow.id != import_id, ImportRow.going.in_((*AT_WORK, "paused")))
        for each in (await session.execute(older)).scalars().all():
            await stop_import(session, client, each)
    grouped = bool(await parts_of(session, import_id))
    # At once, whatever was still to wait after a failure
    fresh = {"stuck": None, "stuck_why": None, "go_tries": 0, "next_try_at": None}
    await note(session, import_id, going="parts" if grouped else "grouping", **fresh)
    again = update(ImportPart).where(ImportPart.import_id == import_id, ImportPart.failure.is_not(None))
    await session.execute(again.values(tries=0, next_try_at=None))
    await queue_next(session, import_id)
    return "started"


async def pause(session: AsyncSession, import_id: UUID) -> None:
    """What is at work ends, and nothing starts after it."""
    row = await held(session, import_id)
    if row.going not in {*AT_WORK, "paused"}:
        raise NotGoingError
    await note(session, import_id, going="paused")


async def stop_import(session: AsyncSession, client: SecretsClient, import_id: UUID) -> None:
    """For good: its run is cut and its cards close. What you kept of it stays."""
    row = await held(session, import_id)
    if row.going not in {*AT_WORK, "paused"}:
        raise NotGoingError
    parts = await parts_of(session, import_id)
    for run_id in {row.go_run_id, *(each.run_id for each in parts)} - {None}:
        assert run_id is not None  # noqa: S101 - for the type
        await stop_run(session, client, run_id)
        await in_chat.end(session, run_id)
    await execute(session, StopImport(import_id=import_id), actor=Actor.JESS)


async def go_as_asked(session: AsyncSession, client: SecretsClient, import_id: UUID, do: GoingTo) -> None:
    from jess.commands.from_apps.starting import read_as_asked  # noqa: PLC0415 - it uses the imports

    if await read_as_asked(session, client, import_id, do):
        return
    if do == "stop":
        await stop_import(session, client, import_id)
    elif do == "pause":
        await pause(session, import_id)
    else:
        await start(session, client, import_id)


class StopImport(Command[None]):
    """The import ends where it is, and what waits for an answer about it closes."""

    command = "imports.stop"
    final = True
    import_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await get_import(session, self.import_id, lock=True)
        matters = [f"{MATTER}{each.id}" for each in await parts_of(session, row.id)]
        open_cards = select(Decision).where(Decision.matter_key.in_(matters), Decision.state == DecisionState.OPEN)
        for card in (await session.execute(open_cards.with_for_update())).scalars().all():
            await close(session, card, DecisionState.DISMISSED, None)
        waiting = update(ImportPart).where(ImportPart.import_id == row.id, ImportPart.state == "preparing")
        await session.execute(waiting.values(state="waiting", run_id=None))
        await note(session, row.id, going="stopped", go_run_id=None, stuck=None, stuck_why=None)
        return Done(f"Stopped going through what came from {row.source}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.importing.examples import example_asked  # noqa: PLC0415 - examples use the commands

        return cls(import_id=(await example_asked(session)).import_id)
