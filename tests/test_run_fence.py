"""A run writes nothing once its token is void, in the database or through `secrets` (tech §1.5), and Stop voids it (D97)."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select

from jess.commands import Actor, execute
from jess.commands.items.create import CreateItem
from jess.commands.runs.events import add_event
from jess.commands.runs.leases import HeldRun, finish, renew
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.runs.starting import Restart
from jess.db.database import Database
from jess.db.fencing import RunStoppedError
from jess.db.models import Item
from jess.db.time_models import Run
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from jess.worker.wakes import claim_pass
from jess_secrets.crypto import new_key
from jess_secrets.errors import RunRevokedError
from jess_secrets.runs import RevokedRuns
from jess_secrets.vault import Vault
from shared.forward_contract import RevokeRun, RunLease
from tests.agent_run import agent_run, expire, rows
from tests.planning_desk import PlanningDesk, at, planning_desk


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: uuid.UUID, tmp_path: Path
) -> AsyncIterator[PlanningDesk]:
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def press_stop(desk: PlanningDesk, held: HeldRun) -> None:
    stopped = await desk.api.write(f"/api/runs/{held.id}/stop")
    assert (stopped.status_code, stopped.json()["status"]) == (200, "stopped"), stopped.text


async def lapse(_: PlanningDesk, held: HeldRun) -> None:
    await expire(held)


ENDS: list[Callable[[PlanningDesk, HeldRun], Awaitable[None]]] = [press_stop, lapse]


@pytest.mark.parametrize("end", ENDS)
async def test_a_run_whose_token_is_void_writes_nothing(
    desk: PlanningDesk, end: Callable[[PlanningDesk, HeldRun], Awaitable[None]]
) -> None:
    await desk.task("Outline")
    async with agent_run(desk.work, desk.client) as held:
        work = held.work(frozenset({"items.create"}))
        await end(desk, held)

        with pytest.raises(RunStoppedError):
            await call_tool(held, "items_create", {"title": "Late", "space_id": str(desk.space)})
        with pytest.raises(RunStoppedError):
            await call_tool(held, "plan_replan", {}, lambda: desk.now)
        # Also what no command writes
        with pytest.raises(RunStoppedError):
            async with work.transaction() as session:
                await add_event(session, held.id, "status", {"status": "late"})
        with pytest.raises(RunStoppedError):
            await renew(held)
        with pytest.raises(RunStoppedError):
            await finish(held, Outcome(result=RunResult.SILENT, output="Done"))

    assert [each.title for each in await desk.desk.rows(Item)] == ["Outline"]
    assert (await desk.blocks(), desk.events()) == ({}, {})
    assert [call["refusal"] for call in await rows(desk.work, "tool_calls", held.id)] == ["run_stopped"] * 2


async def test_secrets_refuses_a_calendar_write_of_a_stopped_run_by_itself(desk: PlanningDesk) -> None:
    await desk.task("Outline")
    await desk.replan()
    block, before = await desk.block("Outline"), desk.events()

    async with agent_run(desk.work, desk.client) as held:
        # `jess` still believes it runs: only `secrets` was told
        await desk.client.revoke_run(RevokeRun(run=held.id, token=held.fence.token))
        arguments = {"block_id": str(block.id), "starts_at": at(28, 9).isoformat(), "ends_at": at(28, 10).isoformat()}
        with pytest.raises(RunStoppedError):
            await call_tool(held, "blocks_move", arguments, lambda: desk.now)

    assert (desk.events(), (await desk.block("Outline")).starts_at) == (before, block.starts_at)


def test_secrets_takes_only_a_lease_that_holds_and_a_token_newer_than_the_revoked_one(tmp_path: Path) -> None:
    Vault.open(tmp_path / "vault.db", new_key())
    run, now = uuid.uuid7(), datetime.now(UTC)
    ahead = now + timedelta(hours=1)
    RevokedRuns(tmp_path / "vault.db").revoke(RevokeRun(run=run, token=2))
    RevokedRuns(tmp_path / "vault.db").revoke(RevokeRun(run=run, token=1))
    # As after a restart
    runs = RevokedRuns(tmp_path / "vault.db")

    runs.check(None)
    runs.check(RunLease(run=run, token=3, expires_at=ahead))
    runs.check(RunLease(run=uuid.uuid7(), token=1, expires_at=ahead))
    refused = [(run, 1, ahead), (run, 2, ahead), (run, 3, now - timedelta(seconds=1))]
    for run_id, token, expires_at in refused:
        with pytest.raises(RunRevokedError):
            runs.check(RunLease(run=run_id, token=token, expires_at=expires_at))


async def test_stop_waits_for_a_commit_under_way_and_stops_the_runs_it_started(desk: PlanningDesk) -> None:
    await desk.task("Outline")
    async with (
        agent_run(desk.work, desk.client) as held,
        agent_run(desk.work, desk.client, "run", parent=held.id) as child,
    ):
        async with held.work(frozenset({"items.create"})).transaction() as session:
            await execute(session, CreateItem(title="In time", space_id=desk.space), actor=Actor.JESS)
        await press_stop(desk, held)
        with pytest.raises(RunStoppedError):
            await renew(child)

    assert {each.title for each in await desk.desk.rows(Item)} == {"Outline", "In time"}
    runs = {run.id: run for run in await desk.desk.rows(Run)}
    assert {runs[each.id].status for each in (held, child)} == {"stopped"}
    # Again changes nothing, and one that isn't there is said
    await press_stop(desk, held)
    assert (await desk.api.write(f"/api/runs/{uuid.uuid7()}/stop")).status_code == 404


async def test_a_commit_and_a_stop_at_once_never_both_win(desk: PlanningDesk) -> None:
    await desk.task("Outline")
    async with agent_run(desk.work, desk.client) as held:
        created, stopped = await asyncio.gather(
            call_tool(held, "items_create", {"title": "Close call", "space_id": str(desk.space)}),
            press_stop(desk, held),
            return_exceptions=True,
        )

    assert stopped is None
    there = "Close call" in {each.title for each in await desk.desk.rows(Item)}
    # What the run was told is what happened
    assert there == (not isinstance(created, RunStoppedError))


async def test_a_run_whose_process_is_gone_is_marked_interrupted(desk: PlanningDesk, settings: JessSettings) -> None:
    async with agent_run(desk.work, desk.client) as gone, agent_run(desk.work, desk.client) as alive:
        await expire(gone)
        await claim_pass(desk.work.database, datetime.now(UTC), Restart.of(settings.worker, datetime.now(UTC)))

        async with desk.work.transaction() as session:
            query = select(Run.id, Run.status).where(Run.id.in_([gone.id, alive.id]))
            ended = dict((await session.execute(query)).tuples().all())
        assert ended == {gone.id: "interrupted", alive.id: "running"}
