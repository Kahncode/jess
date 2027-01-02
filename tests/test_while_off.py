"""Quiet while off, and the briefing on the return (features §7b, tech §3.11). What may reach you: test_notification_gate.py."""

from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import pytest

from jess.commands import Actor, execute
from jess.commands.decisions.examples import register_examples
from jess.commands.decisions.kinds import register_kind
from jess.commands.decisions.raising import RaiseDecision, approval
from jess.commands.decisions.templates import ChoosePayload, Option
from jess.commands.items.lifecycle import Drop
from jess.commands.routines.returning import returns
from jess.commands.routines.schedule import NamedHours, YourHours
from jess.commands.spaces import CreateSpace, RenameSpace
from jess.commands.time_off import sending
from jess.commands.time_off.adding import RecordTimeOff
from jess.commands.time_off.away import Away
from jess.commands.time_off.off import Off, OffTimes, WhyOff
from jess.db.database import Database
from jess.db.models import Decision, Item
from jess.jobs import Work
from jess.settings import JessSettings
from tests.briefing_desk import BriefingDesk, part
from tests.conftest import ScratchDatabase
from tests.effect_desk import effect_desk
from tests.fake_calendar import ME
from tests.planning_desk import at, planning_desk
from tests.test_routine_schedule import FIRST, ROME, WORK, hours
from tests.test_routine_schedule import at as january

OFFICE, HOME = uuid7(), uuid7()
EVERY_DAY = NamedHours(hours(*((day, "10:00", "20:00") for day in range(7))), ROME, work=False)


@pytest.mark.parametrize(
    ("off", "expected"),
    [
        # Off work until Saturday: what waited there is for Monday, not for Saturday's brief
        ([(OFFICE, january(6, 0), january(9, 0))], [(january(11, 9), {OFFICE})]),
        ([(HOME, january(6, 0), january(9, 0))], [(january(9, 10), {HOME})]),
        # It ends in the day, and the next morning is the first
        ([(OFFICE, january(5, 0), january(6, 13))], [(january(7, 9), {OFFICE})]),
        # Two that end before the same morning are one return
        (
            [(OFFICE, january(5, 0), january(7, 0)), (HOME, january(6, 0), january(7, 0))],
            [(january(7, 9), {OFFICE, HOME})],
        ),
        # Another follows at once: you aren't back
        ([(OFFICE, january(5, 0), january(6, 0)), (OFFICE, january(6, 0), january(7, 0))], [(january(7, 9), {OFFICE})]),
    ],
)
def test_you_are_back_on_the_first_morning_of_what_was_off(
    off: list[tuple[UUID, datetime, datetime]], expected: list[tuple[datetime, set[UUID]]]
) -> None:
    times = tuple(
        Off(space_id=each, space="", why=WhyOff.TIME_OFF, title="", starts_at=first, ends_at=last)
        for each, first, last in off
    )
    away = Away(OffTimes(times, frozenset({OFFICE, HOME})), work=frozenset({OFFICE}))
    found = returns(YourHours(ROME, (WORK, EVERY_DAY)), FIRST, away, january(4, 12))
    assert [(each.at, set(each.spaces)) for each in found] == expected
    assert all(not away.is_off(each.at, each.spaces) for each in found)


