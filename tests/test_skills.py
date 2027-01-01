"""Skills (tech §4.6): their limits, how they are written, found, parked and put together with a release's."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands import Actor, undo
from jess.commands.skills.listing import skill_index
from jess.db.database import Database
from jess.library.tree import script_path, seed
from jess.settings import DataSettings, JessSettings
from jess.skills import written
from jess.skills.written import BadSkillError, Content, read_skill
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase
from tests.fake_openrouter import calls, says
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


async def index(desk: SkillDesk, after: timedelta = timedelta()) -> str:
    async with desk.routines.chats.work.transaction() as session:
        return await skill_index(session, [], datetime.now(UTC) + after) or ""


@pytest.mark.parametrize(
    ("text", "example", "why"),
    [
        ("Write them short.\n", None, "between two lines of ---"),
        (skill(description="é" * 81), None, "160 bytes at most: this is 162"),
        (skill("a" * 12_000), EXAMPLE * 4, "over the 12288"),
        (skill("Never guess.\nIMPORTANT: be short.\nYou MUST ask."), None, "this belongs in code"),
        (skill(name="notes"), None, "its folder's"),
        (skill(tools=["mail_send"]), None, "tools"),
        ("---\nname: minutes\ndescription: 2026-13-45\n---\nShort.\n", None, "`name: …` lines"),
        ("---\nname: !!timestamp x\n---\nShort.\n", None, "`name: …` lines"),
        (f"---\nname: {'[' * 3_000}\n---\nShort.\n", None, "`name: …` lines"),
        (skill(), '{"given": "x", "answer": {}}', "example"),
    ],
)
def test_a_skill_over_a_limit_is_refused_with_why(text: str, example: str | None, why: str) -> None:
    with pytest.raises(BadSkillError) as refused:
        read_skill("minutes", Content(text, example))
    assert why in str(refused.value)


def test_the_skills_that_come_with_jess_are_within_the_limits() -> None:
    for name, content in written.shipped().items():
        assert content.example
        # A script it names is one a new instance has
        assert {script_path(each) for each in read_skill(name, content).scripts} <= seed().keys()


async def test_what_you_change_by_hand_is_yours_and_in_use_once_it_can_be(desk: SkillDesk) -> None:
    made = await desk.write(skill())
    assert (desk.path().read_text(encoding="utf-8"), "minutes" in await index(desk)) == (skill(), True)

    desk.path().write_text("No header\n", encoding="utf-8")
    listed = await desk.listed()
    assert listed is not None
    assert "between two lines" in listed["problem"]
    assert (await desk.settle())["minutes"].text == skill()

    desk.path().write_text(skill("Mine."), encoding="utf-8")
    row = (await desk.settle())["minutes"]
    assert (row.text, row.problem) == (skill("Mine."), None)
    by_hand = await desk.routines.rows("SELECT DISTINCT actor::text FROM change_sets WHERE summary LIKE '%by hand%'")
    assert by_hand == [{"actor": "you"}]
    before = desk.commits()
    await desk.settle()
    assert desk.commits() == before

    # Yours isn't written over by undoing what came before it
    async with desk.routines.chats.work.transaction() as session:
        with pytest.raises(Exception, match="since"):
            await undo(session, made, actor=Actor.YOU)
    last = await desk.write(skill("Theirs."))
    async with desk.routines.chats.work.transaction() as session:
        await undo(session, last, actor=Actor.YOU)
    assert desk.path().read_text(encoding="utf-8") == skill("Mine.")


async def test_one_you_add_with_a_mistake_is_found_with_why_and_can_be_mended(desk: SkillDesk) -> None:
    desk.path().parent.mkdir(parents=True)
    desk.path().write_text("Mine, without a header.\n", encoding="utf-8")
    desk.path(file="example.json").write_text(EXAMPLE, encoding="utf-8")
    listed = await desk.listed()
    assert listed is not None
    assert "between two lines" in listed["problem"]
    assert "minutes" not in await index(desk)

    chats = desk.routines.chats
    mended = skill("Mine, without a header.")
    chats.outside.answers = [
        calls("skills_read", name="minutes"),
        calls("skills_write", name="minutes", text=mended, why="It lacked its header"),
        says("OK"),
    ]
    await chats.talk("Mend my skill")
    told = str(chats.asked(-2)["messages"][-1])
    assert "Mine, without a header." in told
    assert "between two lines" in told
    row = (await desk.settle())["minutes"]
    # Your example stays, though Jess said nothing of it
    assert (row.text, row.example, row.problem) == (mended, EXAMPLE, None)


async def test_one_nothing_used_for_90_days_is_parked_until_it_is_used(desk: SkillDesk) -> None:
    await desk.write(skill())
    assert "minutes" not in await index(desk, timedelta(days=91))
    assert "minutes" in await index(desk, timedelta(days=89))

    chats = desk.routines.chats
    chats.outside.answers = [
        calls("skills_find", words="minutes of a meeting"),
        calls("skills_read", name="minutes"),
        says("OK"),
    ]
    await chats.talk("Write my minutes")
    assert "Turning notes into minutes" in str(chats.asked(1)["messages"][-1])
    async with chats.work.transaction() as session:
        assert "minutes" in (await skill_index(session, [], datetime.now(UTC) + timedelta(days=89)) or "")

    await chats.write("PUT", "/library/skills/minutes/pinned", {"pinned": True})
    assert "minutes" in await index(desk, timedelta(days=900))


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
