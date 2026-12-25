"""Weekly objectives (features §7; tech §3.5, D83): items chosen for a week, and what is suggested the weeks after."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from httpx2 import AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor, execute, undo
from jess.commands.items.common import ItemClosedError, Preset
from jess.commands.items.lifecycle import BringBack, Complete, Drop
from jess.commands.layer import ChangeSetRow, recording
from jess.commands.objectives.commands import ChooseForWeek, DismissSuggestion, KeepSuggestions, NotSuggestedError
from jess.commands.objectives.views import ObjectiveState, WeekView, find_open_items, read_week
from jess.commands.objectives.weeks import first_weekday
from jess.commands.series import clock
from jess.commands.series.commands import OnSchedule, SetRepeat
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from tests.conftest import write_headers
from tests.items import item, run, space

# Monday 04/01/2027, and the weeks after it
FIRST, SECOND, THIRD, FOURTH = (date(2027, 1, 4) + timedelta(weeks=n) for n in range(4))


def listed(week: WeekView) -> list[str]:
    return [objective.item.title for objective in week.objectives]


def suggested(week: WeekView) -> dict[str, int]:
    return {suggestion.item.title: suggestion.weeks_chosen for suggestion in week.suggestions}


async def choose(session: AsyncSession, week: date, *item_ids: UUID) -> None:
    await run(session, ChooseForWeek(item_ids=item_ids, week=week))


async def test_a_week_is_chosen_beside_the_items_own_dates(api: AsyncClient, database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        work = await space(session, "Work")
        dates = {"due": date(2027, 3, 1), "time_box_start": date(2027, 1, 1), "time_box_end": date(2027, 3, 31)}
        quote = await item(session, "Write the quote", space_id=work, **dates)
    before = (await api.get(f"/api/items/{quote.id}")).json()

    async def write(path: str, body: dict[str, Any]) -> None:
        written = await api.post(f"/api/weeks/{path}", json=body, headers=write_headers())
        assert written.status_code == 200, written.text
        assert written.json()["change_set_id"] is not None

    await write(f"{FIRST}/objectives", {"item_ids": [str(quote.id)]})
    # Next week's list is filled in beside this one's
    await write(f"{SECOND}/objectives/new", {"title": "Book the installer", "space_id": str(work)})

    this_week, next_week = [(await api.get(f"/api/weeks/{w}/objectives")).json() for w in (FIRST, SECOND)]
    assert [(o["item"]["title"], o["state"]) for o in this_week["objectives"]] == [("Write the quote", "not_planned")]
    assert [o["item"]["title"] for o in next_week["objectives"]] == ["Book the installer"]
    assert [s["item"]["title"] for s in next_week["suggestions"]] == ["Write the quote"]
    assert (await api.get(f"/api/items/{quote.id}")).json() == before


async def test_an_objective_skipped_for_two_weeks_is_still_suggested(database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        home = await space(session, "Home")
        ids = [(await item(session, title, space_id=home)).id for title in ("Boiler", "Passport")]
        await choose(session, FIRST, *ids)
        await choose(session, SECOND, ids[0])

        week = await read_week(session, FOURTH)
        assert (listed(week), suggested(week)) == ([], {"Boiler": 2, "Passport": 1})

        await choose(session, FOURTH, *ids)
        week = await read_week(session, FOURTH)
        assert [(o.item.title, o.weeks_chosen) for o in week.objectives] == [("Boiler", 3), ("Passport", 2)]
        assert suggested(week) == {}


async def test_a_dismissed_suggestion_stays_away_until_chosen_again(database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        boiler = await item(session, "Boiler", space_id=await space(session, "Home"))
        await choose(session, FIRST, boiler.id)
        await run(session, DismissSuggestion(item_id=boiler.id, week=SECOND))
        assert [suggested(await read_week(session, week)) for week in (SECOND, THIRD)] == [{}, {}]

        await choose(session, THIRD, boiler.id)
        assert suggested(await read_week(session, FOURTH)) == {"Boiler": 2}
        # A late tap on the old suggestion never dismisses the new choice
        with pytest.raises(NotSuggestedError):
            await run(session, DismissSuggestion(item_id=boiler.id, week=SECOND))


async def test_some_suggestions_are_kept_and_the_others_left_with_one_undo(database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        home = await space(session, "Home")
        kept, left, elsewhere = [(await item(session, t, space_id=home)).id for t in ("Kept", "Left", "Elsewhere")]
        await choose(session, FIRST, kept, left, elsewhere)
        # Chosen meanwhile on another device: leaving it here takes nothing back
        await choose(session, SECOND, elsewhere)

        settle = KeepSuggestions(kept=(kept,), left=(left, elsewhere), week=SECOND)
        settled = await execute(session, settle, actor=Actor.YOU)
        week = await read_week(session, SECOND)
        assert (set(listed(week)), suggested(week)) == ({"Kept", "Elsewhere"}, {})
        assert suggested(await read_week(session, THIRD)) == {"Kept": 2, "Elsewhere": 2}

        assert settled.change_set_id is not None
        await undo(session, settled.change_set_id, actor=Actor.YOU)
        week = await read_week(session, SECOND)
        assert (listed(week), suggested(week)) == (["Elsewhere"], {"Kept": 1, "Left": 1})


async def test_finishing_and_dropping_keep_the_lists_right(database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        home = await space(session, "Home")
        done, dropped = [await item(session, title, space_id=home) for title in ("Done", "Dropped")]
        await choose(session, FIRST, done.id, dropped.id)
        finished = await execute(session, Complete(item_id=done.id), actor=Actor.YOU)
        await run(session, Drop(item_id=dropped.id))

        week = await read_week(session, FIRST)
        assert [(o.item.title, o.state) for o in week.objectives] == [("Done", ObjectiveState.DONE)]
        assert suggested(await read_week(session, SECOND)) == {}
        with pytest.raises(ItemClosedError):
            await choose(session, SECOND, done.id)

        assert finished.change_set_id is not None
        await undo(session, finished.change_set_id, actor=Actor.YOU)
        await run(session, BringBack(item_id=dropped.id))
        assert listed(await read_week(session, FIRST)) == ["Done", "Dropped"]
        assert suggested(await read_week(session, SECOND)) == {"Done": 1, "Dropped": 1}


# The first days there are, by a locale that has each
@pytest.mark.parametrize("locale", ["en-US", "ar-EG", "dv-MV"])
async def test_another_first_day_moves_no_choice_to_another_week(
    database: Database, user_id: UUID, locale: str
) -> None:
    async with database.transaction(user_id=user_id) as session:
        home = await space(session, "Home")
        before, after = [(await item(session, title, space_id=home)).id for title in ("Before", "After")]
        await choose(session, FIRST, before)
        await run(session, ChangeSettings(locale=locale))
        await choose(session, FIRST, before, after)  # one is chosen already: not a second time
        week = await read_week(session, FIRST)
        assert (listed(week), week.week.weekday()) == (["Before", "After"], first_weekday(locale, None))
        assert listed(await read_week(session, week.week - timedelta(weeks=1))) == []

        await run(session, ChangeSettings(locale="fr-FR"))
        week = await read_week(session, FIRST)
        assert (week.week, listed(week)) == (FIRST, ["Before", "After"])
        assert suggested(await read_week(session, SECOND)) == {"Before": 1, "After": 1}


@pytest.mark.parametrize(
    ("locale", "region", "weekday"),
    [
        (None, None, 0),
        ("en-GB", None, 0),
        ("en-US", None, 6),
        ("en-US", "FR", 0),  # the region override wins
        ("en", None, 6),
        ("zh-Hant-TW", None, 6),
        ("en-GB-u-ca-gregory", None, 0),
    ],
)
def test_the_first_day_follows_the_formats(locale: str | None, region: str | None, weekday: int) -> None:
    assert first_weekday(locale, region) == weekday


async def test_an_objective_is_planned_by_the_blocks_of_what_is_left_of_it(database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        await run(session, ChangeSettings(home_time_zone="Europe/Paris"))
        slides = await item(session, "Slides", preset=Preset.PROJECT, space_id=await space(session, "Work"))
        notes, draft, polish = [await item(session, t, parent_id=slides.id) for t in ("Notes", "Draft", "Polish")]
        await run(session, Complete(item_id=notes.id))
        await choose(session, FIRST, slides.id)
        # Sunday 23:30 in UTC is Monday in Paris: the next week
        last, after = datetime(2027, 1, 10, 22, 0, tzinfo=UTC), datetime(2027, 1, 10, 23, 30, tzinfo=UTC)
        async with recording(session, ChangeSetRow(actor=Actor.YOU, summary="Planned")):
            for item_id, kind, at, day in (
                (notes.id, "work", None, FIRST),
                (draft.id, "work", last, None),
                (polish.id, "work", None, date(2027, 1, 6)),
                (polish.id, "travel", None, FIRST),
                (polish.id, "work", after, None),
            ):
                await session.execute(
                    text(
                        "INSERT INTO blocks (id, user_id, item_id, kind, starts_at, ends_at, on_date) VALUES (uuidv7(),"
                        " jess_user_id(), :item, :kind, :at, CAST(:at AS timestamptz) + interval '30 minutes', :day)"
                    ),
                    {"item": item_id, "kind": kind, "at": at, "day": day},
                )
        (objective,) = (await read_week(session, FIRST)).objectives
        assert objective.state == ObjectiveState.TO_DO
        assert [(p.item_id, p.starts_at, p.on_date) for p in objective.planned] == [
            (polish.id, None, date(2027, 1, 6)),
            (draft.id, last, None),
        ]
        assert objective.item.progress is not None
        assert (objective.item.progress.done, objective.item.progress.total) == (1, 3)


async def test_a_repeating_objective_is_done_with_its_time_of_the_week(
    database: Database, user_id: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(clock, "now", lambda: datetime(2027, 1, 4, 9, tzinfo=UTC))
    async with database.transaction(user_id=user_id) as session:
        await run(session, ChangeSettings(home_time_zone="Europe/Paris"))
        gym = await item(session, "Run 7 km", space_id=await space(session, "Home"))
        weekly = OnSchedule(rule="FREQ=WEEKLY;BYDAY=SA", starts_on=FIRST)
        await run(session, SetRepeat(item_id=gym.id, repeat=weekly))
        await choose(session, FIRST, gym.id)
        assert suggested(await read_week(session, SECOND)) == {"Run 7 km": 1}

        await run(session, Complete(item_id=gym.id))
        assert [o.state for o in (await read_week(session, FIRST)).objectives] == [ObjectiveState.DONE]
        assert suggested(await read_week(session, SECOND)) == {}


async def test_quick_add_finds_open_items_by_their_title_or_their_parents(database: Database, user_id: UUID) -> None:
    async with database.transaction(user_id=user_id) as session:
        home = await space(session, "Home")
        taxes = await item(session, "Taxes 2026", preset=Preset.PROJECT, space_id=home)
        statement = await item(session, "Ask for the statement", parent_id=taxes.id)
        await run(session, Complete(item_id=(await item(session, "Old taxes", space_id=home)).id))
        await item(session, "Water the plants", space_id=home)
        await choose(session, FIRST, statement.id)

        async def found(typed: str) -> list[tuple[str, bool]]:
            return [(f.title, f.chosen) for f in await find_open_items(session, typed, FIRST)]

        assert await found("taxes") == [("Taxes 2026", False), ("Ask for the statement", True)]
        assert await found("statement TAX") == [("Ask for the statement", True)]
        assert (await found(" "), await found("%")) == ([], [])
