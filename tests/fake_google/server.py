"""
The fake Google over HTTP, for the end-to-end tests' stack (tests/e2e/compose.yaml).

One address answers for all of Google, by the `Host` of the request: `secrets` keeps Google's own there
(`jess_secrets.elsewhere`). Under any other host are the sign-in page, which the browser opens, and `/control`,
where a test says what happens at Google (docs/guides/frontend.md, End-to-end journeys).
"""

from html import escape
from urllib.parse import parse_qs

import httpx2
from fastapi import APIRouter, FastAPI, Request, Response, status
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, PositiveInt

from tests.fake_google.accounts import Account, recorded_calendars
from tests.fake_google.google import CALENDAR_HOST, GMAIL_HOST, PEOPLE_HOST, TOKEN_HOST, FakeGoogle
from tests.fake_google.maps_api import PLACES_HOST, ROUTES_HOST
from tests.fake_google.synced import Item

GOOGLE_HOSTS = frozenset({TOKEN_HOST, CALENDAR_HOST, PEOPLE_HOST, GMAIL_HOST, PLACES_HOST, ROUTES_HOST})
SIGN_IN_PATH = "/o/oauth2/v2/auth"
# The recorded account, there from the start
FIRST_ACCOUNT = "1001"

controls = APIRouter(prefix="/control")


class Switches(BaseModel):
    """What doesn't work at Google. Each one replaces what it was; one left out stays."""

    model_config = ConfigDict(extra="forbid")
    # The APIs switched off in the app's project: `calendar`, `people`, `gmail`, `drive`
    switched_off: set[str] | None = None
    # The calendars whose events don't answer, by id
    unreachable: set[str] | None = None
    # Seconds the next sign-ins last, 0 for good
    lasts: int | None = None


class NewAccount(BaseModel):
    """An account: its entries of the calendar list, the recorded ones unless given."""

    model_config = ConfigDict(extra="forbid")
    calendars: list[Item] | None = None


class NewEmail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str
    text: str
    sender: str = "Marta Example <marta@example.com>"
    labels: tuple[str, ...] = ("INBOX", "UNREAD")
    thread: str | None = None


class NewFile(BaseModel):
    """A file in Drive, or a folder. `more`: other fields, as Google names them."""

    model_config = ConfigDict(extra="forbid")
    name: str
    kind: str = "text/plain"
    text: str = ""
    parents: tuple[str, ...] = ("root",)
    more: Item = {}


class DaysPassed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    days: PositiveInt


class NewPlace(BaseModel):
    """A place Google Maps finds by its name and street. Home is at 50.85, 4.35 (`maps_api`)."""

    model_config = ConfigDict(extra="forbid")
    name: str
    street: str
    latitude: float
    longitude: float


def _fresh() -> FakeGoogle:
    google = FakeGoogle()
    google.accounts[FIRST_ACCOUNT] = Account.of(recorded_calendars())
    return google