@pytest.fixture
async def desk(  # noqa: PLR0913, PLR0917 - what a desk is made of
    settings: JessSettings,
    database: Database,
    migrated_database: ScratchDatabase,
    user_id: UUID,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[BriefingDesk]:
    """The account is the one of Work; the other space is Personal."""
    async with planning_desk(settings, database, user_id, tmp_path) as plan:
        desk = BriefingDesk(plan, settings, migrated_database, monkeypatch)
        await plan.run(RenameSpace(space_id=plan.api.space, name="Work"))
        ships = await desk.ship()
        await desk.keep(ships["wrap"]["id"])
        yield desk


async def personal(desk: BriefingDesk) -> UUID:
    return (await desk.plan.run(CreateSpace(name="Personal"))).id


async def take_off(desk: BriefingDesk, first: datetime, last: datetime, *also: UUID) -> None:
    """An out-of-office of Work's account, which makes you off in those spaces too."""
    desk.plan.busy("Away", first, last, eventType="outOfOffice")
    await desk.plan.poll()
    for space_id in also:
        said = {"effect_id": uuid7(), "calendar_id": ME, "event_id": "Away", "space_id": space_id, "summary": "Off"}
        await desk.plan.run(RecordTimeOff.model_validate(said | {"starts_at": first, "ends_at": last}))


async def came(desk: BriefingDesk, shipped: str) -> list[dict[str, Any]]:
    return await desk.runs((await desk.shipped())[shipped])


def texts(run: dict[str, Any], name: str) -> list[str]:
    return [each["text"] for each in part(run, name)["rows"]]


@pytest.mark.parametrize("everywhere", [False, True])
async def test_the_brief_leaves_out_what_is_off_and_does_not_come_when_everything_is(
    desk: BriefingDesk,
    everywhere: bool,  # noqa: FBT001
) -> None:
    mine = await personal(desk)
    await desk.plan.task("Quote", priority="urgent")
    await desk.plan.task("Shelves", space_id=mine, priority="high")
    await take_off(desk, at(25, 0), at(28, 0), *([mine] if everywhere else []))

    await desk.come(at(25, 9))

    runs = await came(desk, "brief")
    assert [texts(each, "What matters most") for each in runs] == ([] if everywhere else [["Shelves"]])
    inbox = (await desk.read("/decisions")).values()
    assert not [each for group in inbox for each in group if "missed" in each["kind"]]
    (shown,) = [each for each in (await desk.read("/automations")) if each["name"] == "Your morning brief"]
    assert (shown["paused"] or {}).get("by") == ("time_off" if everywhere else None)


async def ask(desk: BriefingDesk, title: str, item_id: UUID, **more: Any) -> None:  # noqa: ANN401
    options = [Option(key="urgent", label="Urgent"), Option(key="low", label="Low")]
    payload = ChoosePayload(title=title, line="It can wait.", options=options)
    card = RaiseDecision(kind="examples.priority", matter_key=title, payload=payload, item_id=item_id, **more)
    async with desk.plan.work.transaction() as session:
        await execute(session, card, actor=Actor.JESS)


async def test_the_first_morning_back_has_the_return_briefing_in_place_of_the_brief(
    desk: BriefingDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    question, drop = register_examples()
    # As a kind whose time is Jess's own says it
    monkeypatch.setattr(type(question), "own_times", frozenset({"decide_by"}))
    register_kind(question)
    quote, errand = await desk.plan.task("Quote"), await desk.plan.task("Errand")
    await take_off(desk, at(25, 0), at(28, 0))
    desk.plan.now = at(25, 12)
    invited = [{"self": True, "responseStatus": "needsAction"}]
    desk.plan.busy("Kick-off", at(29, 14), at(29, 15), attendees=invited)
    await desk.plan.desk.copy.sync(desk.plan.now)
    await ask(desk, "Which supplier?", quote, decide_by=at(26, 12))
    await ask(desk, "A draft of the quote", quote)
    async with desk.plan.work.transaction() as session:
        asked = approval(drop, Drop(item_id=errand), matter_key="drop", expires_at=at(26, 12), item_id=errand)
        await execute(session, asked, actor=Actor.JESS)
    # Its time went to the end of the day you are back
    by = {row.matter_key: row.decide_by for row in await desk.plan.desk.rows(Decision)}
    assert by["Which supplier?"] == at(29, 0)

    came_on = []
    for day in (26, 28, 29):
        await desk.come(at(day, 9))
        came_on.append((len(await came(desk, "brief")), len(await came(desk, "return_briefing"))))
    assert came_on == [(0, 0), (0, 1), (1, 1)]

    (run,) = await came(desk, "return_briefing")
    assert texts(run, "What needs you") == ["Which supplier?", "Kick-off"]
    waited = [(each["text"], each["note"]) for each in part(run, "What waited for you")["rows"]]
    assert waited == [("A draft of the quote", None), ("Drop this item", "Expired, so I did nothing")]
    assert next(row for row in await desk.plan.desk.rows(Item) if row.id == errand).status != "dropped"


async def test_time_off_that_ends_early_brings_the_briefing_the_next_morning(desk: BriefingDesk) -> None:
    await take_off(desk, at(25, 0), at(30, 0))
    desk.plan.now = at(26, 15)
    desk.plan.desk.google.events.delete(ME, "Away")
    await desk.plan.poll()

    await desk.come(at(27, 9))

    assert (len(await came(desk, "return_briefing")), await came(desk, "brief")) == (1, [])


async def test_what_a_rule_sends_by_itself_asks_while_its_space_is_off_unless_you_just_asked(
    database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = await effect_desk(Work(database, user_id), tmp_path)
    await desk.allow()

    async def off(*_: object) -> frozenset[UUID]:
        return frozenset({desk.space_id})

    monkeypatch.setattr(sending, "off_now", off)
    guests = ("marta@example.com",)
    async with desk.run() as held:
        assert (await desk.want(held, desk.move(guests=guests))).card is not None
    assert desk.things.moves == []
    async with desk.run("chat") as held:
        assert (await desk.want(held, desk.move(to="Friday", guests=guests))).state == "done"
