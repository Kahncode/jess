"""A meeting agreed by email (features §14): its event and invitation on one card, unless an event is there for it."""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from jess.commands import Actor, execute
from jess.commands.calendars.syncing import sync_accounts
from jess.commands.mail_meetings.asking import read_time
from jess.commands.mail_meetings.settling import moment_of
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.settings import JessSettings
from tests.fake_calendar import ME, event
from tests.fake_openrouter import Reply, calls
from tests.mail_sorting_desk import SortingMail, read, sorting_mail

ADA = "ada@example.com"
NEW_YORK = "America/New_York"
SETTLES = {"needs_user": True, "calls_for": ["meeting"]}


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SortingMail]:
    async with sorting_mail(settings, database, user_id, tmp_path, monkeypatch) as desk:
        async with desk.session() as session:
            await execute(session, ChangeSettings(home_time_zone="Europe/Brussels"), actor=Actor.YOU)
        yield desk


def _day(desk: SortingMail) -> date:
    return desk.now.date() + timedelta(days=7)


def agreed(day: date | None, at: str | None = "15:00", **more: Any) -> Reply:  # noqa: ANN401
    said = {"settled": True, "title": "Budget review", "day": day and day.isoformat(), "time": at}
    return calls("final_result", **(said | more))


async def _sync(desk: SortingMail) -> None:
    async with desk.session() as session:
        assert await sync_accounts(session, desk.jess.secrets, [desk.account], desk.now) == []


async def _settled(desk: SortingMail, said: Reply) -> None:
    """Ada says yes to a time, and the calendars were read since."""
    await desk.receive("Re: Budget", "Tuesday at three it is.", thread="budget")
    await _sync(desk)
    await desk.wake(read(SETTLES), said)


async def _besides_the_reply(desk: SortingMail) -> list[dict[str, Any]]:
    """The cards but the one that asks whether to write the reply an email waits for, which is there once."""
    cards = await desk.jess.cards()
    others = [each for each in cards if each["payload"]["title"] != "Write a reply"]
    assert len(cards) == len(others) + 1
    return others


async def _facts(desk: SortingMail) -> dict[str, str]:
    (card,) = await desk.cards("effects.approve")
    return _said(card)


def _said(card: dict[str, Any]) -> dict[str, str]:
    return {each["label"]: each["value"] for each in card["payload"]["facts"]}


def _invitation(starts_at: datetime, **more: Any) -> dict[str, Any]:  # noqa: ANN401
    by_ada = {"organizer": {"email": ADA}, "creator": {"email": ADA}, "attendees": [{"email": ME}, {"email": ADA}]}
    ends_at = starts_at + timedelta(hours=1)
    return event("invitation", starts_at.isoformat(), ends_at.isoformat(), **(by_ada | more))


async def test_an_agreed_meeting_is_one_card_with_its_event_and_its_invitation(desk: SortingMail) -> None:
    day = _day(desk)
    await _settled(desk, agreed(day, zone=NEW_YORK, place="Main street 1"))

    here = datetime.combine(day, time(15), ZoneInfo(NEW_YORK)).astimezone(ZoneInfo("Europe/Brussels"))
    facts = await _facts(desk)
    assert facts["When"].endswith(f"{here:%d/%m, %H:%M} to {here + timedelta(hours=1):%H:%M}")
    assert (facts["Google emails"], facts["Place"]) == (ADA, "Main street 1")
    assert not desk.jess.google.writes.writes
    # The words that settled it, read from the mailbox for the card
    (card,) = await desk.cards("effects.approve")
    email = (await desk.jess.api.get(f"/api/mail/emails/{card['beside']['email_id']}")).json()
    assert (email["sender"], email["text"], email["yours"]) == (ADA, "Tuesday at three it is.", False)

    assert card["beside"]["meeting"] == {"free": True, "minutes": 60, "length_from": "default"}

    # Nothing is asked twice, and no model is called again
    asked = desk.asked()
    await desk.wake()
    assert (desk.asked(), len(await desk.cards("effects.approve"))) == (asked, 1)