def create_app() -> FastAPI:
    app = FastAPI(title="A fake Google", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.google = _fresh()

    @app.middleware("http")
    async def _by_host(request: Request, call_next) -> Response:  # noqa: ANN001 - Starlette's own
        if request.url.hostname not in GOOGLE_HOSTS:
            return await call_next(request)
        path, query = request.scope["raw_path"].decode("ascii"), request.scope["query_string"].decode("ascii")
        address = f"https://{request.url.hostname}{path}" + (f"?{query}" if query else "")
        asked = httpx2.Request(request.method, address, headers=request.headers.raw, content=await request.body())
        answered = _google(request)(asked)
        kept = {name: value for name, value in answered.headers.items() if name != "content-length"}
        return Response(answered.content, answered.status_code, kept)

    @app.get("/health")
    def health() -> str:
        return "ok"

    _add_sign_in(app)
    app.include_router(controls)
    return app


def _google(request: Request) -> FakeGoogle:
    return request.app.state.google


def _add_sign_in(app: FastAPI) -> None:
    @app.get(SIGN_IN_PATH)
    def choose(request: Request) -> HTMLResponse:
        """Every account, and every permission asked for, ticked."""
        accounts = "".join(
            f'<button name="account" value="{escape(each)}">{escape(account.address or each)}</button>'
            for each, account in _google(request).accounts.items()
        )
        permissions = "".join(
            f'<label><input type="checkbox" name="allowed" value="{escape(scope)}" checked>{escape(scope)}</label><br>'
            for scope in request.query_params["scope"].split()
        )
        return HTMLResponse(
            f"<!doctype html><title>Sign in to the fake Google</title><h1>Sign in to the fake Google</h1>"
            f'<form method="post">{permissions}{accounts}<button name="cancel" value="yes">Cancel</button></form>'
        )

    @app.post(SIGN_IN_PATH)
    async def sign_in(request: Request) -> RedirectResponse:
        chosen = parse_qs((await request.body()).decode())
        asked = request.query_params
        if "cancel" in chosen:
            brought = {"state": asked["state"], "error": "access_denied"}
        else:
            unticked = tuple(set(asked["scope"].split()) - set(chosen.get("allowed", [])))
            brought = _google(request).consent(str(request.url), chosen["account"][0], without=unticked)
        return RedirectResponse(str(httpx2.URL(asked["redirect_uri"], params=brought)), status.HTTP_303_SEE_OTHER)


@controls.post("/reset", status_code=status.HTTP_204_NO_CONTENT)
def reset(request: Request) -> None:
    """Google as it is at the start."""
    request.app.state.google = _fresh()


@controls.patch("/switches", status_code=status.HTTP_204_NO_CONTENT)
def switch(request: Request, body: Switches) -> None:
    for name, value in body.model_dump(exclude_none=True).items():
        setattr(_google(request), name, value)


@controls.put("/accounts/{account}", status_code=status.HTTP_204_NO_CONTENT)
def add_account(request: Request, account: str, body: NewAccount) -> None:
    calendars = recorded_calendars() if body.calendars is None else body.calendars
    _google(request).accounts[account] = Account.of(calendars)


@controls.post("/accounts/{account}/end-sign-in", status_code=status.HTTP_204_NO_CONTENT)
def end_sign_in(request: Request, account: str) -> None:
    _google(request).end_sign_in(account)


@controls.post("/accounts/{account}/expire-sync-tokens", status_code=status.HTTP_204_NO_CONTENT)
def expire_sync_tokens(request: Request, account: str) -> None:
    _google(request).accounts[account].expire_sync_tokens()


@controls.get("/accounts/{account}/calendars/{calendar}/events")
def list_events(request: Request, account: str, calendar: str) -> list[Item]:
    """What the calendar holds now, whole, without what was deleted."""
    events = _google(request).accounts[account].events(calendar).all()
    return [each for each in events if each["status"] != "cancelled"]


@controls.put("/accounts/{account}/calendars/{calendar}/events/{event}", status_code=status.HTTP_204_NO_CONTENT)
def put_event(request: Request, account: str, calendar: str, event: str, body: Item) -> None:
    _google(request).accounts[account].put_event(calendar, event, body)


@controls.delete("/accounts/{account}/calendars/{calendar}/events/{event}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(request: Request, account: str, calendar: str, event: str) -> None:
    _google(request).accounts[account].delete_event(calendar, event)


@controls.put("/accounts/{account}/contacts/{contact}", status_code=status.HTTP_204_NO_CONTENT)
def put_contact(request: Request, account: str, contact: str, body: Item) -> None:
    _google(request).accounts[account].put_contact(contact, body)


@controls.delete("/accounts/{account}/contacts/{contact}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contact(request: Request, account: str, contact: str) -> None:
    _google(request).accounts[account].delete_contact(contact)


@controls.post("/accounts/{account}/emails")
def receive_email(request: Request, account: str, body: NewEmail) -> str:
    """An email arrives, or with the label `SENT`, you sent it. Its id."""
    return _google(request).accounts[account].mail.receive(**body.model_dump())


@controls.post("/accounts/{account}/pass-days", status_code=status.HTTP_204_NO_CONTENT)
def pass_days(request: Request, account: str, body: DaysPassed) -> None:
    """Days go by with no new email: all those there are older."""
    _google(request).accounts[account].mail.pass_days(body.days)


@controls.put("/accounts/{account}/files/{file}", status_code=status.HTTP_204_NO_CONTENT)
def put_file(request: Request, account: str, file: str, body: NewFile) -> None:
    drive = _google(request).accounts[account].drive
    drive.put(file, body.name, kind=body.kind, content=body.text.encode(), parents=body.parents, **body.more)


@controls.get("/accounts/{account}/drafts")
def list_drafts(request: Request, account: str) -> list[Item]:
    mail = _google(request).accounts[account].mail
    return [{"id": draft, "message": mail.messages[message]} for draft, message in mail.drafts.items()]


@controls.get("/accounts/{account}/sent")
def list_sent(request: Request, account: str) -> list[Item]:
    """What is in Sent, the oldest first."""
    messages = _google(request).accounts[account].mail.messages.values()
    return [each for each in messages if "SENT" in each["labelIds"]]


@controls.put("/places/{place}", status_code=status.HTTP_204_NO_CONTENT)
def put_place(request: Request, place: str, body: NewPlace) -> None:
    location = {"latitude": body.latitude, "longitude": body.longitude}
    found = {"id": place, "name": body.name, "street": body.street, "kinds": [], "location": location}
    maps = _google(request).maps
    maps.places = [*(each for each in maps.places if each["id"] != place), found]
