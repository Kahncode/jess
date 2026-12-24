"""
The fake Google keeps the rules of Google that Jess rests on, and `secrets` reaches it only in the tests' stack.

A journey that passes against a fake that forgives more than Google proves nothing: sync tokens, etags and permissions
are checked here, once.
"""

import json
import threading
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
import uvicorn
from pydantic import HttpUrl, SecretStr, ValidationError

from jess_secrets.api import create_app as create_secrets
from jess_secrets.crypto import new_key
from jess_secrets.settings import GoogleSettings, RelyingParty, SecretsSettings
from jess_secrets.vault import Vault
from shared.sign_in_contract import Provider, connection_name
from tests.fake_google import CALENDAR_LIST, CLIENT, FakeGoogle
from tests.fake_google.maps_api import MAPS_KEY
from tests.fake_google.server import create_app as create_fake
from tests.secrets_service import TOKEN

ROOT = Path(__file__).parents[1]
EVENTS = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
CONTACTS = "https://people.googleapis.com/v1/people/me/connections"
READ, OWNED, LISTED = "calendar.events.readonly", "calendar.events.owned", "calendar.calendarlist.readonly"
SOON = (datetime.now(UTC) + timedelta(days=1)).isoformat()
NOON = {"start": {"dateTime": "2026-12-24T12:00:00Z"}, "end": {"dateTime": "2026-12-24T13:00:00Z"}}


class Caller:
    """Who asks Google as the recorded account, with an access token for these permissions."""

    def __init__(self, *permissions: str) -> None:
        self.google = FakeGoogle()
        self.account = self.google.accounts["1001"]
        asked = {
            "scope": " ".join(f"https://www.googleapis.com/auth/{each}" for each in permissions),
            "state": "a state",
            "redirect_uri": "https://jess.test/back",
            # Of the verifier "v"
            "code_challenge": "TJRIXgwhrmxBzh3-e2v6zupato5AokdvUCCOUm9QYIA",
        }
        brought = self.google.consent(str(httpx2.URL("https://google.test", params=asked)), "1001")
        form = {"grant_type": "authorization_code", "code": brought["code"], "code_verifier": "v"}
        form |= {"redirect_uri": asked["redirect_uri"]} | json.loads(CLIENT)
        given = self.google(httpx2.Request("POST", "https://oauth2.googleapis.com/token", data=form)).json()
        self.headers = {"Authorization": f"Bearer {given['access_token']}"}

    def ask(self, method: str, url: str, *, if_match: str | None = None, **given: Any) -> httpx2.Response:  # noqa: ANN401
        headers = self.headers | ({"If-Match": if_match} if if_match else {})
        return self.google(httpx2.Request(method, url, headers=headers, **given))

    def read(self, url: str, **parameters: str) -> dict[str, Any]:
        answered = self.ask("GET", url, params=parameters)
        assert answered.status_code == 200, answered.text
        return answered.json()


def test_events_are_read_in_pages_then_from_a_sync_token_until_it_is_refused() -> None:
    google = Caller(READ)
    for name in ("a", "b", "c"):
        google.account.put_event("primary", name, NOON)
    first = google.read(EVENTS, maxResults="2")
    # Changed between the two pages: the sync token must not hide it
    google.account.put_event("primary", "a", NOON | {"summary": "Moved"})
    last = google.read(EVENTS, maxResults="2", pageToken=first["nextPageToken"])
    google.account.delete_event("primary", "b")

    assert ("nextSyncToken" in first, [event["id"] for event in last["items"]]) == (False, ["c"])
    changed = google.read(EVENTS, syncToken=last["nextSyncToken"])
    assert [(event["id"], event["status"]) for event in changed["items"]] == [("a", "confirmed"), ("b", "cancelled")]
    assert google.read(EVENTS, syncToken=changed["nextSyncToken"])["items"] == []

    google.account.expire_sync_tokens()
    assert google.ask("GET", EVENTS, params={"syncToken": changed["nextSyncToken"]}).status_code == 410


def test_a_change_with_an_old_etag_is_refused() -> None:
    google = Caller(OWNED)
    made = google.ask("POST", EVENTS, json=NOON | {"summary": "Lunch"}).json()
    address = f"{EVENTS}/{made['id']}"
    google.account.put_event("primary", made["id"], NOON | {"summary": "Edited in Google"})

    for method in ("PATCH", "DELETE"):
        assert google.ask(method, address, if_match=made["etag"], json={}).status_code == 412
    now = google.read(address)
    assert now["summary"] == "Edited in Google"
    assert google.ask("DELETE", address, if_match=now["etag"]).status_code == 204
    assert google.read(EVENTS)["items"] == []


