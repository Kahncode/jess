"""The interview about how you write (features §14, D145): what your emails show, each question once, your tap at the end."""

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.api.sessions import SESSION_COOKIE
from jess.commands.layer import Actor, execute
from jess.commands.models.prices import read_prices
from jess.commands.people.persons import AddPerson
from jess.commands.writing.facts import private_in
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import data_folder, ok, text_of
from tests.chat_desk import WAIT, following, until, words_of
from tests.conftest import ScratchDatabase, write_headers
from tests.fake_openrouter import LARGE, SMALL, calls, listed, says
from tests.mail_sorting_desk import SortingMail, sorting_mail
from tests.writing_desk import page, send

INTERVIEW = "/api/writing/interview"
QUESTION: dict[str, Any] = {
    "topic": "greeting",
    "card": {
        "template": "choose",
        "title": "How do you greet a client?",
        "options": [{"key": "hi", "label": "Hi and the first name"}, {"key": "dear", "label": "Dear and the name"}],
    },
}


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return data_folder(tmp_path)


@pytest.fixture
def settings(migrated_database: ScratchDatabase, data: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data)})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SortingMail]:
    async with sorting_mail(settings, database, user_id, tmp_path, monkeypatch) as desk:
        # Room for the whole chat: none of it is compacted
        room: dict[str, Any] = {"context_length": 200_000}
        desk.models.models = [listed(LARGE, "0", "0", **room), listed(SMALL, "0", "0", **room)]
        async with desk.session() as session:
            await read_prices(session, desk.jess.secrets)
        yield desk


async def replied(desk: SortingMail) -> None:
    await asyncio.wait_for(desk.jess.turns.idle(), WAIT)


async def asked(desk: SortingMail, run_id: str) -> dict[str, Any]:
    """The card of the interview's turn, once it waits for you."""
    token = desk.jess.api.cookies[SESSION_COOKIE]
    async with following(desk.settings, desk.database, run_id, user=desk.user, token=token) as events:
        await until(events, "question")
    (card,) = await desk.cards("runs.choose")
    return card


def told(desk: SortingMail, number: int = -1) -> str:
    """All a request of the interview's turn says."""
    return "\n".join(words_of(each) for each in json.loads(desk.models.calls[number].content)["messages"])


async def test_a_name_or_an_amount_of_your_emails_never_reaches_the_page(desk: SortingMail, data: Path) -> None:
    send(
        desk,
        "Marta Silva <marta@contoso.example>",
        "Hi Marta,\nWe agreed Falcon's budget at 12,500 EUR.\nAlex",
        days_ago=2,
    )
    send(desk, "Bob <bob@example.com>", "Hey Bob,\nThe keys are under the mat, and the dog is out.\nAlex", days_ago=3)
    leaks = [
        "Greets with Hi Marta.",
        "Greets Marta's team warmly.",
        "Mentions Falcon first.",
        "Says 12,500 in full.",
        "Says 12,500 EUR in full.",
        "Copies marta@contoso.example.",
        "Says the keys are under the mat and more.",
    ]
    habits = {
        "everywhere": "\n".join(["Signs with Alex.", *leaks]),
        "places": [
            {"name": "Email to Marta", "text": "Formal."},
            {"name": "Clients", "audience": "clients like Falcon", "text": "Formal.\nNever late with Silva."},
        ],
    }
    # Asked again once, it still says them: they are left out
    desk.models.answers = [calls("final_result", **habits), calls("final_result", **habits)]
    begun = ok(await desk.jess.write(INTERVIEW))
    assert (begun["interview"]["state"], begun["run_id"]) == ("reading", None)
    await desk.work()
    assert desk.models.answers == []
    again = desk.models.calls[-1].content.decode()
    assert "Falcon" in again

    kept = (await desk.run("SELECT seen FROM writing_interviews")).scalar_one()
    assert [(each["name"], each["audience"], each["text"]) for each in kept] == [
        ("Everywhere", "", "Signs with Alex."),
        ("Clients", "", "Formal."),
    ]
    gathered = ok(await desk.jess.api.get(f"{INTERVIEW}/so-far"))
    assert [(each["name"], each["seen"]) for each in gathered["parts"]] == [
        ("Everywhere", "Signs with Alex."),
        ("Clients", "Formal."),
    ]

    # The interview reads only that, and what it would write of someone you know is refused
    async with desk.session() as session:
        await execute(session, AddPerson(name="Marta Silva"), actor=Actor.YOU)
    parts = [{"name": "Everywhere", "text": "Greets with Hi Marta.\nNever above €500."}]
    desk.models.answers = [calls("writing_propose", parts=parts), says("I can't write that")]
    ok(await desk.jess.write(INTERVIEW))
    await replied(desk)
    assert "Signs with Alex." in told(desk)
    assert "Falcon" not in told(desk)
    assert "holds_facts" in told(desk)
    assert await desk.cards("writing.change") == []
    assert not (data / "writing" / "How you write.md").exists()


