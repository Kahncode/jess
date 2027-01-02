"""The morning brief and the evening wrap for a test: a week it plans, a clock of its own, and no model to answer."""

from datetime import datetime
from typing import Any

import pytest
from sqlalchemy import text

from jess.commands.items.lifecycle import Complete
from jess.commands.routines.kinds import NoSettings, PartRow, part_kind
from jess.commands.routines.shipped import ship
from jess.commands.runs.starting import Restart
from jess.commands.series import clock
from jess.settings import JessSettings, WorkerSettings
from jess.worker.main import run_worker
from jess.worker.wakes import claim_pass
from tests.conftest import ScratchDatabase, write_headers
from tests.planning_desk import PlanningDesk, at


class BriefingDesk:
    def __init__(
        self, plan: PlanningDesk, settings: JessSettings, kept: ScratchDatabase, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.plan, self.settings, self.kept = plan, settings, kept
        monkeypatch.setattr(clock, "now", lambda: plan.now)

    async def write(self, method: str, path: str, body: Any = None, status: int = 200) -> Any:  # noqa: ANN401
        done = await self.plan.api.api.request(method, f"/api{path}", headers=write_headers(), json=body)
        assert done.status_code == status, done.text
        return done.json()

    async def read(self, path: str) -> Any:  # noqa: ANN401
        answer = await self.plan.api.api.get(f"/api{path}")
        assert answer.status_code == 200, answer.text
        return answer.json()

    async def ship(self) -> dict[str, dict[str, Any]]:
        """As the worker does for an instance set up before. Those there are now."""
        async with self.plan.work.transaction() as session:
            await ship(session)
        return await self.shipped()

    async def shipped(self) -> dict[str, dict[str, Any]]:
        return {each["shipped"]: each for each in await self.read("/routines")}

    async def keep(self, *off: str) -> dict[str, Any]:
        """The card kept, but for these and the reviews, which would come beside them."""
        now = await self.shipped()
        reviews = [now[each]["id"] for each in ("weekly_review", "goals_review")]
        return await self.write("POST", "/routines/keep-shipped", {"off": [*off, *reviews]})

    async def rows(self, part: str) -> list[PartRow]:
        async with self.plan.work.transaction() as session:
            return list(await part_kind(part).rows(session, NoSettings(), self.plan.now))

    async def texts(self, part: str) -> list[str]:
        return [each.text for each in await self.rows(part)]

    async def come(self, now: datetime, up_since: datetime | None = None) -> None:
        """What is due is claimed, and the jobs run. `up_since`: Jess was down until then."""
        await self.claim(now, up_since)
        await run_worker(self.settings, wait=False, install_signal_handlers=False)

    async def claim(self, now: datetime, up_since: datetime | None = None) -> None:
        self.plan.now = now
        restart = Restart.of(WorkerSettings(model_wakes_after_start_seconds=0), up_since or at(1, 0))
        await claim_pass(self.plan.work.database, now, restart)

    async def runs(self, routine: dict[str, Any]) -> list[dict[str, Any]]:
        return await self.read(f"/routines/{routine['id']}/runs")

    async def told(self) -> list[tuple[str, str]]:
        """The notifications of the check-ins."""
        query = text("SELECT title, line FROM notifications WHERE kind = 'check_in' ORDER BY id")
        async with self.plan.work.transaction() as session:
            return [(row.title, row.line) for row in await session.execute(query)]

    async def finish(self, *titles: str) -> None:
        """Now, as the desk's clock says: a change set takes the database's."""
        for each in titles:
            await self.plan.run(Complete(item_id=self.plan.ids[each]))
        with self.kept.owner_connection() as connection:
            query = "UPDATE change_sets SET created_at = %s WHERE command = %s"
            connection.execute(query, (self.plan.now, Complete.command))


def part(run: dict[str, Any], name: str) -> dict[str, Any]:
    return next(each for each in run["parts"] if each["name"] == name)
