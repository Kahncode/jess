"""What Jess can do alone (features §9): the list, your rules, their ceilings, and what goes with an account or a space."""

from pathlib import Path
from uuid import UUID

import pytest
from httpx2 import AsyncClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from jess.commands import Actor, execute
from jess.commands.spaces import CreateSpace, RemoveSpace
from jess.db.database import Database
from jess.jobs import Work
from tests.conftest import write_headers
from tests.effect_desk import EffectDesk, RenameThing, effect_desk


@pytest.fixture
async def desk(database: Database, user_id: UUID, tmp_path: Path) -> EffectDesk:
    return await effect_desk(Work(database, user_id), tmp_path)


async def test_the_actions_are_listed_with_your_rules_which_you_change_and_remove(
    api: AsyncClient, desk: EffectDesk
) -> None:
    async def rules() -> list[dict[str, str]]:
        (own,) = [each for each in (await api.get("/api/trust")).json() if each["connection"] == "jess"]
        return next(each for each in own["actions"] if each["action"] == "tests.move")["rules"]

    body = {
        "connection": "jess",
        "action": "tests.move",
        "space_id": str(desk.space_id),
        "recipient": "Marta@example.com",
    }
    for level in ("silent", "tell"):
        saved = await api.put("/api/trust/rules", json=body | {"level": level}, headers=write_headers())
        assert saved.status_code == 200, saved.text

    (rule,) = await rules()
    assert (rule["recipient"], rule["level"]) == ("marta@example.com", "tell")
    await api.delete(f"/api/trust/rules/{rule['id']}", headers=write_headers())
    assert await rules() == []


@pytest.mark.parametrize(
    ("action", "level", "status"),
    [
        ("tests.pay", "ask", 200),
        ("tests.pay", "tell", 409),
        ("tests.delete", "tell", 200),
        ("tests.delete", "silent", 409),
        ("tests.unknown", "tell", 404),
    ],
)
async def test_no_rule_goes_beyond_its_ceiling(
    api: AsyncClient, desk: EffectDesk, action: str, level: str, status: int
) -> None:
    body = {"connection": "jess", "action": action, "space_id": str(desk.space_id), "level": level}

    assert (await api.put("/api/trust/rules", json=body, headers=write_headers())).status_code == status


@pytest.mark.parametrize(("ceiling", "level"), [("ask", "tell"), ("ask", "silent"), ("tell", "silent")])
async def test_the_database_holds_the_ceilings(desk: EffectDesk, ceiling: str, level: str) -> None:
    rule = f"uuidv7(), jess_user_id(), 'jess', 'tests.pay', '{desk.space_id}', '{level}', '{ceiling}'"
    columns = "id, user_id, connection, action, space_id, level, ceiling"

    with pytest.raises(IntegrityError, match="ck_trust_rules_ceiling"):
        await desk.write(f"INSERT INTO trust_rules ({columns}) VALUES ({rule})")  # noqa: S608 - the test's own


async def test_what_you_allowed_in_a_space_goes_with_it(api: AsyncClient, desk: EffectDesk) -> None:
    body = {"connection": "jess", "action": "tests.move", "space_id": str(desk.space_id), "level": "tell"}
    await api.put("/api/trust/rules", json=body, headers=write_headers())
    await desk.asked(desk.move(RenameThing))

    async with desk.work.transaction() as session:
        await execute(session, CreateSpace(name="Home"), actor=Actor.YOU)
        await execute(session, RemoveSpace(space_id=desk.space_id), actor=Actor.YOU)
        assert (await session.execute(text("SELECT count(*) FROM trust_rules"))).scalar_one() == 0
        assert (await session.execute(text("SELECT count(*) FROM declines"))).scalar_one() == 0
    # What it asked there can't be answered any more, and is asked again elsewhere
    assert await desk.open_cards() == []


async def test_activity_says_why_each_was_allowed(api: AsyncClient, desk: EffectDesk) -> None:
    body = {"connection": "jess", "action": "tests.move", "space_id": str(desk.space_id), "level": "silent"}
    rule = (await api.put("/api/trust/rules", json=body, headers=write_headers())).json()["value"]
    async with desk.run() as held:
        await desk.want(held, desk.move())

    entry = (await api.get("/api/activity")).json()["entries"][0]

    said = {key: entry["effect"][key] for key in ("title", "state", "allowed_by", "rule_id", "level")}
    assert said == {
        "title": "Move dentist to Thursday",
        "state": "done",
        "allowed_by": "rule",
        "rule_id": rule["id"],
        "level": "silent",
    }
    assert entry["undo"] == "not_undoable"
    why = {key: entry["why"][key] for key in ("by", "does", "space", "rule_id")}
    assert why == {"by": "rule", "does": "move things", "space": "Work", "rule_id": rule["id"]}

    # Once you take the rule back, nothing is left to link to, and the same asks
    await api.delete(f"/api/trust/rules/{rule['id']}", headers=write_headers())
    entries = (await api.get("/api/activity", params={"actor": "jess"})).json()["entries"]
    assert (entries[0]["why"]["by"], entries[0]["why"]["rule_id"]) == ("rule", None)
    assert (await desk.asked(desk.move(thing="lunch"))).payload.title == "Move lunch to Thursday"


async def test_activity_says_you_asked_or_said_yes(api: AsyncClient, desk: EffectDesk) -> None:
    async def newest() -> dict[str, str | None]:
        return (await api.get("/api/activity", params={"actor": "jess"})).json()["entries"][0]["why"]

    async with desk.run("chat") as held:
        await desk.want(held, desk.move())
    asked = await newest()
    assert (asked["by"], asked["chat_id"] is not None) == ("message", True)

    await desk.answer(await desk.asked(desk.move(thing="lunch")))
    await desk.carry_out()
    approved = await newest()
    assert (approved["by"], approved["at"] is not None) == ("approval", True)
