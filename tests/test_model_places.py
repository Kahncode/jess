"""OpenAI and Anthropic as places of models (tech §4.3, D212): from the key to an answer, its price, and a limit's reset."""

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest

from jess.ai.places import PLACES
from jess.commands.secrets.recording import record_secret_events
from jess.db.database import Database
from jess.settings import JessSettings
from shared.models_contract import PLACE_HOSTS, Place
from tests.chat_desk import ChatDesk, chat_desk
from tests.conftest import write_headers
from tests.connected_jess import VALUE_HEADERS
from tests.fake_makers import KEYS, NAMES, PRICED, FakeMaker

MAKERS = [Place.OPENAI, Place.ANTHROPIC]


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ChatDesk]:
    """Jess with no place to get a model from: OpenRouter's key is gone."""
    async with chat_desk(settings, database, user_id, tmp_path) as desk:
        desk.outside.public = [*desk.outside.models, *PRICED]
        await desk.models.secrets.delete(user_id, desk.models.key_id)
        async with database.transaction(user_id=user_id) as session:
            await record_secret_events(session, desk.models.secrets)
        yield desk


async def _connect(desk: ChatDesk, place: Place) -> FakeMaker:
    maker = desk.outside.beside[PLACE_HOSTS[place]] = FakeMaker(place)
    field = await desk.write("POST", f"/models/places/{place}/fields")
    saved = await desk.api.post(field["path"], content=KEYS[place].encode(), headers=VALUE_HEADERS)
    assert saved.json()["allowed_hosts"] == [PLACE_HOSTS[place]]
    await desk.write("POST", f"/models/places/{place}/test")
    return maker


@pytest.mark.parametrize("place", MAKERS)
async def test_with_the_key_of_one_place_alone_a_chat_is_answered_and_paid_at_the_public_price(
    desk: ChatDesk, place: Place
) -> None:
    before = await desk.talk("Hello?")
    assert before["messages"][-1]["reason"]["code"] == "no_model_key"
    maker = await _connect(desk, place)
    mine = {"place": place, "model": NAMES[place]}
    offered = [(each["place"], each["model"]) for each in await desk.read("/models") if each["place"] == place]
    assert offered == [(place, NAMES[place])]  # not the one whose price nobody knows
    unknown = {"main": {"place": place, "model": "cedar-of-unknown-price"}}
    refused = await desk.api.patch("/api/models/roles", json=unknown, headers=write_headers())
    assert refused.status_code == 404
    await desk.write("PATCH", "/models/roles", {"main": mine, "cheap": mine})

    chat = await desk.talk("Good?")

    reply = chat["messages"][-1]
    assert (reply["text"], reply["ended"]) == ("Good morning", "answer")
    assert reply["work"]["models"] == [mine | {"role": "chat", "instead": False}]
    # 10 tokens at $4 a million, 100 found in the cache at $1, 2 written at $20
    (entry,) = await desk.models.entries()
    assert (entry.place, entry.cost, entry.read_tokens, entry.written_tokens) == (place, Decimal("0.00018"), 110, 2)
    assert json.loads(maker.calls[0].content)["model"] == NAMES[place]
    assert desk.outside.calls == []


IN = {"retry-after": "60"}
OPENAI_TOKENS = {
    "x-ratelimit-remaining-requests": "9",
    "x-ratelimit-reset-requests": "20ms",
    "x-ratelimit-remaining-tokens": "0",
    "x-ratelimit-reset-tokens": "6m0s",
}


@pytest.mark.parametrize(
    ("place", "status", "headers", "said", "failure"),
    [
        (Place.OPENROUTER, 429, IN, {}, ("model_busy", "model", 60)),
        (Place.OPENAI, 429, OPENAI_TOKENS, {}, ("model_busy", "model", 360)),
        (Place.OPENAI, 429, {}, {"error": {"code": "insufficient_quota"}}, ("no_credit", "place", None)),
        (Place.OPENAI, 403, {}, {}, ("model_key_refused", "place", None)),
        (Place.ANTHROPIC, 429, IN, {}, ("model_busy", "model", 60)),
        (Place.ANTHROPIC, 529, {}, {}, ("model_down", "model", None)),
        (
            Place.ANTHROPIC,
            400,
            {},
            {"error": {"message": "Your credit balance is too low to access the API"}},
            ("no_credit", "place", None),
        ),
        (Place.ANTHROPIC, 400, {}, {"error": {"message": "prompt is too long"}}, ("request_refused", None, None)),
    ],
)
def test_what_a_failure_means_is_its_places_to_say(
    place: Place,
    status: int,
    headers: dict[str, str],
    said: dict[str, Any],
    failure: tuple[str, str | None, int | None],
) -> None:
    error = PLACES[place].failure(status, headers, said)
    left = None if error.reset is None else error.reset - datetime.now(UTC)
    code, passes_on, seconds = failure
    assert (error.code, error.passes_on) == (code, passes_on)
    assert left is None if seconds is None else left is not None and abs(left.total_seconds() - seconds) < 30


async def test_an_answer_cut_by_the_place_itself_goes_to_the_next_place(desk: ChatDesk) -> None:
    for place in MAKERS:
        await _connect(desk, place)
    first, second = ({"place": place, "model": NAMES[place]} for place in MAKERS)
    await desk.write("PATCH", "/models/roles", {"main": first, "cheap": second})
    await desk.write("POST", "/models/lists/main", second)
    failed = {"type": "response.failed", "sequence_number": 0, "response": {"error": {"code": "server_error"}}}
    body = f"event: response.failed\ndata: {json.dumps(failed)}\n\n".encode()
    openai = desk.outside.beside[PLACE_HOSTS[Place.OPENAI]]
    assert isinstance(openai, FakeMaker)
    openai.says = [httpx2.Response(200, headers={"content-type": "text/event-stream"}, content=body)]

    chat = await desk.talk("Good?")

    assert chat["messages"][-1]["text"] == "Good morning"
    assert chat["messages"][-1]["work"]["models"] == [second | {"role": "chat", "instead": True}]
    shown = (await desk.read("/models/roles"))["main"]
    assert datetime.fromisoformat(shown[0]["rests_until"]) > datetime.now(UTC) + timedelta(minutes=4)