def test_a_patch_merges_what_it_names_and_puts_a_deleted_event_back() -> None:
    google = Caller(OWNED)
    marked = {"extendedProperties": {"private": {"one": "1", "two": "2"}}}
    address = f"{EVENTS}/{google.ask('POST', EVENTS, json=NOON | marked).json()['id']}"
    day = {"start": {"date": "2026-12-24", "dateTime": None}, "extendedProperties": {"private": {"one": None}}}

    changed = google.ask("PATCH", address, json=day).json()
    assert (changed["start"], changed["end"]) == ({"date": "2026-12-24"}, NOON["end"])
    assert changed["extendedProperties"] == {"private": {"two": "2"}}

    google.ask("DELETE", address)
    gone = google.read(address)
    assert (gone["status"], gone["extendedProperties"]) == ("cancelled", changed["extendedProperties"])
    google.ask("PATCH", address, if_match=gone["etag"], json={"status": "confirmed"})
    assert [event["start"] for event in google.read(EVENTS)["items"]] == [{"date": "2026-12-24"}]


def test_a_new_calendar_is_in_the_list_with_its_description() -> None:
    google = Caller("calendar.app.created", LISTED)
    asked = {"summary": "Jess", "description": "a mark", "timeZone": "UTC"}
    made = google.ask("POST", "https://www.googleapis.com/calendar/v3/calendars", json=asked).json()

    listed = google.read(f"{CALENDAR_LIST}/{made['id'].replace('@', '%40')}")
    assert (listed["description"], listed["accessRole"]) == ("a mark", "owner")
    assert google.ask("GET", f"{CALENDAR_LIST}/unknown").status_code == 404


@pytest.mark.parametrize(
    ("permissions", "calendar", "status"),
    [
        ((OWNED,), "primary", 200),
        ((READ,), "primary", 403),
        ((OWNED,), "family0123456789%40group.calendar.google.com", 403),
    ],
    ids=["your own", "not granted", "shared by someone else"],
)
def test_an_event_is_written_only_where_the_permission_reaches(
    permissions: tuple[str, ...], calendar: str, status: int
) -> None:
    google = Caller(*permissions)
    assert google.ask("POST", EVENTS.replace("primary", calendar), json=NOON).status_code == status


def test_contacts_are_read_from_a_sync_token_until_it_is_refused() -> None:
    google = Caller("contacts.readonly")
    asked = {"personFields": "names", "requestSyncToken": "true"}
    google.account.put_contact("c1", {"names": [{"displayName": "Robin Example"}]})
    whole = google.read(CONTACTS, **asked)
    google.account.delete_contact("c1")

    (gone,) = google.read(CONTACTS, **asked, syncToken=whole["nextSyncToken"])["connections"]
    assert (len(whole["connections"]), gone["metadata"]) == (1, {"deleted": True})
    google.account.expire_sync_tokens()
    refused = google.ask("GET", CONTACTS, params=asked | {"syncToken": whole["nextSyncToken"]})
    assert (refused.status_code, refused.json()["error"]["details"][0]["reason"]) == (400, "EXPIRED_SYNC_TOKEN")


def test_contacts_are_searched_with_a_mask_and_only_once_warmed_up() -> None:
    google = Caller("contacts.readonly")
    google.account.put_contact("c1", {"names": [{"displayName": "Robin Example"}], "addresses": []})
    search = "https://people.googleapis.com/v1/people:searchContacts"
    asked = {"query": "exam", "readMask": "names"}

    assert google.ask("GET", search, params={"query": "exam"}).status_code == 400
    assert google.read(search, **asked) == {}
    assert google.read(search, **asked | {"query": ""}) == {}
    (found,) = google.read(search, **asked)["results"]
    assert found["person"].keys() == {"resourceName", "names"}


@pytest.mark.parametrize(
    ("key", "fields", "reason"),
    [
        (None, "suggestions.placePrediction.placeId", "API_KEY_INVALID"),
        ("another key", "suggestions.placePrediction.placeId", "API_KEY_INVALID"),
        (MAPS_KEY, None, "FIELD_MASK_REQUIRED"),
        (MAPS_KEY, "suggestions.placePrediction.placeId", None),
    ],
    ids=["no key", "wrong key", "no field mask", "both"],
)
def test_google_maps_needs_a_key_and_a_field_mask(key: str | None, fields: str | None, reason: str | None) -> None:
    answered = FakeGoogle()(
        httpx2.Request(
            "POST",
            "https://places.googleapis.com/v1/places:autocomplete",
            params={"fields": fields} if fields else {},
            headers={"X-Goog-Api-Key": key} if key else {},
            json={"input": "garage"},
        )
    )
    refused = answered.json().get("error", {"details": [{"reason": None}]})
    assert (answered.status_code, refused["details"][0]["reason"]) == (400 if reason else 200, reason)