async def test_an_event_that_is_there_already_means_no_card(desk: SortingMail) -> None:
    starts_at = datetime.combine(_day(desk), time(14), UTC)
    desk.jess.google.events.put(ME, _invitation(starts_at))

    await _settled(desk, agreed(starts_at.date(), "15:00", zone="Europe/Brussels" if _winter(desk) else "Africa/Lagos"))

    assert await desk.jess.cards() == []


def _winter(desk: SortingMail) -> bool:
    return datetime.combine(_day(desk), time(12), ZoneInfo("Europe/Brussels")).utcoffset() == timedelta(hours=1)


async def test_an_invitation_that_arrives_meanwhile_closes_the_card(desk: SortingMail) -> None:
    day = _day(desk)
    await _settled(desk, agreed(day, "14:00", zone="UTC"))
    assert len(await desk.cards("effects.approve")) == 1

    # Another meeting with her changes nothing
    desk.jess.google.events.put(ME, _invitation(datetime.combine(day, time(9), UTC)) | {"id": "other"})
    await _sync(desk)
    assert len(await desk.cards("effects.approve")) == 1
    desk.jess.google.events.put(ME, _invitation(datetime.combine(day, time(14), UTC)))
    await _sync(desk)

    assert await desk.jess.cards() == []


async def test_what_is_unclear_is_asked_then_the_card_comes(desk: SortingMail) -> None:
    day = _day(desk)
    await _settled(desk, agreed(day, None, unclear=["length"]))
    assert await desk.cards("effects.approve") == []

    (when,) = await desk.cards("mail.meeting")
    refused = {"version": when["version"], "answer": {"template": "fill_in", "value": "after lunch"}}
    assert (await desk.jess.write(f"/api/decisions/{when['id']}/answer", refused)).is_client_error
    await desk.answer(when, value="16:30")
    await desk.work()
    (length,) = await desk.cards("mail.meeting")
    await desk.answer(length, value="45")
    await desk.work()

    assert (await _facts(desk))["When"].endswith(f"{day:%d/%m}, 16:30 to 17:15")
    assert await desk.cards("mail.meeting") == []


async def test_an_unclear_time_is_asked_on_the_clocks_its_day_is_on(desk: SortingMail) -> None:
    day = _day(desk)
    await _settled(desk, agreed(day, None, zone="Asia/Tokyo"))

    (when,) = await desk.cards("mail.meeting")
    assert f"{day:%d/%m}" in when["payload"]["title"]
    assert "Asia/Tokyo" in when["payload"]["field"]["label"]
    await desk.answer(when, value="07:00")
    await desk.work()

    # The evening before, in Brussels
    here = datetime.combine(day, time(7), ZoneInfo("Asia/Tokyo")).astimezone(ZoneInfo("Europe/Brussels"))
    assert here.date() < day
    assert f"{here:%d/%m, %H:%M} to " in (await _facts(desk))["When"]


@pytest.mark.parametrize(("at", "kind"), [("15:00", "effects.approve"), (None, "mail.meeting")])
async def test_a_meeting_called_off_closes_what_was_asked(desk: SortingMail, at: str | None, kind: str) -> None:
    await _settled(desk, agreed(_day(desk), at))
    assert len(await desk.cards(kind)) == 1

    desk.now += timedelta(hours=2)
    await desk.receive("Re: Budget", "I can't any more. Another day?", thread="budget")
    await desk.wake(read({"needs_user": True, "calls_for": ["reply"], "proposes_time": True}))
    sent = {"labels": ("SENT",), "headers": {"To": ADA}, "at": desk.now - timedelta(minutes=30)}
    await desk.receive("Re: Budget", "OK, call it off.", sender=f"Me <{ME}>", thread="budget", **sent)
    await desk.wake(calls("final_result", settled=False))

    assert await _besides_the_reply(desk) == []


