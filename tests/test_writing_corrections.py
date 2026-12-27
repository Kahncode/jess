"""What you change in drafts, offered once as a line of how you write (features §14, D145)."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.writing.corrections import Edit, learn_from_edit
from jess.db.database import Database
from jess.jobs import Work
from jess.settings import DataSettings, JessSettings
from tests.agent_run import agent_run
from tests.brain_desk import data_folder, edit, ok, text_of
from tests.conftest import ScratchDatabase, write_headers
from tests.fake_openrouter import calls
from tests.mail_sorting_desk import SortingMail, sorting_mail
from tests.writing_desk import add_part, page

LINE = "Sign off with 'Thanks', not 'Best regards'."
KIND = "writing.line"


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return data_folder(tmp_path)


@pytest.fixture
def settings(migrated_database: ScratchDatabase, data: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data)})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SortingMail]:
    async with sorting_mail(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def change(desk: SortingMail, draft: str, part_id: UUID, *changes: dict[str, Any]) -> None:
    desk.models.answers = [calls("final_result", changes=list(changes))]
    made = Edit(draft, part_id, f"Draft {draft}. Best regards, Alex", f"Draft {draft} for Contoso. Thanks, Alex")
    async with agent_run(Work(desk.database, desk.user), desk.jess.secrets, "background") as held:
        await learn_from_edit(held, made)
    assert desk.models.answers == []


async def test_the_third_draft_with_the_same_change_offers_its_line_once(desk: SortingMail, data: Path) -> None:
    part_id = await add_part(desk.jess.api, "Clients", "Formal.")
    await change(desk, "1", part_id, {"known": None, "line": LINE})
    # The same draft again, then another: two in all
    await change(desk, "1", part_id, {"known": 1, "line": "In other words"})
    await change(desk, "2", part_id, {"known": 1, "line": "In other words"})
    assert await desk.cards(KIND) == []

    await change(desk, "3", part_id, {"known": None, "line": LINE})
    (card,) = await desk.cards(KIND)
    file = data / "writing" / "How you write.md"
    edit(file, text_of(file).replace("Formal.", "Very formal."))
    body = {"version": card["version"], "answer": {"template": "confirm", "confirmed": True}}
    answered = ok(await desk.jess.write(f"/api/decisions/{card['id']}/answer", body))

    assert (await page(desk.jess.api))[1]["text"] == f"Very formal.\n{LINE}"
    ok(await desk.jess.api.post(f"/api/activity/{answered['change_set_id']}/undo", headers=write_headers()))
    # What you changed in the file by hand isn't lost with it
    assert (await page(desk.jess.api))[1]["text"] == "Very formal."


async def test_a_line_you_refused_isnt_offered_again_whatever_its_words(desk: SortingMail) -> None:
    part_id = await add_part(desk.jess.api, "Clients", "Formal.")
    for draft in ("1", "2", "3"):
        await change(desk, draft, part_id, {"known": None, "line": LINE})
    (card,) = await desk.cards(KIND)
    await desk.answer(card, confirmed=False)
    # However many were noted since
    newer = "SELECT uuidv7(), :user, :part, 'Line ' || n FROM generate_series(1, 60) n"
    into = "INSERT INTO writing_corrections (id, user_id, part_id, line)"
    await desk.run(f"{into} {newer}", user=desk.user, part=part_id)

    for draft in ("4", "5", "6"):
        # The model is told of it still, with its number
        await change(desk, draft, part_id, {"known": 1, "line": f"Thanks, in the words of {draft}"})
        assert f"1. {LINE}" in desk.models.calls[-1].content.decode()
    assert await desk.cards(KIND) == []


async def test_a_line_with_a_name_or_an_amount_is_left_out(desk: SortingMail) -> None:
    part_id = await add_part(desk.jess.api, "Clients", "Formal.")
    for draft in ("1", "2", "3"):
        lines = ("Never say €500 to them", "Write to marta@example.com first")
        await change(desk, draft, part_id, *({"known": None, "line": each} for each in lines))
    assert await desk.cards(KIND) == []
