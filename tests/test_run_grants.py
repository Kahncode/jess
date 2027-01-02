"""What no run may do, whatever its tools (D93, tech §1.4): only you change your settings, your rules and your events."""

import contextlib
import json
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel
from sqlalchemy import text

from jess.commands import COMMANDS, Actor, execute
from jess.commands.calendars.jess_calendar import main_calendar
from jess.commands.calendars.writes import EventWrite
from jess.commands.calendars.writing import YourCalendarError, write_events
from jess.commands.layer import NotForRunsError
from jess.commands.runs.leases import RunKind
from jess.commands.scheduling.rules import RemoveRule, list_rules
from jess.commands.secrets.client import SecretsClient
from jess.commands.settings import ChangeSettings
from jess.commands.writing.kept import read_file, write_page
from jess.commands.writing.page import WritingPage, everywhere
from jess.db.database import Database
from jess.jobs import Work
from jess.settings import JessSettings, SecretsSettings
from jess.tools.executor import call_tool
from jess.tools.grants import grants_for, offered
from jess.tools.registry import RUN_COMMANDS, TOOLS, tool
from tests.agent_run import agent_run, rows
from tests.calendar_desk import content
from tests.planning_desk import PlanningDesk, planning_desk

# Your settings, your models and spending limits, your scheduling rules, and the copy of your calendars
YOURS = (
    "settings",
    "shortcuts",
    "model_choices",
    "allowances",
    "windows",
    "time_ranges",
    "opening_hours",
    "rules",
    "rule_windows",
    "travel_rules",
    "calendars",
    "calendar_events",
    "connections",
    "mcp_servers",
    "mcp_packages",
    "mcp_apis",
    "mcp_tools",
    # What you allow, and your yeses and noes
    "trust_rules",
    "approval_grants",
    "declines",
    "mail_corrections",
    "proposal_answers",
    # How to work with you, and the soul file
    "agreement_docs",
    "agreement_revisions",
    # How you write, whose file is compared too
    "writing_pages",
    # What runs by itself, and when
    "routines",
    "made_routines",
    "routine_parts",
    # Where you are, which moves your hours, your routines and your reminders
    "trips",
    "trip_events",
    # What you allowed while you are off
    "time_off_yeses",
    # What code may reach, and the disk its files may take
    "code_hosts",
    "workspace_rooms",
)
ALL_TOOLS = frozenset().union(*(each.commands for each in TOOLS.values()))


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: uuid.UUID, tmp_path: Path
) -> AsyncIterator[PlanningDesk]:
    async with planning_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


async def yours(work: Work) -> dict[str, list[str]]:
    async with work.transaction() as session:
        page = str(await read_file(session))
        return {"writing": [page]} | {
            table: sorted((await session.execute(text(f"SELECT to_jsonb(t)::text FROM {table} t"))).scalars())  # noqa: S608
            for table in YOURS
        }


def test_every_command_a_tool_runs_is_one_runs_may_run() -> None:
    assert ALL_TOOLS <= RUN_COMMANDS <= COMMANDS.keys()


@pytest.mark.parametrize("name", sorted(COMMANDS))
async def test_with_every_tool_granted_a_run_changes_nothing_that_is_only_yours(
    database: Database, user_id: uuid.UUID, name: str
) -> None:
    work = Work(database, user_id)
    async with work.transaction() as session:
        command = await COMMANDS[name].example(session)
    before = await yours(work)

    refused = contextlib.nullcontext() if name in RUN_COMMANDS else pytest.raises(NotForRunsError)
    client = SecretsClient(SecretsSettings())
    async with agent_run(work, client) as held, held.work(RUN_COMMANDS).transaction() as session:
        with refused:
            await execute(session, command, actor=Actor.JESS)

    assert await yours(work) == before


async def test_no_run_writes_the_page_on_how_you_write_whatever_calls_it(
    database: Database, user_id: uuid.UUID
) -> None:
    work = Work(database, user_id)
    before = await yours(work)
    client, shouting = SecretsClient(SecretsSettings()), WritingPage(everywhere=everywhere("Shout."))
    async with agent_run(work, client) as held, held.work(RUN_COMMANDS).transaction() as session:
        with pytest.raises(NotForRunsError):
            await write_page(session, None, shouting, "Changed")
    assert await yours(work) == before


async def test_a_run_never_writes_in_your_own_calendar(desk: PlanningDesk) -> None:
    async with desk.work.transaction() as session:
        command = await COMMANDS["plan.write"].example(session)
    async with agent_run(desk.work, desk.client) as held, held.work(ALL_TOOLS).transaction() as session:
        calendar = await main_calendar(session, desk.desk.copy.account)
        assert calendar is not None
        writes = [EventWrite(calendar, "yours", content("Moved"), etag=None)]
        with pytest.raises(YourCalendarError):
            await write_events(session, held.client, writes, command, actor=Actor.JESS, now=desk.now)

    assert not [each for each in desk.api.google.requests if "/events" in each.url.path and each.method != "GET"]


