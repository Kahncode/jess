"""Someone else's words in the goals review (tech §1.3): what it suggests is named after an item, so it may hold them."""

from datetime import UTC, date, datetime
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.items.common import Preset
from jess.commands.items.links import Link, LinkKind
from jess.commands.reviews.kinds import ReviewKind
from jess.db.database import Database
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.agent_run import agent_run
from tests.planning_desk import planning_desk
from tests.review_desk import ReviewDesk


async def test_someone_elses_project_suggested_is_marked_and_taints_the_chat(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with planning_desk(settings, database, user_id, tmp_path) as plan:
        desk = await ReviewDesk.set_up(plan, monkeypatch, ReviewKind.GOALS)
        year = {"time_box_start": date(2027, 1, 1), "time_box_end": date(2027, 12, 31)}
        house = await plan.task("A better house", None, preset=Preset.GOAL, **year)
        await desk.comes(datetime(2027, 3, 29, 7, tzinfo=UTC))
        # It came since the review opened, so the rows of its parts don't have it
        roof = await plan.task("The roof", None, preset=Preset.PROJECT, tainted=True)
        await plan.run(Link(kind=LinkKind.SERVES, from_item_id=roof, to_item_id=house))

        async with agent_run(plan.work, plan.client) as run:
            opened = await call_tool(run, "goals_review_open", {})
            (kept,) = await desk.rows("SELECT tainted FROM runs WHERE id = :id", id=run.id)
        assert opened.status == "done", opened.content
        (suggested,) = opened.content["review"]["next_quarter"]["suggestions"]
        assert suggested["source_id"] == str(roof)
        assert suggested["title"] != "Finish The roof"
        assert kept["tainted"]
