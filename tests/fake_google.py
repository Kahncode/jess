"""
A Google for tests: its sign-in, its tokens, and the calendar list from the recorded answers (tests/recordings/google).

The calendars' events are in tests/fake_calendar.py, and what is written there in tests/fake_calendar_writes.py.

It holds the app and the accounts a test gives it, checks what Google checks (the client, the code, once, its PKCE
verifier and its address), and remembers every request.
"""

import base64
import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from itertools import count
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, unquote

import httpx2

from tests.fake_calendar import FakeCalendars
from tests.fake_calendar_writes import FakeWrites

RECORDINGS = Path(__file__).parent / "recordings" / "google"
PROJECT = "123456789012"
CLIENT_ID = f"{PROJECT}-abc123.apps.googleusercontent.com"
CLIENT_SECRET = "invented-client-secret-51c7"  # noqa: S105
CLIENT = json.dumps({"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET})
CALENDAR_LIST = "https://www.googleapis.com/calendar/v3/users/me/calendarList"
EVENTS = re.compile(r"https://www\.googleapis\.com/calendar/v3/calendars/([^/]+)/events")
FAR = 4_000_000_000


def recording(name: str) -> dict[str, Any]:
    return json.loads((RECORDINGS / f"{name}.json").read_text(encoding="utf-8"))


def answer(name: str) -> httpx2.Response:
    recorded = recording(name)["response"]
    return httpx2.Response(recorded["status"], headers=recorded["headers"], json=recorded["body"])


def calendar_page(parameters: Mapping[str, str]) -> httpx2.Response:
    return answer("calendars_page_2" if parameters.get("pageToken") else "calendars_page_1")


@dataclass
class _Code:
    account: str
    asked: dict[str, str]
    scope: str


@dataclass
class FakeGoogle:
    # The recording the calendar list answers, None for the calendars themselves
    calendars: str | None = None
    # What Google's token address answers a refresh, None when it works
    refresh_error: str | None = None
    # Seconds a time-limited access lasts
    lasts: int | None = None
    events: FakeCalendars = field(default_factory=FakeCalendars)
    requests: list[httpx2.Request] = field(default_factory=list)
    # Every token and code there ever was
    given: list[str] = field(default_factory=list)
    refreshes: int = 0
    writes: FakeWrites = field(init=False)
    # Access tokens that still work
    _good: set[str] = field(default_factory=set)
    _codes: dict[str, _Code] = field(default_factory=dict)
    _numbers: count = field(default_factory=lambda: count(1))

    def __post_init__(self) -> None:
        self.writes = FakeWrites(self.events)

    def _new(self, kind: str) -> str:
        self.given.append(f"invented-{kind}-{next(self._numbers)}-9d2e")
        return self.given[-1]

    def consent(self, address: str, account: str, *, without: str = "") -> dict[str, str]:
        """You sign in at this address, as this account: what the redirect brings. `without`: a permission unticked."""
        asked = dict(httpx2.URL(address).params)
        scope = " ".join(each for each in asked["scope"].split() if not without or not each.endswith(without))
        code = self._new("code")
        self._codes[code] = _Code(account, asked, scope)
        return {"state": asked["state"], "code": code, "scope": scope}

    def end_access(self) -> None:
        """Every access token stops working before its time."""
        self._good.clear()

    def __call__(self, request: httpx2.Request) -> httpx2.Response:  # noqa: PLR0911 - one for each kind
        self.requests.append(request)
        if str(request.url) == "https://oauth2.googleapis.com/token":
            return self._token(dict(parse_qsl(request.content.decode())))
        if request.headers["authorization"].removeprefix("Bearer ") not in self._good:
            return answer("sign_in_refused")
        if (written := self.writes.answer(request)) is not None:
            return written
        if (events := EVENTS.fullmatch(str(request.url.copy_with(query=None)))) is not None:
            return self.events.answer(unquote(events[1]), request.url.params)
        if str(request.url.copy_with(query=None)) != CALENDAR_LIST:
            return httpx2.Response(404)
        if self.calendars:
            return answer(self.calendars)
        page = calendar_page(request.url.params)
        if not self.writes.calendars or not request.url.params.get("pageToken"):
            return page
        # Beside the recorded ones
        listed = page.json()
        return httpx2.Response(200, json=listed | {"items": [*listed["items"], *self.writes.calendars.values()]})

    def _token(self, form: dict[str, str]) -> httpx2.Response:
        if (form["client_id"], form["client_secret"]) != (CLIENT_ID, CLIENT_SECRET):
            return httpx2.Response(401, json={"error": "invalid_client"})
        access = {"access_token": self._new("access"), "expires_in": 3599, "token_type": "Bearer"}
        if form["grant_type"] == "refresh_token":
            self.refreshes += 1
            if self.refresh_error or form["refresh_token"] not in self.given:
                return httpx2.Response(400, json={"error": self.refresh_error or "invalid_grant"})
            self._good.add(access["access_token"])
            return httpx2.Response(200, json=access)
        code = self._codes.pop(form["code"], None)
        verifier = hashlib.sha256(form["code_verifier"].encode()).digest()
        if (
            code is None
            or code.asked["code_challenge"] != base64.urlsafe_b64encode(verifier).rstrip(b"=").decode()
            or code.asked["redirect_uri"] != form["redirect_uri"]
        ):
            return httpx2.Response(400, json={"error": "invalid_grant"})
        self._good.add(access["access_token"])
        claims = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": code.account, "exp": FAR}
        id_token = f"e30.{base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=')}.signed"
        given = access | {"refresh_token": self._new("refresh"), "scope": code.scope, "id_token": id_token}
        return httpx2.Response(200, json=given | ({"refresh_token_expires_in": self.lasts} if self.lasts else {}))