@pytest.mark.parametrize(
    ("asked", "status"),
    [
        ({"travelMode": "BICYCLE"}, 200),
        ({"travelMode": "BICYCLE", "routingPreference": "TRAFFIC_AWARE"}, 400),
        ({"travelMode": "DRIVE", "routingPreference": "TRAFFIC_AWARE", "departureTime": "2020-01-01T09:00:00Z"}, 400),
        ({"travelMode": "TRANSIT", "departureTime": "2020-01-01T09:00:00Z"}, 400),
        ({"travelMode": "TRANSIT", "departureTime": SOON, "arrivalTime": SOON}, 400),
        ({"travelMode": "TRANSIT", "arrivalTime": SOON}, 200),
    ],
)
def test_routes_are_refused_as_google_refuses_them(asked: dict[str, str], status: int) -> None:
    end = {"location": {"latLng": {"latitude": 50.85, "longitude": 4.35}}}
    answered = FakeGoogle()(
        httpx2.Request(
            "POST",
            "https://routes.googleapis.com/directions/v2:computeRoutes",
            params={"fields": "routes.duration"},
            headers={"X-Goog-Api-Key": MAPS_KEY},
            json={"origin": end, "destination": end, **asked},
        )
    )
    assert answered.status_code == status


def test_a_test_switches_off_one_api_one_calendar_or_one_sign_in() -> None:
    google = Caller(LISTED, READ, "contacts.readonly")
    other = EVENTS.replace("primary", "sam%40example.org")

    google.google.unreachable = {"sam@example.org"}
    assert [google.ask("GET", url).status_code for url in (EVENTS, other)] == [200, 503]
    google.google.switched_off = {"people"}
    assert [google.ask("GET", url).status_code for url in (CONTACTS, CALENDAR_LIST)] == [403, 200]
    google.google.end_sign_in("1001")
    assert google.ask("GET", CALENDAR_LIST).status_code == 401


@pytest.fixture
def fake_address() -> Iterator[str]:
    """The fake Google, served on a port the system picks."""
    server = uvicorn.Server(uvicorn.Config(create_fake(), host="127.0.0.1", port=0, log_config=None))
    started = threading.Event()
    startup = server.startup

    async def tell(*args: Any, **kwargs: Any) -> None:  # noqa: ANN401
        await startup(*args, **kwargs)
        started.set()

    server.startup = tell
    thread = threading.Thread(target=server.run)
    thread.start()
    assert started.wait(10)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    thread.join(10)
    assert not thread.is_alive()


async def test_secrets_signs_in_and_reads_at_the_fake_google(fake_address: str, tmp_path: Path) -> None:
    google = GoogleSettings(address=HttpUrl(fake_address), sign_in=HttpUrl(f"{fake_address}/o/oauth2/v2/auth"))
    rp = RelyingParty(id="jess.test", origin="https://jess.test")
    app = create_secrets(
        Vault.open(tmp_path / "vault é.db", new_key()), SecretStr(TOKEN), tmp_path, rp=rp, google=google
    )
    user, connection = str(uuid.uuid7()), connection_name(Provider.GOOGLE, uuid.uuid7())
    account = {"user": user, "connection": connection, "label": "Google, personal account"}
    async with (
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app), base_url="http://secrets", headers={"Authorization": f"Bearer {TOKEN}"}
        ) as secrets,
        httpx2.AsyncClient() as browser,
    ):
        opened = (await secrets.post("/clients/fields", json={"account": account})).json()
        (await secrets.post(f"/fields/{opened['token']}", content=CLIENT)).raise_for_status()
        address = (await secrets.post("/sign-ins", json={"account": account})).json()["address"]
        scopes = parse_qs(urlsplit(address).query)["scope"][0].split()
        back = await browser.post(address, data={"account": "1001", "allowed": scopes})
        brought = httpx2.URL(back.headers["location"])
        finish = {"state": brought.params["state"], "code": brought.params["code"]}
        signed_in = (await secrets.post("/sign-ins/finish", json=finish)).json()

        request = {"user": user, "connection": connection, "secret_id": signed_in["secret_id"], "method": "GET"}
        read = (await secrets.post("/forward", json=request | {"url": CALENDAR_LIST})).json()

    assert (brought.host, signed_in["account_id"], len(signed_in["granted"])) == ("jess.test", "1001", 5)
    assert read["status"] == 200


def test_a_production_setting_cant_point_google_elsewhere(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CONFIG_YAML_PATH", str(ROOT / "jess_secrets" / "config" / "config.prod.yaml"))
    assert SecretsSettings.load().google is None

    monkeypatch.setenv("GOOGLE__ADDRESS", "http://elsewhere.example")
    monkeypatch.setenv("GOOGLE__SIGN_IN", "http://elsewhere.example/sign-in")
    for environment in ("prod", "staging", "dev", "local"):
        monkeypatch.setenv("APP_ENVIRONMENT", environment)
        with pytest.raises(ValidationError, match="end-to-end tests"):
            SecretsSettings.load()
    # The tests' stack alone (tests/e2e/compose.yaml)
    monkeypatch.setenv("APP_ENVIRONMENT", "test")
    assert SecretsSettings.load().google is not None