def test_a_tool_on_a_command_that_is_yours_cannot_be_registered() -> None:
    with pytest.raises(ValueError, match=r"settings\.change"):
        tool("settings_change", "Change the settings", BaseModel, commands=(ChangeSettings,))
    assert "settings_change" not in TOOLS


@pytest.mark.parametrize(
    ("trigger", "name"),
    [
        ("background", "plan_replan"),
        ("test_fire", "blocks_move"),
        ("run", "settings_propose"),
        ("routine_part", "routines_propose"),
    ],
)
async def test_a_tool_outside_the_grant_is_neither_offered_nor_run(desk: PlanningDesk, trigger: Any, name: str) -> None:  # noqa: ANN401
    async with (
        agent_run(desk.work, desk.client) as chat,
        agent_run(desk.work, desk.client, trigger, parent=chat.id if trigger == "run" else None) as held,
    ):
        assert name not in {each.name for each in offered(held)}
        answered = await call_tool(held, name, {"planning_weeks": 3})

    assert (answered.status, answered.content["error"]) == ("refused", "not_granted")
    (call,) = await rows(desk.work, "tool_calls", held.id)
    assert (call["tool"], call["status"], call["refusal"]) == (name, "refused", "not_granted")


def test_a_model_call_has_no_tools() -> None:
    assert grants_for(RunKind.MODEL, "chat") == frozenset()


async def test_a_change_to_a_setting_or_a_rule_waits_for_your_tap(desk: PlanningDesk) -> None:
    rule = {"parameters": {"kind": "gap", "minutes": 15}, "strength": "always"}
    before = await yours(desk.work)
    async with agent_run(desk.work, desk.client) as held:
        asked = await call_tool(held, "settings_propose", {"planning_weeks": 3})
        again = await call_tool(held, "settings_propose", {"planning_weeks": 3})
        added = await call_tool(held, "rules_propose_add", rule)
    assert (asked.status, added.status) == ("done", "done"), json.dumps([asked.content, added.content])
    assert again.content == asked.content
    assert await yours(desk.work) == before

    cards = {card["id"]: card for card in await inbox(desk)}
    for each in (asked, added):
        card = cards[each.content["decision_id"]]
        body = {"version": card["version"], "answer": {"template": "approve", "approved": True}}
        answered = await desk.api.write(f"/api/decisions/{card['id']}/answer", body)
        assert answered.status_code == 200, answered.text

    settings = (await desk.api.api.get("/api/settings")).json()
    assert settings["planning_weeks"] == 3
    assert len((await yours(desk.work))["rules"]) == len(before["rules"]) + 1


async def test_a_card_about_a_setting_that_changed_since_changes_nothing(desk: PlanningDesk) -> None:
    async with agent_run(desk.work, desk.client) as held:
        asked = await call_tool(held, "settings_propose", {"planning_weeks": 3})
    await desk.run(ChangeSettings(planning_weeks=2))

    card = next(each for each in await inbox(desk) if each["id"] == asked.content["decision_id"])
    body = {"version": card["version"], "answer": {"template": "approve", "approved": True}}
    answered = await desk.api.write(f"/api/decisions/{card['id']}/answer", body)

    assert (answered.status_code, answered.json()["error"]) == (409, "changed_since_asked")
    assert (await desk.api.api.get("/api/settings")).json()["planning_weeks"] == 2


async def answer(desk: PlanningDesk, decision_id: str, *, approved: bool) -> None:
    card = next(each for each in await inbox(desk) if each["id"] == decision_id)
    body = {"version": card["version"], "answer": {"template": "approve", "approved": approved}}
    answered = await desk.api.write(f"/api/decisions/{decision_id}/answer", body)
    assert answered.status_code == 200, answered.text


async def test_a_change_you_took_back_can_be_asked_again_until_you_say_no(desk: PlanningDesk) -> None:
    rule = {"parameters": {"kind": "gap", "minutes": 15}, "strength": "always"}
    asks = {"settings_propose": {"planning_weeks": 3}, "rules_propose_add": rule}

    async with agent_run(desk.work, desk.client) as held:

        async def ask() -> list[Any]:
            return [(await call_tool(held, name, given)).content["decision_id"] for name, given in asks.items()]

        first = await ask()
        for each in first:
            await answer(desk, each, approved=True)
        assert await ask() == [None, None]  # it is so already

        await desk.run(ChangeSettings(planning_weeks=1))
        async with desk.work.transaction() as session:
            (added,) = [each.id for each in await list_rules(session) if each.parameters.kind == "gap"]
        await desk.run(RemoveRule(rule_id=added))
        second = await ask()
        assert None not in second
        assert not set(first) & set(second)
        for each in second:
            await answer(desk, each, approved=False)
        assert await ask() == [None, None]


async def inbox(desk: PlanningDesk) -> list[dict[str, Any]]:
    found = (await desk.api.api.get("/api/decisions")).json()
    return [*found["today"], *found["this_week"], *found["no_rush"]]
