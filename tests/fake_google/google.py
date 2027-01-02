"""The fake Google itself: its sign-in and tokens, what a test switches off, and which API answers a request."""

import base64
import hashlib
import json
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import count
from urllib.parse import parse_qsl

import httpx2

from tests.fake_calendar import FakeCalendars
from tests.fake_calendar_writes import FakeWrites
from tests.fake_google.accounts import Account, recorded_calendars
from tests.fake_google.answers import answer, recording, with_fields
from tests.fake_google.calendar_api import answer_calendar
from tests.fake_google.drive_api import DRIVE_PATHS, answer_drive
from tests.fake_google.gmail_api import GMAIL_HOST, answer_gmail
from tests.fake_google.maps_api import PLACES_HOST, ROUTES_HOST, FakeMaps
from tests.fake_google.people_api import answer_people

PROJECT = "123456789012"
CLIENT_ID = f"{PROJECT}-abc123.apps.googleusercontent.com"
CLIENT_SECRET = "invented-client-secret-51c7"  # noqa: S105
CLIENT = json.dumps({"client_id": CLIENT_ID, "client_secret": CLIENT_SECRET})
CALENDAR_LIST = "https://www.googleapis.com/calendar/v3/users/me/calendarList"
TOKEN_HOST, CALENDAR_HOST, PEOPLE_HOST = "oauth2.googleapis.com", "www.googleapis.com", "people.googleapis.com"
FAR = 4_000_000_000
_APIS = {
    CALENDAR_HOST: ("calendar", answer_calendar),
    PEOPLE_HOST: ("people", answer_people),
    GMAIL_HOST: ("gmail", lambda request, account, granted: answer_gmail(request, account.mail, granted)),
}


@dataclass(frozen=True)
class _Grant:
    """A sign-in: whose, and what was allowed."""

    account: str
    scope: str

    def permissions(self) -> set[str]:
        return {each.rpartition("/")[2] for each in self.scope.split()}


@dataclass(frozen=True)
class _Code:
    grant: _Grant
    asked: dict[str, str]


