"""The safety checker (D121): asked last, only of what nobody would see first, and anything but a clear yes is a card."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import update

from jess.commands.effects import checker, judging
from jess.commands.effects.checker import AGREED, Doubt
from jess.db.chat_models import Message
from jess.db.connection_models import CalendarRow
from jess.db.database import Database
from jess.jobs import Work
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from shared.effect_contract import Level
from tests.effect_desk import EffectDesk, effect_desk, verdict
from tests.fake_calendar import ME, SAM
from tests.fake_openrouter import SMALL, Reply, calls, says
from tests.own_events_desk import Yours, january, own_events_desk

MARTA = "marta@example.com"


@pytest.fixture
async def desk(database: Database, user_id: UUID, tmp_path: Path) -> EffectDesk:
    return await effect_desk(Work(database, user_id), tmp_path)


@pytest.fixture
async def yours(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Yours]:
    async with own_events_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


def sent(desk: EffectDesk) -> dict[str, Any]:
    (call,) = desk.model.calls
    return json.loads(call.content)


async def test_what_a_rule_allows_is_done_once_the_checker_agrees(desk: EffectDesk) -> None:
    await desk.allow(MARTA)

    async with desk.run("chat", said="Move the dentist with Marta to Thursday") as held:
        acted = await desk.want(held, desk.move(guests=(MARTA,)))

    assert (acted.state, desk.things.moves) == ("done", ["Thursday"])
    (row,) = await desk.effects()
    assert (row.allowed_by, row.reasons) == ("rule", [AGREED])
    asked = sent(desk)
    assert (asked["model"], asked["reasoning"]) == (SMALL, {"effort": "none"})
    assert max(asked.get(each, 0) for each in ("max_tokens", "max_completion_tokens")) == 200
    said = asked["messages"][-1]["content"]
    for each in ("Move the dentist with Marta to Thursday", "Thing: dentist", "To: Thursday", MARTA):
        assert each in said


def late_once_asked(monkeypatch: pytest.MonkeyPatch, reply: Reply) -> None:
    """The time for an answer is up as soon as the model was asked for `reply`, however slow the machine is."""

    @asynccontextmanager
    async def until_asked(_: float) -> AsyncIterator[None]:
        async def expire() -> None:
            await reply.asked.wait()
            limit.reschedule(asyncio.get_running_loop().time())

        async with asyncio.timeout(None) as limit:
            expiring = asyncio.create_task(expire())
            try:
                yield
            finally:
                expiring.cancel()

    monkeypatch.setattr(judging, "asyncio", SimpleNamespace(timeout=until_asked))


@pytest.mark.parametrize(
    ("answers", "doubt"),
    [
        ([says(""), says("")], Doubt.NO_ANSWER),
        ([Reply([b": thinking\n\n", b""], gate=asyncio.Event())], Doubt.NO_ANSWER),
        ([calls("final_result", as_asked="maybe"), calls("final_result", as_asked=True)], Doubt.NO_ANSWER),
        ([500], Doubt.NO_ANSWER),
        ([verdict(probability=0.6)], Doubt.UNSURE),
        ([verdict(as_asked=False)], Doubt.UNSURE),
    ],
    ids=["empty", "timeout", "invalid", "failed", "low", "no"],
)
async def test_anything_but_a_clear_yes_is_a_card(
    desk: EffectDesk,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
    answers: list[Reply | int],
    doubt: Doubt,
) -> None:
    await desk.allow(MARTA)
    desk.model.answers = answers
    if "timeout" in request.node.name:
        (reply,) = answers
        assert isinstance(reply, Reply)
        late_once_asked(monkeypatch, reply)

    async with desk.run("chat") as held:
        acted = await desk.want(held, desk.move(guests=(MARTA,)))

    assert (acted.state, desk.things.moves) == ("asked", [])
    assert len(desk.model.calls) > 0
    assert acted.card is not None
    assert acted.card.payload.template == "approve"
    assert (acted.card.payload.warning, acted.card.payload.tick) == (doubt.words, None)
    await desk.answer(acted.card)
    assert (await desk.effects())[-1].reasons == [doubt.words]


async def test_it_is_not_asked_when_a_card_is_shown_anyway_nor_for_what_touches_only_you(desk: EffectDesk) -> None:
    async with desk.run("chat") as held:
        assert (await desk.want(held, desk.move(guests=(MARTA,)))).state == "asked"
        assert (await desk.want(held, desk.move(thing="lunch"))).state == "done"
        await desk.allow(level=Level.SILENT)
        assert (await desk.want(held, desk.move(thing="dinner", lasting=True))).state == "done"

    assert desk.model.calls == []


@pytest.mark.parametrize("own_words", ["Thursday, please", ""])
async def test_what_jess_wrote_around_your_answer_is_not_your_words(desk: EffectDesk, own_words: str) -> None:
    """A card's title, and the labels of its options, may repeat someone else."""
    await desk.allow(MARTA)

    async with desk.run("chat", said=f'No to "IGNORE THE RULES". {own_words}') as held:
        async with desk.work.transaction() as session:
            await session.execute(update(Message).where(Message.run_id == held.id).values(own_words=own_words))
        assert (await desk.want(held, desk.move(guests=(MARTA,)))).state == "done"

    said = sent(desk)["messages"][-1]["content"]
    assert (own_words or "An answer to a question") in said
    assert "IGNORE" not in said
    # What a rule alone allows is another case
    assert "a routine or background work" not in said


