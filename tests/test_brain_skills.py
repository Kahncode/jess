"""A skill's page in the Brain (features §17): your own change to it, what you decide of it, and a change that waits."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor, execute, undo
from jess.commands.library.decided import LockedError
from jess.commands.library.drafts import DraftKind, KeepDraft
from jess.commands.skills import deciding
from jess.commands.skills.listing import list_skills
from jess.commands.skills.recorded import settle
from jess.db.database import Database
from jess.library.plain import has_code
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase
from tests.items import space
from tests.skill_desk import SkillDesk, skill, skill_desk
from tests.test_skill_releases import ships

PAGE = "/library/skills/minutes"
SAID = {"why": "You asked", "different": "Shorter", "before": "Ten lines", "after": "Two lines"}


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data_folder(tmp_path))})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SkillDesk]:
    async with skill_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def _page(desk: SkillDesk) -> dict[str, Any]:
    return await desk.routines.chats.read(PAGE)


async def _save(desk: SkillDesk, body: str, version: str, status: int = 200) -> dict[str, Any]:
    said = {"description": "Turning notes into minutes", "body": body, "version": version}
    return await desk.routines.chats.write("PUT", PAGE, said, status=status)


async def _draft(desk: SkillDesk, text: str, **said: str) -> None:
    wanted = {"kind": DraftKind.SKILL, "files": {"prose/minutes/SKILL.md": text}} | SAID | said
    async with desk.routines.chats.work.transaction() as session:
        await execute(session, KeepDraft.model_validate(wanted), actor=Actor.JESS)


async def test_your_change_is_used_at_once_or_kept_with_why_and_undone(desk: SkillDesk) -> None:
    await desk.write(skill(scripts=["read_table"]))
    page = await _page(desk)
    assert (page["text"]["body"].strip(), page["example"]["answers"][0]["must_be"]) == (
        "Start with what was decided.",
        1,
    )

    used = (await _save(desk, "Two lines.", page["version"]))["value"]
    assert (used["text"]["body"].strip(), used["scripts"], used["edit"]) == ("Two lines.", ["read_table"], None)
    await _save(desk, "Mine.", page["version"], status=409)

    kept = await _save(desk, "Never guess.\nNever ask.\nNever wait.", used["version"])
    assert kept["value"]["text"]["body"].strip() == "Two lines."
    assert "belongs in code" in kept["value"]["edit"]["problem"]
    assert "Never wait." in desk.path().read_text(encoding="utf-8")

    # Limiting it to a space would write over what is kept
    async with desk.routines.chats.work.transaction() as session:
        home = await space(session, "Home")
    refused = await desk.routines.chats.write("PUT", f"{PAGE}/space", {"space_id": str(home)}, status=409)
    assert refused["error"] == "edit_waits"
    assert (await _page(desk))["edit"] == kept["value"]["edit"]
    assert "Never wait." in desk.path().read_text(encoding="utf-8")

    async with desk.routines.chats.work.transaction() as session:
        await undo(session, UUID(kept["change_set_id"]), actor=Actor.YOU)
    undone = await _page(desk)
    assert (undone["edit"], undone["text"]["body"].strip()) == (None, "Two lines.")

    back = await desk.routines.chats.write("POST", f"{PAGE}/go-back", {"id": page["versions"][0]["id"]})
    assert back["value"]["text"]["body"].strip() == "Start with what was decided."


async def test_a_locked_skill_is_changed_by_neither_jess_nor_a_release(
    desk: SkillDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    ships(monkeypatch, skill())
    await desk.settle()
    await desk.routines.chats.write("PUT", f"{PAGE}/locked", {"locked": True})
    ships(monkeypatch, skill("Of the release."))
    with pytest.raises(LockedError):
        await desk.write(skill("Of Jess."))
    with pytest.raises(LockedError):
        await _draft(desk, skill("A draft."))
    assert (await _page(desk))["text"]["body"].strip() == "Start with what was decided."
    await desk.routines.chats.write("PUT", f"{PAGE}/locked", {"locked": False})
    assert (await _page(desk))["text"]["body"].strip() == "Of the release."


async def test_a_parked_skill_comes_back_and_a_space_is_written_in_its_text(
    desk: SkillDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    await desk.write(skill())
    async with desk.routines.chats.work.transaction() as session:
        home = await space(session, "Home")
    limited = await desk.routines.chats.write("PUT", f"{PAGE}/space", {"space_id": str(home)})
    assert limited["value"]["space_id"] == str(home)
    assert "space: Home" in desk.path().read_text(encoding="utf-8")
    everywhere = await desk.routines.chats.write("PUT", f"{PAGE}/space", {"space_id": None})
    assert (everywhere["value"]["space_id"], everywhere["value"]["example"] is None) == (None, False)

    async def parked(after: timedelta) -> bool:
        async with desk.routines.chats.work.transaction() as session:
            found = await list_skills(session, await settle(session), None, datetime.now(UTC) + after)
        return next(each.parked for each in found if each.name == "minutes")

    async def later(_: AsyncSession) -> datetime:
        return datetime.now(UTC) + timedelta(days=91)

    assert await parked(timedelta(days=91))
    monkeypatch.setattr(deciding, "database_now", later)
    await desk.routines.chats.write("POST", f"{PAGE}/bring-back")
    assert not await parked(timedelta(days=180))


async def test_a_change_that_waits_shows_what_differs_in_words_and_is_edited_before_it_is_used(desk: SkillDesk) -> None:
    await desk.write(skill("Give one price.\n\nBe kind."))
    await _draft(desk, skill("Give one price with tax.\n\nBe kind.\n\n```python\nprint(price)\n```"))
    (draft,) = await desk.drafts()
    shown = await desk.routines.chats.read(f"/library/drafts/{draft['id']}/skill")
    (line,) = shown["lines"]
    assert "".join(each["text"] for each in line if each["how"] != "gone") == "Give one price with tax."
    assert [each["how"] for each in line] == ["same", "gone", "new"]

    text = {"description": "Minutes", "body": "Give two prices."}
    await desk.routines.chats.write("POST", f"/library/drafts/{draft['id']}/use", {"text": text})
    assert (await _page(desk))["text"] == {"description": "Minutes", "body": "Give two prices.\n"}
    assert await desk.drafts() == []


@pytest.mark.parametrize(
    "said",
    [
        "I would call `read_invoice` first",
        "```\nx\n```",
        "def run(given):",
        "from library.shared import amounts",
        "It uses read_invoice(pdf)",
        "total == 3",
        "Changes library/scripts/total.py",
        "if x:\n    y();",
        "print(total)",
        "if invoice.days_left <= 7:",
        "if invoice.paid:",
        'for pdf in attachments(message, kind="pdf"):',
        "for pdf in found:",
        "total = amount * 2",
        "return total",
    ],
)
async def test_no_card_about_a_change_shows_code(said: str) -> None:
    for name in SAID:
        with pytest.raises(ValidationError):
            KeepDraft.model_validate(
                {"kind": DraftKind.SCRIPT, "files": {"library/scripts/a.py": None}} | SAID | {name: said}
            )


@pytest.mark.parametrize(
    "said",
    [
        "I tell you two weeks before (not one)",
        "Northwind, €480, due 28/12",
        "Total = €480; tax: 20%",
        "Marta's e-mail",
        "The invoice(s) of each child(ren)",
        "If the client asks twice:",
        "For each invoice in the folder:",
        "for each invoice in the folder:",
        "Return the parcel, or call +44(0)20 7946 0000",
    ],
)
def test_plain_words_are_not_taken_for_code(said: str) -> None:
    assert not has_code(said)


async def test_the_card_of_a_releases_changes_leaves_its_code_out(
    desk: SkillDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = "Start with what was decided.\n\nBe short.\n\nEnd."
    ships(monkeypatch, skill(first))
    await desk.settle()
    await desk.write(skill(first.replace("Be short.", "Be long.")))
    released = first.replace("Be short.", "Be brief.")
    ships(monkeypatch, skill(f"{released}\n\nCheck the contrast.\n\n```css\n:root {{ --ink: #000; }}\n```"))
    # The release is taken in when the skills are read
    await desk.settle()
    (draft,) = await desk.drafts()
    assert not any(has_code(draft[name]) for name in SAID)
    shown = await desk.routines.chats.read(f"/library/drafts/{draft['id']}/skill")
    assert (draft["names"], draft["of_release"], shown["stays"]) == (
        ["minutes"],
        True,
        [{"text": "Be long.", "wanted": "Be brief."}],
    )
    assert [each["text"] for line in shown["lines"] for each in line] == ["Check the contrast."]