@pytest.mark.parametrize(
    ("text", "private"),
    [
        ("Answer in two or three sentences, under 100 words.", []),
        ("Marks the end with a dash. You may ask twice.", []),
        ("Hi mark, says Mark", ["Mark"]),
        ("Asks for 20% off, or $1,200.", ["20%", "$1,200", "1,200"]),
        ("Says 12,500 or 1,250,000 in full.", ["12,500", "1,250,000"]),
        ("Greets Mark's team, Mark\u2019s boss, Mark-style.", ["Mark's", "Mark\u2019s", "Mark-style"]),
        ("By 24/12/26, call +32 470 12 34 56", ["24/12/26", "32 470 12 34 56"]),
        ("See https://example.com/a or a@b.example", ["https://example.com/a", "a@b.example"]),
    ],
)
def test_what_code_can_tell_is_a_fact_and_what_it_leaves(text: str, private: list[str]) -> None:
    assert private_in(text, {"mark"}) == private


async def test_left_halfway_it_goes_on_and_asks_nothing_twice(desk: SortingMail, data: Path) -> None:
    # No email to learn from: it opens once that is known
    ok(await desk.jess.write(INTERVIEW))
    await desk.work()
    desk.models.answers = [calls("writing_ask", **QUESTION), says("Noted. More when you are back.")]
    opened = ok(await desk.jess.write(INTERVIEW))
    chat = opened["interview"]["chat_id"]
    await desk.answer(await asked(desk, opened["run_id"]), option="hi")
    await replied(desk)
    offered = json.loads(desk.models.calls[0].content)["tools"]
    assert {each["function"]["name"] for each in offered} == {"writing_ask", "writing_propose"}
    gathered = ok(await desk.jess.api.get(f"{INTERVIEW}/so-far"))
    said = [{"question": "How do you greet a client?", "answer": "Hi and the first name"}]
    assert gathered == {"asked": 1, "parts": [{"name": "Everywhere", "seen": "", "said": said}]}

    # Back another day: the same chat, which knows what was asked
    back = ok(await desk.jess.write(INTERVIEW))
    assert (back["interview"]["state"], back["interview"]["chat_id"]) == ("open", chat)
    again: dict[str, Any] = QUESTION | {"part": " EVERYWHERE "}
    text = {"name": "Everywhere", "text": "Hi and the first name."}
    desk.models.answers = [
        calls("writing_ask", **again),
        calls("writing_propose", parts=[text, {"name": "Friends", "audience": "friends", "text": "No sign-off."}]),
        says("It waits for your tap."),
    ]
    ok(await desk.jess.write(f"/api/chats/{chat}/messages", {"text": "Let's go on"}))
    await replied(desk)
    assert '"answer": "Hi and the first name"' in told(desk)
    assert "already_asked" in told(desk)
    assert await desk.cards("runs.choose") == []

    # Your tap alone saves it, and the interview is then done
    (card,) = await desk.cards("writing.change")
    assert [each["text"] for each in await page(desk.jess.api)] == [""]
    shown = [each["value"] for each in card["payload"]["facts"]]
    assert shown == ["Hi and the first name.", "No sign-off.", "to friends"]
    await desk.answer(card, approved=True)
    assert [each["text"] for each in await page(desk.jess.api)] == ["Hi and the first name.", "No sign-off."]
    assert "No sign-off." in text_of(data / "writing" / "How you write.md")
    assert ok(await desk.jess.api.get(INTERVIEW))["state"] == "done"
    new = ok(await desk.jess.write(INTERVIEW))["interview"]
    assert (new["state"], new["chat_id"]) == ("reading", None)


async def test_a_change_is_refused_once_the_part_is_another(desk: SortingMail) -> None:
    ok(await desk.jess.write(INTERVIEW))
    await desk.work()
    short = {"name": "everywhere", "text": "Short."}
    desk.models.answers = [
        # Its yes could never be saved
        calls("writing_propose", parts=[short, short | {"name": "Everywhere"}]),
        calls("writing_propose", parts=[short]),
        says("It waits for your tap."),
    ]
    ok(await desk.jess.write(INTERVIEW))
    await replied(desk)
    first = (await page(desk.jess.api))[0]
    body = {"text": "Long.", "base_version": first["version"]}
    ok(await desk.jess.api.put("/api/writing/everywhere", json=body, headers=write_headers()))

    (card,) = await desk.cards("writing.change")
    answer = {"version": card["version"], "answer": {"template": "approve", "approved": True}}
    refused = await desk.jess.write(f"/api/decisions/{card['id']}/answer", answer)
    assert refused.json()["error"] == "changed_since_asked"
    assert [each["text"] for each in await page(desk.jess.api)] == ["Long."]
