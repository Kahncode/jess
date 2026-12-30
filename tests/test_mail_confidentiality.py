"""Emails and what is yours (features §18): whose a thread is, what a draft may use, and an account that sends nothing."""

from collections.abc import AsyncIterator
from dataclasses import replace
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid7

import pytest
from sqlalchemy import select, text

from jess.commands.agent_keys.keys import MakeAgentKey
from jess.commands.items.common import Preset
from jess.commands.layer import Actor, ChangeSetRow, recording
from jess.commands.people.addresses import AddAddress, NewAddress
from jess.commands.people.views import Channel
from jess.db.agent import OfAgent
from jess.db.database import Database
from jess.db.people_models import Person
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.fake_openrouter import calls
from tests.items import item, run, space
from tests.mail_replies_desk import ADA, TOM, Replies, replies_desk, writes
from tests.outside_desk import read_by_models


@pytest.fixture
async def desk(  # noqa: PLR0913, PLR0917 - fixtures
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
) -> AsyncIterator[Replies]:
    send = getattr(request, "param", True)
    async with replies_desk(settings, database, user_id, tmp_path, monkeypatch, send=send) as desk:
        yield desk


_CAPTURE = """INSERT INTO captures (id, user_id, source, outside, state, text)
    VALUES (:capture, :user, 'mail', true, 'sorted', 'x')"""
_THING = """INSERT INTO capture_things (id, user_id, capture_id, position, outcome, reading, item_id)
    VALUES (uuidv7(), :user, :capture, 0, 'added', '{}', :item)"""
_SORTED = """INSERT INTO sorted_emails (email_id, user_id, outcome, needs_you, capture_id, sorted_at)
    VALUES (:email, :user, 'sorted', true, :capture, now())"""
no_sending = pytest.mark.parametrize("desk", [False], indirect=True)


async def note(desk: Replies, title: str, project: str) -> str:
    async with desk.effects.work.transaction() as session:
        made = await item(session, project, preset=Preset.PROJECT, space_id=desk.effects.space_id)
        return str((await item(session, title, space_id=desk.effects.space_id, parent_id=made.id)).id)


async def taken(desk: Replies, item_id: str, email_id: UUID) -> None:
    """You took the task from the email."""
    async with desk.effects.work.transaction() as session, recording(session, ChangeSetRow(Actor.SYSTEM, "Taken")):
        ids = {"user": desk.mail.user, "capture": uuid7(), "item": UUID(item_id), "email": email_id}
        for statement in (_CAPTURE, _THING, _SORTED):
            await session.execute(text(statement), ids)


async def test_another_clients_notes_in_an_email_ask_whatever_the_rules_say(desk: Replies) -> None:
    await desk.effects.allow(ADA, action="mail.send", connection=desk.connection)
    rates, email_id = await note(desk, "Rates", "Northwind"), await desk.receive()
    async with desk.chat() as held:
        await call_tool(held, "items_read", {"item_id": rates})
        answer = await desk.write(held, "We ask 900 a day.", email_id=str(email_id))
    assert (answer["state"], desk.sends) == ("asked", [])
    warning = (await desk.card())["payload"]["warning"]
    assert "notes from **Northwind**" in warning
    assert f"**{ADA}**" in warning


async def test_a_draft_found_again_brings_what_it_was_written_from(desk: Replies) -> None:
    await desk.effects.allow(TOM, action="mail.send", connection=desk.connection)
    rates = await note(desk, "Rates", "Northwind")
    async with desk.chat("Write to Ada") as held:
        await call_tool(held, "items_read", {"item_id": rates})
        await desk.write(held, "We ask 900 a day.", to=[ADA], subject="Rates")
    async with desk.chat("Write to Tom") as held:
        found = await call_tool(held, "mail_find", {"words": "nothing like it"})
        assert "We ask 900 a day." in found.content["drafts"][0]["text"]
        answer = await desk.write(held, "They ask 900 a day.", to=[TOM], subject="Rates")
    assert (answer["state"], desk.sends) == ("asked", [])
    warnings = [each["payload"]["warning"] for each in await desk.mail.cards("effects.approve")]
    assert ["notes from **Northwind**" in each for each in warnings] == [True, True]


