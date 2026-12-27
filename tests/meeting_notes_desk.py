"""Meetings with other people in the calendar of an account with mail, and the routine of their notes run at the desk's time."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from jess.commands.calendars.syncing import sync_accounts
from jess.commands.meeting_notes.routine import ROUTINE
from jess.commands.runs.registry import Outcome
from jess.commands.series import clock
from tests.fake_calendar import ME, event
from tests.fake_openrouter import Reply, calls
from tests.mail_sorting_desk import SortingMail


def notes(about: list[tuple[str, int]] | None = None, still_open: list[tuple[str, int]] | None = None) -> Reply:
    """What the model says, each line with the number of its source: 0 is the event."""
    about_, open_ = ([{"text": text, "source": at} for text, at in each or []] for each in (about, still_open))
    return calls("final_result", about=about_, open=open_)


@dataclass
class Noting:
    """At noon on the desk's day, UTC, unless `desk.now` says otherwise."""

    desk: SortingMail

    def __post_init__(self) -> None:
        self.desk.monkeypatch.setattr(clock, "now", lambda: self.desk.now)

    async def sync(self) -> None:
        async with self.desk.session() as session:
            await sync_accounts(session, self.desk.jess.secrets, [self.desk.account], self.desk.now)

    async def meet(self, name: str, *, with_: tuple[str, ...] = (), hour: int = 15, **more: Any) -> None:  # noqa: ANN401
        """Of the desk's day, for an hour, in the calendar's copy. Again: it changed."""
        at = self.desk.now.replace(hour=hour, minute=0)
        guests = {"attendees": [{"email": ME, "self": True}, *({"email": each} for each in with_)]} if with_ else {}
        again = {
            "etag": f'"{name}-{hour}-{len(with_)}-{len(str(more))}"',
            "htmlLink": f"https://calendar.google.com/{name}",
        }
        kept = event(name, at.isoformat(), (at + timedelta(hours=1)).isoformat(), **guests | again | more)
        self.desk.jess.google.events.put(ME, kept)
        await self.sync()

    async def wake(self, *answers: Reply | int) -> Outcome:
        """The routine's script, then its run. `answers`: the model's, one for each call."""
        self.desk.models.answers = list(answers)
        async with self.desk.session() as session:
            outcome = await ROUTINE.script(session)
        await self.desk.work()
        assert self.desk.models.answers == []
        return outcome

    async def period(self) -> dict[str, Any]:
        day: datetime = self.desk.now.replace(hour=0, minute=0)
        asked = {"starts_at": day.isoformat(), "ends_at": (day + timedelta(days=2)).isoformat()}
        answer = await self.desk.jess.api.get("/api/calendar/events", params=asked)
        assert answer.status_code == 200, answer.text
        return answer.json()

    async def notes(self, name: str) -> dict[str, Any] | None:
        """As the API gives them with the event."""
        (found,) = [each for each in (await self.period())["events"] if each["title"] == name]
        return found["notes"]
