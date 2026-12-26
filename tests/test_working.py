"""How to work with you (features §6, §16b): what is saved, what every run reads, and a strict line made a rule (D106)."""

from collections.abc import AsyncIterator
from datetime import time
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from httpx2 import AsyncClient, Response
from sqlalchemy import delete

from jess.commands.agreement.strict import offer
from jess.commands.items.common import Mode
from jess.commands.layer import Actor, ChangeSetRow, recording
from jess.commands.scheduling.kinds import NoGoRule
from jess.commands.scheduling.rules import NewRule
from jess.commands.scheduling.scope import Scope
from jess.db.agreement_models import WORKING_CAP
from jess.db.database import Database
from jess.db.model_models import ModelChoice
from jess.settings import JessSettings
from tests.capture_desk import Capturing, capture_desk
from tests.conftest import write_headers
from tests.fake_openrouter import Reply, calls
from tests.planning_desk import at, planning_desk
from tests.sorting_desk import add, asked, inbox, there, write
from tests.sorting_model import found, thing

WORKING = "/api/agreement/working"
NO_CALLS = "No calls before 10:00."


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Capturing]:
    async with capture_desk(settings, database, user_id, tmp_path, monkeypatch) as capturing:
        yield capturing


async def put(api: AsyncClient, together: str, judging: str, base: str | None, space: str | None = None) -> Response:
    body = {"together": together, "judging": judging, "base_revision_id": base, "space_id": space}
    return await api.put(WORKING, json=body, headers=write_headers())


async def save(desk: Capturing, judging: str, *answers: Reply | int, space: str | None = None) -> None:
    """Saved over what is there, then all it starts is done."""
    desk.desk.outside.answers = list(answers)
    view = (await desk.api.get(WORKING)).json()
    page = next((each for each in view["spaces"] if each["space_id"] == space), None) if space else view["yours"]
    saved = await put(desk.api, "", judging, page and page["revision_id"], space)
    assert saved.status_code == 200, saved.text
    await desk.work()


def strict(kind: str, line: int = 1, mode: str | None = None, **parameters: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"line": line, "rule": {"kind": kind, **parameters}, "mode": mode}


def reads(*lines: dict[str, Any]) -> Reply:
    return calls("final_result", strict=list(lines))


BEFORE_TEN = reads(strict("no_go", mode="call", starts="00:00", ends="10:00"))


async def answer(desk: Capturing, option: str) -> None:
    (card,) = await inbox(desk)
    body = {"version": card["version"], "answer": {"template": "choose", "option": option}}
    await write(desk, "POST", f"/decisions/{card['id']}/answer", body)


async def rules(desk: Capturing) -> list[dict[str, Any]]:
    return (await desk.api.get("/api/rules")).json()