@dataclass
class FakeGoogle:
    # By their id. One a test only names has the recorded account's calendars
    accounts: defaultdict[str, Account] = field(
        default_factory=lambda: defaultdict(lambda: Account.of(recorded_calendars()))
    )
    # The APIs not switched on in the app's project: `calendar`, `people`, `gmail`, `drive`
    switched_off: set[str] = field(default_factory=set)
    # The calendars whose events don't answer, by id
    unreachable: set[str] = field(default_factory=set)
    # The recording the calendar list answers, None for the calendars themselves
    calendars: str | None = None
    # What Google's token address answers a refresh, None when it works
    refresh_error: str | None = None
    # Seconds a time-limited access lasts
    lasts: int | None = None
    # The calendars' events, for a test in the same process
    events: FakeCalendars = field(init=False)
    # The writes that came, and what a test makes happen around one
    writes: FakeWrites = field(init=False)
    # Places and routes, which take a key and no sign-in
    maps: FakeMaps = field(default_factory=FakeMaps)
    requests: list[httpx2.Request] = field(default_factory=list)
    # Every token and code there ever was
    given: list[str] = field(default_factory=list)
    refreshes: int = 0
    # All that each account ever allowed the app's project, until its access is removed
    _allowed: defaultdict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    # The access and refresh tokens that still work
    _access: dict[str, _Grant] = field(default_factory=dict)
    _refresh: dict[str, _Grant] = field(default_factory=dict)
    _codes: dict[str, _Code] = field(default_factory=dict)
    _numbers: count = field(default_factory=lambda: count(1))

    def __post_init__(self) -> None:
        self.events = FakeCalendars(self.accounts)
        self.writes = FakeWrites(self.events)

    def _new(self, kind: str) -> str:
        self.given.append(f"invented-{kind}-{next(self._numbers)}-9d2e")
        return self.given[-1]

    def consent(self, address: str, account: str, *, without: str | tuple[str, ...] = ()) -> dict[str, str]:
        """You sign in at this address, as this account: what the redirect brings. `without`: permissions unticked."""
        asked = dict(httpx2.URL(address).params)
        scope = " ".join(each for each in asked["scope"].split() if not without or not each.endswith(without))
        if asked.get("include_granted_scopes") == "true":
            # All that was ever allowed, not the last sign-in's alone
            scope = " ".join([scope, *sorted(self._allowed[account] - set(scope.split()))])
        self._allowed[account] |= set(scope.split())
        code = self._new("code")
        self._codes[code] = _Code(_Grant(account, scope), asked)
        return {"state": asked["state"], "code": code, "scope": scope}

    def end_access(self) -> None:
        """Every access token stops working before its time."""
        self._access.clear()

    def end_sign_in(self, account: str) -> None:
        """The account's sign-ins stop working, as when you remove Jess's access at Google."""
        self._allowed.pop(account, None)
        for tokens in (self._access, self._refresh):
            for token in [token for token, grant in tokens.items() if grant.account == account]:
                del tokens[token]

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if str(request.url) == f"https://{TOKEN_HOST}/token":
            return self._token(dict(parse_qsl(request.content.decode())))
        if request.url.host in {PLACES_HOST, ROUTES_HOST}:
            return with_fields(request, self.maps(request))
        return with_fields(request, self._api(request)) if request.url.host in _APIS else httpx2.Response(404)

    def _api(self, request: httpx2.Request) -> httpx2.Response:  # noqa: PLR0911 - one for each kind
        grant = self._access.get(request.headers.get("authorization", "").removeprefix("Bearer "))
        if grant is None:
            return answer("sign_in_refused")
        if request.url.path.startswith(DRIVE_PATHS):
            return self._drive(request, grant)
        api, answer_api = _APIS[request.url.host]
        if api in self.switched_off:
            host = request.url.host
            return _switched_off(host if host in {PEOPLE_HOST, GMAIL_HOST} else "calendar-json.googleapis.com")
        if self.calendars and str(request.url.copy_with(query=None)) == CALENDAR_LIST:
            return answer(self.calendars)
        if any(f"/calendars/{calendar}/events" in request.url.path for calendar in self.unreachable):
            return answer("unavailable")
        if refusal := self.events.refusal(request):
            return refusal
        account, permissions = self.accounts[grant.account], grant.permissions()
        if request.method != "GET" and api != "gmail":
            return self.writes.through(request, lambda: answer_api(request, account, permissions))
        answered = answer_api(request, account, permissions)
        self.events.note(request, answered)
        return answered

    def _drive(self, request: httpx2.Request, grant: _Grant) -> httpx2.Response:
        if "drive" in self.switched_off:
            return _switched_off("drive.googleapis.com")
        return answer_drive(request, self.accounts[grant.account].drive, grant.permissions())

    def _token(self, form: dict[str, str]) -> httpx2.Response:
        if (form["client_id"], form["client_secret"]) != (CLIENT_ID, CLIENT_SECRET):
            return httpx2.Response(401, json={"error": "invalid_client"})
        access = {"access_token": self._new("access"), "expires_in": 3599, "token_type": "Bearer"}
        if form["grant_type"] == "refresh_token":
            self.refreshes += 1
            grant = self._refresh.get(form["refresh_token"])
            if self.refresh_error or grant is None:
                return httpx2.Response(400, json={"error": self.refresh_error or "invalid_grant"})
            self._access[access["access_token"]] = grant
            return httpx2.Response(200, json=access)
        code = self._codes.pop(form["code"], None)
        verifier = hashlib.sha256(form["code_verifier"].encode()).digest()
        if (
            code is None
            or code.asked["code_challenge"] != base64.urlsafe_b64encode(verifier).rstrip(b"=").decode()
            or code.asked["redirect_uri"] != form["redirect_uri"]
        ):
            return httpx2.Response(400, json={"error": "invalid_grant"})
        refresh = self._new("refresh")
        self._access[access["access_token"]] = self._refresh[refresh] = code.grant
        claims = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": code.grant.account, "exp": FAR}
        id_token = f"e30.{base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=')}.signed"
        given = access | {"refresh_token": refresh, "scope": code.grant.scope, "id_token": id_token}
        return httpx2.Response(200, json=given | ({"refresh_token_expires_in": self.lasts} if self.lasts else {}))


def _switched_off(service: str) -> httpx2.Response:
    recorded = recording("api_switched_off")["response"]
    recorded["body"]["error"]["details"][0]["metadata"]["service"] = service
    return httpx2.Response(recorded["status"], headers=recorded["headers"], json=recorded["body"])