async def test_the_project_of_an_item_taken_from_the_thread_may_go_to_the_people_in_it(desk: Replies) -> None:
    await desk.effects.allow(ADA, action="mail.send", connection=desk.connection)
    rates, email_id = await note(desk, "Rates", "Kitchen"), await desk.receive()
    await taken(desk, rates, email_id)
    async with desk.chat() as held:
        await call_tool(held, "items_read", {"item_id": rates})
        answer = await desk.write(held, "We ask 900 a day.", email_id=str(email_id))
    assert (answer["state"], len(desk.sent)) == ("done", 1)


async def test_an_agents_chat_answers_a_thread_whose_task_is_in_a_space_it_does_not_reach(desk: Replies) -> None:
    async with desk.effects.work.transaction() as session:
        home = await space(session, "Home")
        hidden = str((await item(session, "Measure the hall", space_id=home)).id)
        made = await run(session, MakeAgentKey(name="Codex", space_ids=(desk.effects.space_id,), can_talk=True))
    await taken(desk, hidden, email_id := await desk.receive())
    async with desk.chat() as held:
        limited = replace(held, _outside=replace(held.record, of_agent=OfAgent(made.key.id, asks=True)))
        answer = await desk.write(limited, "Monday works.", email_id=str(email_id))
    assert answer["state"] == "asked"
    assert "Measure the hall" not in read_by_models(desk.mail.models.calls)


async def test_a_thread_is_another_matter_for_who_is_not_in_it(desk: Replies) -> None:
    await desk.receive()
    async with desk.chat("Write to Tom") as held:
        await call_tool(held, "mail_find", {"words": "floor"})
        answer = await desk.write(held, "The floor is on Monday.", to=[TOM], subject="The floor")
    assert answer["state"] == "asked"
    assert "the emails **The floor**" in (await desk.card())["payload"]["warning"]


@no_sending
async def test_with_sending_off_nothing_in_the_api_or_a_tool_sends(desk: Replies) -> None:
    await desk.effects.allow(ADA, action="mail.send", connection=desk.connection)
    email_id = await desk.receive()
    async with desk.chat() as held:
        for wanted in ({"email_id": str(email_id)}, {"to": [ADA], "subject": "The floor"}):
            assert (await desk.write(held, "Monday works.", **wanted))["state"] == "asked"
    assert await desk.mail.cards("effects.approve") == []
    cards = await desk.mail.cards("mail.draft")
    assert len(cards) == 2
    message = cards[0]["beside"]["message"]
    assert (message["text"], urlsplit(message["link"]).hostname) == ("Monday works.", "mail.google.com")

    # No answer sends it: kept, it is yours, and taken away otherwise
    await desk.mail.answer(cards[0], confirmed=True)
    await desk.mail.answer(cards[1], confirmed=False)
    await desk.effects.write("UPDATE decisions SET answered_at = now() - interval '11 seconds'")
    await desk.follow()
    assert (len(desk.mail.box.drafts), desk.sends, desk.sent) == (1, [], [])


async def test_a_yes_after_sending_was_turned_off_sends_nothing(desk: Replies) -> None:
    card = await desk.ask()
    await desk.mail.choose(on=True, send=False)
    assert await desk.yes(card) == "failed"
    assert (desk.sends, len(desk.mail.box.drafts)) == ([], 1)