async def test_a_save_over_the_cap_of_both_texts_is_refused_and_changes_nothing(api: AsyncClient) -> None:
    half = "é" * (WORKING_CAP // 2)
    base = (await put(api, half, half, None)).json()["value"]["yours"]["revision_id"]

    refused = await put(api, half, f"{half}é", base)

    said = refused.json()
    assert (refused.status_code, said["error"], said["length"]) == (422, "too_long", WORKING_CAP + 1)
    assert (await api.get(WORKING)).json()["yours"] == {"together": half, "judging": half, "revision_id": base}


async def test_a_save_from_an_older_revision_is_refused_with_both(api: AsyncClient) -> None:
    await put(api, "Ask me less.", "", None)
    refused = await put(api, "Ask me more.", "", str(uuid4()))
    said = refused.json()
    assert (refused.status_code, said["yours"]["together"], said["current"]["together"]) == (
        409,
        "Ask me more.",
        "Ask me less.",
    )


async def test_what_sorts_and_splits_reads_yours_then_that_of_its_space(desk: Capturing) -> None:
    await save(desk, "Promises come first.", reads())
    await save(desk, "Clients come before that.", reads(), space=desk.space)

    await add(desk, "Buy paint", found(thing("Buy paint")))
    sorting = asked(desk)
    item = await there(desk, "Prepare the workshop")
    steps = [{"title": each, "estimate_min": 60} for each in ("Write the outline", "Make the slides")]
    desk.desk.outside.answers = [calls("final_result", steps=steps)]
    assert (await desk.api.post(f"/api/items/{item}/split", headers=write_headers())).is_success
    await desk.work()

    for told in (sorting, asked(desk)):
        assert 0 < told.index("Promises come first.") < told.index("Clients come before that.")


@pytest.mark.parametrize("option", ["ask_first", "when_possible", "keep"])
async def test_a_strict_line_is_one_card_and_only_your_yes_makes_its_rule(desk: Capturing, option: str) -> None:
    before = await rules(desk)
    await save(desk, "Goals come first.", reads())
    await save(desk, f"Goals come first.\n{NO_CALLS}", BEFORE_TEN)

    assert "Goals come first" not in asked(desk)
    (card,) = await inbox(desk)
    assert card["payload"]["title"] == 'Make "No calls before 10:00" a schedule rule?'
    assert card["beside"]["parameters"] == {"kind": "no_go", "days": None, "starts": "00:00:00", "ends": "10:00:00"}
    assert await rules(desk) == before

    await answer(desk, option)

    made = [each for each in await rules(desk) if each not in before]
    expected = [] if option == "keep" else [("no_go", "call", option)]
    assert [(each["parameters"]["kind"], each["applies_to"]["mode"], each["strength"]) for each in made] == expected

    # The line goes, then comes back: the rule stays, and nothing is asked or read again
    number = len(desk.desk.outside.calls)
    await save(desk, "Goals come first.")
    await save(desk, f"{NO_CALLS}\nGoals come first.")
    assert [each for each in await rules(desk) if each not in before] == made
    assert (await inbox(desk), len(desk.desk.outside.calls)) == ([], number)


async def test_a_line_that_changes_closes_its_card_and_is_offered_again(desk: Capturing) -> None:
    await save(desk, NO_CALLS, BEFORE_TEN)
    later = reads(strict("no_go", mode="call", starts="00:00", ends="11:00"))
    await save(desk, "No calls before 11:00.", later)

    (card,) = await inbox(desk)
    assert card["beside"]["parameters"]["ends"] == "11:00:00"


async def test_a_rule_there_is_only_one_of_takes_the_place_of_the_one_there(desk: Capturing) -> None:
    await write(desk, "POST", "/rules", {"parameters": {"kind": "gap", "minutes": 5}})
    await save(desk, "Always 15 minutes after a meeting.", reads(strict("gap", minutes=15)))
    (card,) = await inbox(desk)
    assert card["beside"]["instead_of"] == {"kind": "gap", "minutes": 5}

    await answer(desk, "ask_first")

    gaps = [each for each in await rules(desk) if each["parameters"]["kind"] == "gap"]
    assert [(each["parameters"]["minutes"], each["strength"]) for each in gaps] == [(15, "ask_first")]


async def test_a_line_of_a_space_is_a_rule_of_that_space_alone(desk: Capturing) -> None:
    lines = "No calls before 10:00.\nNothing here on Fridays."
    fridays = strict("hours", 2, days=[0, 1, 2, 3, 5, 6])
    call = strict("no_go", mode="call", starts="00:00", ends="10:00")
    await save(desk, lines, reads(call, fridays), space=desk.space)

    # One on calls would reach the calls of every space
    (card,) = await inbox(desk)
    assert (card["beside"]["applies_to"]["space_id"], card["beside"]["applies_to"]["name"]) == (desk.space, "Work")

    await write(desk, "POST", "/spaces", {"name": "Home"})
    await write(desk, "DELETE", f"/spaces/{desk.space}")
    assert (await inbox(desk), (await desk.api.get(WORKING)).json()["spaces"]) == ([], [])


async def test_with_no_model_it_is_saved_and_nothing_is_read(desk: Capturing) -> None:
    row = ChangeSetRow(actor=Actor.YOU, summary="Picked no model")
    async with desk.desk.database.transaction(user_id=desk.desk.user) as session, recording(session, row):
        await session.execute(delete(ModelChoice))

    await save(desk, NO_CALLS)

    assert (await desk.api.get(WORKING)).json()["yours"]["judging"] == NO_CALLS
    assert (desk.desk.outside.calls, await inbox(desk)) == ([], [])
    assert (await desk.run("SELECT count(*) FROM procrastinate_jobs WHERE status = 'failed'")).scalar_one() == 0


async def test_the_plan_follows_the_rule_you_said_yes_to(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path
) -> None:
    async with planning_desk(settings, database, user_id, tmp_path) as planning:
        planning.now = at(24, 8)
        await planning.task("Call the plumber", 30, mode="call")
        await planning.replan()
        assert (await planning.blocks())["Call the plumber"][0] < at(24, 10)

        rule = NewRule(parameters=NoGoRule(starts=time(0), ends=time(10)), applies_to=Scope(mode=Mode.CALL))
        async with planning.work.transaction() as session:
            await offer(session, None, NO_CALLS, rule)
        inbox = (await planning.api.api.get("/api/decisions")).json()
        (card,) = [each for each in inbox["no_rush"] if each["kind"] == "agreement.rule"]
        assert (await planning.answer(card, "ask_first")).status_code == 200
        await planning.replan()

        starts_at = (await planning.blocks())["Call the plumber"][0]
        assert starts_at.astimezone(at(24, 8).tzinfo).time() >= time(10)
