"""`/api/models`: OpenRouter's key, saved and tested, its list with prices, and the model of each role (D100)."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest
from httpx2 import ASGITransport, AsyncClient

from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE
from jess.db.database import Database
from jess.settings import JessSettings
from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from tests.conftest import ADDRESS, signed_in_token, write_headers
from tests.connected_jess import VALUE_HEADERS
from tests.fake_openrouter import (
    FINDER,
    KEY,
    LARGE,
    LISTENER,
    SAYER,
    SEEKER,
    SINGER,
    SMALL,
    WHISPERER,
    FakeOpenRouter,
    embedder,
    listed,
    offer,
    speech,
    voice,
)
from tests.secrets_service import client_of, service


@pytest.fixture
def outside() -> FakeOpenRouter:
    return FakeOpenRouter()


@pytest.fixture
async def jess(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, outside: FakeOpenRouter
) -> AsyncIterator[AsyncClient]:
    async with database.transaction(user_id=user_id) as session:
        token = await signed_in_token(session)
    app = create_app(settings)
    await app.state.secrets.close()
    app.state.secrets = client_of(service(Vault.open(tmp_path / "vault.db", new_key()), outside), tmp_path)
    async with AsyncClient(transport=ASGITransport(app), base_url=ADDRESS, cookies={SESSION_COOKIE: token}) as client:
        yield client
    await app.state.secrets.close()
    await app.state.database.close()


async def _give_key(jess: AsyncClient, key: str = KEY) -> httpx2.Response:
    """Save it as the page does, then test it."""
    field = (await jess.post("/api/models/places/openrouter/fields", headers=write_headers())).json()
    saved = await jess.post(field["path"], content=key.encode(), headers=VALUE_HEADERS)
    assert saved.status_code == 200, saved.text
    assert saved.json()["allowed_hosts"] == ["openrouter.ai"]
    return await jess.post("/api/models/places/openrouter/test", headers=write_headers())


def _pick(model: str, place: str = "openrouter") -> dict[str, str]:
    return {"place": place, "model": model}


def _names(picks: list[dict[str, Any]]) -> list[str]:
    return [each["model"] for each in picks]


async def _roles(jess: AsyncClient, **body: Any) -> httpx2.Response:  # noqa: ANN401
    return await jess.patch("/api/models/roles", json=body, headers=write_headers())


async def test_the_key_is_tested_and_brings_the_models_whose_price_is_known(
    jess: AsyncClient, outside: FakeOpenRouter
) -> None:
    outside.models += [
        listed("openrouter/auto", "-1", "-1"),  # the price of whichever answers
        listed("cedar/painter", "0", "0", architecture={"output_modalities": ["image"]}),
        {"id": "cedar/broken"},
    ]
    assert (await jess.post("/api/models/places/openrouter/test", headers=write_headers())).status_code == 404
    refused = await _give_key(jess, "sk-or-v1-another")
    assert (refused.status_code, refused.json()["error"]) == (422, "key_refused")

    tested = await _give_key(jess)

    assert tested.status_code == 200, tested.text
    assert KEY not in tested.text
    assert len((await jess.get("/api/secrets")).json()) == 1  # replaced, not added
    models = (await jess.get("/api/models")).json()
    assert [(each["model"], each["read_per_million"], each["written_per_million"]) for each in models] == [
        (LARGE, 4, 20),
        (SMALL, 1, 5),
    ]


@pytest.mark.parametrize(
    ("credit", "limit_left", "told"),
    [(0, None, (422, "no_credit")), (5, 0, (422, "key_limit_reached")), (None, None, (200, None))],
)
async def test_a_key_that_can_pay_for_nothing_says_why(
    jess: AsyncClient,
    outside: FakeOpenRouter,
    credit: float | None,
    limit_left: float | None,
    told: tuple[int, str | None],
) -> None:
    outside.credit, outside.limit_left = credit, limit_left
    tested = await _give_key(jess)
    assert (tested.status_code, tested.json().get("error")) == told


async def test_a_list_that_cannot_be_read_leaves_the_last_one(jess: AsyncClient, outside: FakeOpenRouter) -> None:
    await _give_key(jess)
    outside.models = []
    unread = await jess.post("/api/models/places/openrouter/test", headers=write_headers())
    assert (unread.status_code, unread.json()["error"]) == (502, "prices_unread")
    assert len((await jess.get("/api/models")).json()) == 2


async def test_roles_follow_the_two_models_unless_one_has_its_own(jess: AsyncClient, outside: FakeOpenRouter) -> None:
    await _give_key(jess)
    assert (await _roles(jess, main=_pick("cedar/unknown"))).status_code == 404
    assert (await _roles(jess, main=_pick(LARGE), cheap=_pick(SMALL))).status_code == 200

    own = await jess.put("/api/models/roles/planning", json={"model": _pick(SMALL)}, headers=write_headers())
    choices = own.json()["value"]
    assert (_names(choices["main"]), _names(choices["cheap"])) == ([LARGE], [SMALL])
    assert {each["role"]: (each["follows"], _names(each["own"])) for each in choices["roles"]} == {
        "chat": ("main", []),
        "planning": ("main", [SMALL]),
        "drafting": ("main", []),
        "research": ("main", []),
        "vision": ("main", []),
        "classifier": ("cheap", []),
        "summaries": ("cheap", []),
        "speech_to_text": ("cheapest_speech", []),
        "embeddings": (None, []),
        "text_to_speech": (None, []),
    }

    outside.models = outside.models[:1]
    await jess.post("/api/models/places/openrouter/test", headers=write_headers())
    assert [each["gone"] for each in (await jess.get("/api/models/roles")).json()["cheap"]] == [True]


async def test_speech_to_text_takes_the_cheapest_that_keeps_nothing_until_you_pick_one(
    jess: AsyncClient, outside: FakeOpenRouter
) -> None:
    # The cheapest of all is offered by nobody who keeps nothing. Prices are for a second, for tokens or for an hour
    outside.speech += [speech(f"cedar/{name}", "0") for name in ("free", "tokens", "hourly")]
    outside.private += [
        offer("cedar/tokens", "0.000002", "0.000012"),
        offer("cedar/hourly", "0.1"),
        offer(WHISPERER, "0.000012"),  # the dearest of its offers counts
    ]
    await _give_key(jess)

    listed_ = (await jess.get("/api/models/speech")).json()
    assert [(each["model"], round(each["per_hour"], 4)) for each in listed_] == [
        (WHISPERER, 0.0432),
        ("cedar/hourly", 0.1),
        (LISTENER, 0.108),
        ("cedar/tokens", 1.44),
    ]
    assert (await jess.get("/api/models/roles")).json()["cheapest_speech"] == WHISPERER
    assert {each["model"] for each in (await jess.get("/api/models")).json()} == {LARGE, SMALL}

    path = "/api/models/roles/speech_to_text"
    assert (await jess.put(path, json={"model": _pick(LARGE)}, headers=write_headers())).status_code == 404
    choices = (await jess.put(path, json={"model": _pick(LISTENER)}, headers=write_headers())).json()["value"]
    assert {each["role"]: each["own"] for each in choices["roles"]}["speech_to_text"] == [
        _pick(LISTENER) | {"gone": False, "rests_until": None}
    ]


async def test_no_model_finds_by_meaning_until_you_pick_one_that_keeps_nothing(
    jess: AsyncClient, outside: FakeOpenRouter
) -> None:
    outside.embedders.append(embedder("cedar/keeper", "0"))  # nobody offers it without keeping what it reads
    await _give_key(jess)

    listed_ = (await jess.get("/api/models/embeddings")).json()
    assert [(each["model"], round(each["read_per_million"], 4)) for each in listed_] == [(FINDER, 0.02), (SEEKER, 0.1)]

    path = "/api/models/roles/embeddings"
    for refused in (LARGE, "cedar/keeper"):
        assert (await jess.put(path, json={"model": _pick(refused)}, headers=write_headers())).status_code == 404
    for picked in (FINDER, None):
        choices = (await jess.put(path, json={"model": picked and _pick(picked)}, headers=write_headers())).json()[
            "value"
        ]
        assert {each["role"]: _names(each["own"]) for each in choices["roles"]}["embeddings"] == (
            [picked] if picked else []
        )


async def test_nothing_reads_aloud_until_you_pick_a_model_that_keeps_nothing_and_its_voice(
    jess: AsyncClient, outside: FakeOpenRouter
) -> None:
    # Of these, the first keeps what it reads; the others have no voice to pick, no sound Jess plays, or too short a part
    unfit = [
        voice("cedar/keeper"),
        voice("cedar/voiceless", voices=[]),
        voice("cedar/packed", formats=("mp3",)),
        voice("cedar/short", most=200),
    ]
    outside.voices += unfit
    outside.private += [offer(each["id"], "0") for each in unfit[1:]]
    await _give_key(jess)

    listed_ = (await jess.get("/api/models/voices")).json()
    assert [(each["model"], round(each["per_brief"], 4), each["voices"]) for each in listed_] == [
        (SINGER, 0.0185, ["anna", "tom"]),
        (SAYER, 0.02, ["anna", "tom"]),
    ]

    path = "/api/models/roles/text_to_speech"
    for refused in (
        {"model": _pick(LARGE)},
        {"model": _pick("cedar/keeper")},
        {"model": _pick(SAYER), "voice": "nobody"},
    ):
        assert (await jess.put(path, json=refused, headers=write_headers())).status_code == 404
    elsewhere = await jess.put(
        "/api/models/roles/chat", json={"model": _pick(LARGE), "voice": "anna"}, headers=write_headers()
    )
    assert (elsewhere.status_code, elsewhere.json()["error"]) == (422, "no_voice")
    for picked, voice_said in (
        ({"model": _pick(SAYER)}, "anna"),
        ({"model": _pick(SAYER), "voice": "tom"}, "tom"),
        ({"model": None}, None),
    ):
        choices = (await jess.put(path, json=picked, headers=write_headers())).json()["value"]
        reads = next(each for each in choices["roles"] if each["role"] == "text_to_speech")
        mine = [] if picked["model"] is None else [SAYER]
        assert (_names(reads["own"]), reads["voice"]) == (mine, voice_said)
