"""What a release brings to the skills that come with Jess (tech §4.6, D173): updated, put together with yours, or waiting."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands import Actor, undo
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings
from jess.skills import written
from jess.skills.written import Content
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase
from tests.skill_desk import EXAMPLE, SkillDesk, skill, skill_desk


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data_folder(tmp_path))})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SkillDesk]:
    async with skill_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


def ships(monkeypatch: pytest.MonkeyPatch, text: str) -> None:
    monkeypatch.setattr(written, "shipped", lambda: {"minutes": Content(text, EXAMPLE)})


FIRST = skill("One.\n\nTwo.\n\nThree.\n\nFour.")
YOURS = skill("One.\n\nTwo, my way.\n\nThree.\n\nFour.\n\nAnd mine.")
# It changes the line you changed, and another
RELEASE = skill("One, better.\n\nTwo, their way.\n\nThree.\n\nFour.")


async def test_a_release_updates_one_you_left_alone(desk: SkillDesk, monkeypatch: pytest.MonkeyPatch) -> None:
    ships(monkeypatch, FIRST)
    await desk.settle()
    ships(monkeypatch, RELEASE)
    await desk.settle()
    assert desk.path().read_text(encoding="utf-8") == RELEASE
    assert await desk.drafts() == []

    # One you removed stays away
    await desk.write(None)
    ships(monkeypatch, FIRST)
    assert (await desk.settle())["minutes"].text is None
    assert not desk.path().exists()


async def test_a_release_that_changes_other_lines_than_you_is_in_use_with_yours(
    desk: SkillDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    ships(monkeypatch, FIRST)
    await desk.settle()
    await desk.write(YOURS)
    ships(monkeypatch, skill("One, better.\n\nTwo.\n\nThree.\n\nFour."))
    both = skill("One, better.\n\nTwo, my way.\n\nThree.\n\nFour.\n\nAnd mine.")
    assert (await desk.settle())["minutes"].text == both
    assert desk.path().read_text(encoding="utf-8") == both
    assert await desk.drafts() == []
    page = await desk.routines.chats.read("/library/skills/minutes")
    await desk.routines.undo({"change_set_id": page["last_change"]["change_set_id"]})
    assert (await desk.settle())["minutes"].text == YOURS


async def test_a_release_never_takes_a_line_of_yours(desk: SkillDesk, monkeypatch: pytest.MonkeyPatch) -> None:
    ships(monkeypatch, FIRST)
    await desk.settle()
    await desk.write(YOURS)
    ships(monkeypatch, RELEASE)
    await desk.settle()

    # It waits, once however often it is looked at, and says what is new and what stays
    assert (await desk.settle())["minutes"].text == YOURS
    (draft,) = await desk.drafts()
    assert draft["of_release"] is True
    assert "New in this release: One, better." in draft["different"]
    assert "Stays as you wrote it: Two, my way.; And mine." in draft["different"]

    await desk.use(draft)
    now = desk.path().read_text(encoding="utf-8")
    assert now == skill("One, better.\n\nTwo, my way.\n\nThree.\n\nFour.\n\nAnd mine.")
    await desk.settle()
    assert await desk.drafts() == []


async def test_a_draft_never_takes_a_change_by_hand_that_is_not_in_use(
    desk: SkillDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    ships(monkeypatch, FIRST)
    await desk.settle()
    await desk.write(YOURS)
    ships(monkeypatch, RELEASE)
    await desk.settle()
    (draft,) = await desk.drafts()

    desk.path().write_text("Rewritten, without a header.\n", encoding="utf-8")
    refused = await desk.use(draft, status=409)
    assert (refused["error"], "between two lines" in refused["detail"]) == ("edit_waits", True)
    assert desk.path().read_text(encoding="utf-8") == "Rewritten, without a header.\n"
    assert await desk.drafts() == [draft]


@pytest.mark.parametrize("yours", [FIRST, YOURS])
async def test_a_release_waits_for_a_change_by_hand_that_is_not_in_use(
    desk: SkillDesk, monkeypatch: pytest.MonkeyPatch, yours: str
) -> None:
    ships(monkeypatch, FIRST)
    await desk.settle()
    desk.path().write_text(yours, encoding="utf-8")
    await desk.settle()
    desk.path().write_text("Rewritten, without a header.\n", encoding="utf-8")
    ships(monkeypatch, FIRST.replace("Three.", "Three, at last."))
    assert (await desk.settle())["minutes"].text == yours
    assert desk.path().read_text(encoding="utf-8") == "Rewritten, without a header.\n"

    # Mended, it takes in the release
    desk.path().write_text(yours, encoding="utf-8")
    await desk.settle()
    assert (await desk.settle())["minutes"].text == yours.replace("Three.", "Three, at last.")


async def undo_last(desk: SkillDesk, summary: str) -> None:
    (last,) = await desk.routines.rows(f"SELECT id FROM change_sets WHERE summary LIKE '{summary}%'")  # noqa: S608
    async with desk.routines.chats.work.transaction() as session:
        await undo(session, last["id"], actor=Actor.YOU)


async def test_what_you_undo_of_a_release_stays_undone_until_a_later_one(
    desk: SkillDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    ships(monkeypatch, FIRST)
    await desk.settle()
    ships(monkeypatch, RELEASE)
    await desk.settle()
    await undo_last(desk, "Updated the skill minutes")
    assert (await desk.settle())["minutes"].text == FIRST
    assert desk.path().read_text(encoding="utf-8") == FIRST
    assert await desk.drafts() == []

    # A later release's changes come beside what you kept, and undoing that sets them aside too
    ships(monkeypatch, RELEASE.replace("Three.", "Three, at last."))
    assert (await desk.settle())["minutes"].text == FIRST.replace("Three.", "Three, at last.")
    await undo_last(desk, "Put this release_s version of the skill minutes together")
    assert (await desk.settle())["minutes"].text == FIRST


async def test_a_skill_you_undo_the_adding_of_stays_away(desk: SkillDesk, monkeypatch: pytest.MonkeyPatch) -> None:
    ships(monkeypatch, FIRST)
    await desk.settle()
    await undo_last(desk, "Added the skill minutes")
    assert (await desk.settle())["minutes"].text is None
    assert not desk.path().exists()
    assert await desk.listed() is None


async def test_dropping_a_release_s_changes_loses_none_of_a_later_one(
    desk: SkillDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    ships(monkeypatch, FIRST)
    await desk.settle()
    await desk.write(YOURS)
    ships(monkeypatch, RELEASE)
    await desk.settle()
    (old,) = await desk.drafts()

    # The next release is there, and nothing looked at the skills since
    ships(monkeypatch, skill("One, better.\n\nTwo, their way.\n\nThree, at last.\n\nFour."))
    await desk.drop(old)
    await desk.settle()
    (new,) = await desk.drafts()
    assert "Three, at last." in new["different"]

    await desk.drop(new)
    await desk.settle()
    assert await desk.drafts() == []


@pytest.mark.parametrize("now", [FIRST, None])
async def test_a_release_s_changes_go_once_there_is_nothing_of_yours_to_put_them_with(
    desk: SkillDesk, monkeypatch: pytest.MonkeyPatch, now: str | None
) -> None:
    ships(monkeypatch, FIRST)
    await desk.settle()
    await desk.write(YOURS)
    ships(monkeypatch, RELEASE)
    await desk.settle()
    assert len(await desk.drafts()) == 1

    await desk.write(now)
    assert (await desk.settle())["minutes"].text == (RELEASE if now else None)
    assert await desk.drafts() == []


async def test_a_skill_of_yours_with_the_name_of_one_of_jesss_stays(
    desk: SkillDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    await desk.write(YOURS)
    ships(monkeypatch, RELEASE)
    assert (await desk.settle())["minutes"].text == YOURS
    assert await desk.drafts() == []