@no_sending
async def test_change_it_on_the_card_has_the_same_draft_written_again(desk: Replies) -> None:
    email_id = await desk.receive()
    async with desk.chat() as held:
        await desk.write(held, "Monday works.", email_id=str(email_id))
    draft_id = (await desk.card("mail.draft"))["beside"]["message"]["draft_id"]
    desk.mail.models.answers = [
        calls("mail_write", say="Make it Tuesday", draft_id=draft_id),
        writes("Tuesday works."),
    ]
    asked = await desk.mail.jess.write(f"/api/mail/drafts/{draft_id}/change", {"change": "Make it Tuesday"})
    assert asked.status_code == 200, asked.text
    await desk.mail.jess.turns.idle()
    assert desk.mail.box.text_of(desk.draft()) == "Tuesday works."
    assert (await desk.card("mail.draft"))["beside"]["message"]["text"] == "Tuesday works."


@pytest.mark.parametrize("number", ["+32 470 12 34 56", None])
async def test_a_message_jess_cannot_send_opens_whatsapp_when_there_is_a_number(
    desk: Replies, number: str | None
) -> None:
    async with desk.effects.work.transaction() as session:
        tom = (await session.execute(select(Person.id).where(Person.name == "Tom"))).scalar_one()
        if number:
            new = NewAddress(channel=Channel.WHATSAPP, address=number)
            await run(session, AddAddress(person_id=tom, new=new))
    desk.mail.models.answers = [calls("final_result", text="Running late, 10 min & sorry")]
    async with desk.chat("Tell Tom I'm late") as held:
        await call_tool(held, "message_hand_off", {"person_id": str(tom), "say": "I'm late"})
    message = (await desk.card("messages.hand_off"))["beside"]["message"]
    assert message["text"] == "Running late, 10 min & sorry"
    if number is None:
        assert message["link"] is None
    else:
        link = urlsplit(message["link"])
        assert (link.hostname, link.path) == ("wa.me", "/32470123456")
        assert parse_qs(link.query)["text"] == [message["text"]]


async def test_change_it_on_a_message_has_the_same_card_say_the_new_text(desk: Replies) -> None:
    async with desk.effects.work.transaction() as session:
        tom = (await session.execute(select(Person.id).where(Person.name == "Tom"))).scalar_one()
    desk.mail.models.answers = [calls("final_result", text="Running late")]
    async with desk.chat("Tell Tom I'm late") as held:
        await call_tool(held, "message_hand_off", {"person_id": str(tom), "say": "I'm late"})
    card = await desk.card("messages.hand_off")
    assert card["beside"]["asked"]["text"] == "Tell Tom I'm late"
    # That turn ended
    await desk.effects.write("UPDATE runs SET lease_expires_at = now() - interval '1 second'")
    desk.mail.models.answers = [
        calls("message_hand_off", say="Say how late", decision_id=card["id"]),
        calls("final_result", text="Running late, 10 min"),
    ]
    asked = await desk.mail.jess.write(f"/api/mail/messages/{card['id']}/change", {"change": "Say how late"})
    assert asked.status_code == 200, asked.text
    await desk.mail.jess.turns.idle()
    now = await desk.card("messages.hand_off")
    assert (now["id"], now["version"], now["beside"]["message"]["text"]) == (card["id"], 2, "Running late, 10 min")
    assert "Running late" in read_by_models(desk.mail.models.calls)


async def test_what_you_changed_in_a_draft_that_left_is_learned_from(desk: Replies) -> None:
    await desk.ask("Dear Ada, Monday works. Kind regards")
    desk.edit("Ada, Monday works. A.")
    await desk.follow()
    assert await desk.yes(await desk.card()) == "done"
    desk.mail.models.answers = [calls("final_result", changes=[{"known": None, "line": "Sign with one letter"}])]
    await desk.follow()
    await desk.mail.work()
    assert desk.mail.models.answers == []
    kept = await desk.mail.run("SELECT wrote, shown, state FROM mail_drafts")
    assert tuple(kept.one()) == ("", None, "sent")
    lines = await desk.mail.run("SELECT line FROM writing_corrections")
    assert list(lines.scalars()) == ["Sign with one letter"]
