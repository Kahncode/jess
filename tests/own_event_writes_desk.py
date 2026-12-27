"""Your own events at a fake Google, and what `secrets` lets out to them, for a test."""

import base64
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from shared.calendar_contract import EventChange, EventTime, OwnEventAction, event_target
from shared.effect_contract import Claim, Grant
from shared.sign_in_contract import SignedInAccount
from tests.fake_calendar import ME, SAM, event
from tests.fake_calendar_writes import entry
from tests.google_bench import USER, Bench

__all__ = ["API", "EVERYBODY", "ME", "SAM", "USER", "Desk", "writes_desk"]

API = "https://www.googleapis.com/calendar/v3/calendars"
WORK, SHARED = "work1@group.calendar.google.com", "shared1@group.calendar.google.com"
SPACE = uuid.uuid7()
START, END = datetime(2027, 1, 4, 16, tzinfo=UTC), datetime(2027, 1, 4, 17, tzinfo=UTC)
TIMES = {"start": {"dateTime": "2027-01-04T16:00:00Z"}, "end": {"dateTime": "2027-01-04T17:00:00Z"}}
MOVED = EventChange(starts=EventTime(at=START), ends=EventTime(at=END))
NOBODY, EVERYBODY = "sendUpdates=none", "sendUpdates=all"
MOVE, WITH_GUESTS = OwnEventAction.MOVE, OwnEventAction.MOVE_WITH_GUESTS


@dataclass
class Desk:
    bench: Bench
    account: SignedInAccount

    def version(self, event_id: str, calendar: str = ME) -> str:
        return self.bench.google.events.kept(calendar)[event_id]["etag"]

    def claim(self, event_id: str, calendar: str = "primary", **given: Any) -> Claim:  # noqa: ANN401
        """A move of this event, for a run that answers you."""
        says = {
            "action": MOVE,
            "space": SPACE,
            "target": event_target(calendar, event_id),
            "version": self.version(event_id, ME if calendar == "primary" else calendar),
            "digest": "0" * 64,
            "event": MOVED,
            "reaches_others": False,
            "undoable": True,
            "tainted": False,
            "answers_you": False,
        }
        return Claim.model_validate(says | given)

    async def yes(self, claim: Claim, **other: Any) -> Claim:  # noqa: ANN401
        """The same claim, with a grant for it, or for something other."""
        now = datetime.now(UTC)
        same = {name: getattr(claim, name) for name in ("action", "digest", "target", "version", "event")}
        grant = Grant.model_validate(
            {"id": uuid.uuid7(), "user": USER, "connection": self.account.connection}
            | same
            | {"expires_at": now + timedelta(hours=1)}
            | other
        )
        await self.bench.broker.keep_grant(grant)
        return claim.model_copy(update={"grant": grant.id})

    async def move(self, event_id: str, claim: Claim | None, calendar: str = "primary", said: str = NOBODY) -> int:
        return await self.send("PATCH", event_id, claim, TIMES, calendar=calendar, said=said)

    async def send(  # noqa: PLR0913 - a request's parts
        self,
        method: str,
        event_id: str,
        claim: Claim | None,
        body: dict[str, Any] | None = None,
        *,
        calendar: str = "primary",
        said: str = NOBODY,
    ) -> int:
        etag = self.version(event_id, ME if calendar == "primary" else calendar)
        given = {
            "method": method,
            "url": f"{API}/{calendar}/events/{event_id}?{said}",
            "headers": {"If-Match": etag},
            "body": base64.b64encode(json.dumps(body).encode() if body else b""),
        }
        return await self.bench.send(self.account, **given, effect=claim)

    @property
    def sent(self) -> int:
        return len(self.bench.google.writes.writes)


async def writes_desk(folder: Path) -> Desk:
    bench = Bench(Vault.open(folder / "vault.db", new_key()))
    account = await bench.signed_in("1001")
    calendars = bench.google.accounts["1001"].calendars
    calendars.put(WORK, entry(WORK, "Work"))
    calendars.put(SHARED, entry(SHARED, "Team", role="writer"))
    when = ("2027-01-04T09:00:00Z", "2027-01-04T10:00:00Z")
    guests = [{"email": ME}, {"email": "Sam@example.org"}]
    others = {"email": SAM}
    bench.google.events.put(
        ME,
        event("dentist", *when),
        event("other", *when),
        event("review", *when, attendees=guests),
        event("theirs", *when, organizer=others, creator=others),
        event("blurred", *when, attendees=guests[:1], attendeesOmitted=True),
    )
    for calendar in (WORK, SHARED):
        bench.google.events.put(calendar, event("dentist", *when, organizer={"email": calendar}))
    return Desk(bench, account)