async def test_your_own_answer_to_a_time_proposed_settles_it_too(desk: SortingMail) -> None:
    earlier = desk.now - timedelta(hours=5)
    await desk.receive("Budget", "Tuesday at three?", thread="budget", at=earlier)
    await _sync(desk)
    await desk.wake(read({"needs_user": True, "calls_for": ["reply"], "proposes_time": True}))
    assert await _besides_the_reply(desk) == []

    sent = {"labels": ("SENT",), "headers": {"To": ADA}}
    await desk.receive("Re: Budget", "Fine for me.", sender=f"Me <{ME}>", thread="budget", **sent)
    await _sync(desk)
    await desk.wake(agreed(_day(desk)))

    (card,) = await _besides_the_reply(desk)
    assert _said(card)["Google emails"] == ADA


async def test_it_lasts_as_long_as_meetings_with_them_usually_do(desk: SortingMail) -> None:
    for number in (1, 2, 3):
        starts_at = desk.now - timedelta(days=number)
        half = {"end": {"dateTime": (starts_at + timedelta(minutes=30)).isoformat()}}
        desk.jess.google.events.put(ME, _invitation(starts_at) | half | {"id": f"past{number}"})
    await _settled(desk, agreed(_day(desk)))

    assert (await _facts(desk))["When"].endswith("15:00 to 15:30")
    (card,) = await desk.cards("effects.approve")
    assert card["beside"]["meeting"] == {"free": True, "minutes": 30, "length_from": "usual"}


async def test_its_card_says_when_something_else_takes_the_time_or_a_calendar_cannot_be_read(desk: SortingMail) -> None:
    starts_at = datetime.combine(_day(desk), time(14), UTC)
    other = event(
        "dentist", (starts_at + timedelta(minutes=30)).isoformat(), (starts_at + timedelta(hours=2)).isoformat()
    )
    desk.jess.google.events.put(ME, other)
    await _settled(desk, agreed(starts_at.date(), "14:00", zone="UTC", minutes=45))
    (card,) = await desk.cards("effects.approve")
    assert card["beside"]["meeting"] == {"free": False, "minutes": 45, "length_from": "said"}

    await desk.run("UPDATE calendar_syncs SET problem = 'unreachable'")
    (card,) = await desk.cards("effects.approve")
    assert card["beside"]["meeting"]["free"] is None


@pytest.mark.parametrize(
    ("day", "at", "zone", "expected"),
    [
        # New York changes its clocks two weeks before Brussels does
        (date(2027, 3, 12), time(15), NEW_YORK, datetime(2027, 3, 12, 20, tzinfo=UTC)),
        (date(2027, 3, 15), time(15), NEW_YORK, datetime(2027, 3, 15, 19, tzinfo=UTC)),
        (date(2027, 3, 29), time(15), "Europe/Brussels", datetime(2027, 3, 29, 13, tzinfo=UTC)),
        # Skipped, then shown twice
        (date(2027, 3, 28), time(2, 30), "Europe/Brussels", None),
        (date(2027, 10, 31), time(2, 30), "Europe/Brussels", None),
    ],
)
def test_a_time_is_on_the_clocks_of_its_zone_that_day(
    day: date, at: time, zone: str, expected: datetime | None
) -> None:
    assert moment_of(day, at, ZoneInfo(zone)) == expected


@pytest.mark.parametrize(
    ("said", "expected"),
    [("16:00", time(16)), ("9.30", time(9, 30)), ("16h", time(16)), ("12 am", time(0)), ("4:15 PM", time(16, 15))]
    + [(each, None) for each in ("25:00", "13 pm", "after lunch", "4:75")],
)
def test_a_time_is_read_as_people_write_it(said: str, expected: time | None) -> None:
    assert read_time(said) == expected