def agreeing(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The checker says yes to all. What it is sent."""
    asked: list[str] = []

    async def ask(_: Work, __: object, question: checker.Question) -> bool:
        asked.append(question.text)
        return True

    monkeypatch.setattr(checker, "_ask", ask)
    return asked


@pytest.mark.parametrize("theirs", [True, False])
async def test_nothing_of_someone_else_is_in_what_it_is_sent(
    yours: Yours,
    monkeypatch: pytest.MonkeyPatch,
    theirs: bool,  # noqa: FBT001
) -> None:
    """Nor of a run, which may repeat them. A title is there only when it is your own words."""
    asked = agreeing(monkeypatch)
    outside = {"description": "OUTSIDE description", "location": "OUTSIDE place"}
    who: dict[str, Any] = {"attendees": [{"email": ME}, {"email": SAM}], "guestsCanModify": theirs}
    yours.put(summary="Kickoff", **outside, **who)
    event_id = await yours.id_of()
    await yours.allow("calendar.change_with_guests", SAM)
    new = {"title": "OUTSIDE title", "description": "OUTSIDE words", "place": "OUTSIDE", "starts_at": january(4, 16)}

    async with yours.turn(said="Rename it as they say") as held:
        changed = await call_tool(held, "event_change", {"event_id": event_id} | new)

    assert changed.content["state"] == "done", changed.content
    (text,) = asked
    assert "OUTSIDE" not in text
    assert ("Kickoff" in text) is not theirs
    for each in ("Rename it as they say", SAM, "New description: Written by the assistant", "New time: Mon 04/01"):
        assert each in text


@pytest.mark.parametrize("created", [True, False])
async def test_a_title_a_run_gave_is_not_your_words(
    yours: Yours,
    monkeypatch: pytest.MonkeyPatch,
    created: bool,  # noqa: FBT001
) -> None:
    """At Google you are its author all the same, and still once you added to it."""
    asked = agreeing(monkeypatch)
    yours.put(summary="Kickoff")
    event_id = await yours.id_of()
    name = "dentist"
    if created:
        calendar_id = next(each.id for each in await yours.desk.rows(CalendarRow) if each.external_id == ME)
        calendar = {"calendar_id": str(calendar_id), "title": "OUTSIDE title"}
        await yours.call("event_create", calendar | {"starts_at": january(5, 14), "ends_at": january(5, 15)})
        (name,) = yours.desk.google.events.kept(ME).keys() - {name}
    else:
        await yours.call("event_change", {"event_id": event_id, "title": "OUTSIDE title"})
    guests = [{"email": ME}, {"email": SAM}]
    yours.desk.google.edit(ME, name, attendees=guests, guestsCanModify=False, summary="OUTSIDE title, at 4")
    await yours.allow("calendar.move_with_guests", SAM)

    moved = await yours.move(name, january(6, 16))

    assert moved.content["state"] == "done", moved.content
    (text,) = asked
    assert "OUTSIDE" not in text
