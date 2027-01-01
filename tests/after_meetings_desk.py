"""Meetings that end, with notes that come later: in the Drive of their account, or in an invented service that takes notes."""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid7

from jess.commands.after_meetings.in_routines import PART
from jess.commands.after_meetings.in_the_wrap import PART as IN_THE_WRAP
from jess.commands.items.common import Preset
from jess.commands.routines.kinds import Moment, NoSettings, PartRow
from jess.commands.routines.watching import watch_events
from jess.commands.runs.starting import claim_due_wakes
from jess.jobs import Work
from jess.tools.executor import call_tool
from tests.brain_desk import ok
from tests.conftest import write_headers
from tests.effect_desk import EffectDesk, Things
from tests.fake_google.drive_api import FakeDrive
from tests.fake_mcp import ADDRESS, FakeMcp
from tests.fake_openrouter import Reply, calls, calls_all
from tests.going_through_desk import CARD, Found, steps
from tests.items import item
from tests.mail_sorting_desk import ACCOUNT, SortingMail
from tests.meeting_notes_desk import Noting
from tests.routine_desk import UP, built_in

ADA = "ada@example.com"
DOCUMENT = "application/vnd.google-apps.document"
WORDS = "Ada will order the tiles by Friday.\nThe gardener wants a call before spring."
# The two projects that the words are about
ABOUT = (
    Found("order the tiles", "Order the tiles", project="Kitchen"),
    Found("gardener wants a call", "Call the gardener", project="Garden"),
)
LIST = {
    "name": "list_meetings",
    "title": "List meetings",
    "description": "The meetings of a day.",
    "inputSchema": {"type": "object", "properties": {"day": {"type": "string"}}, "required": ["day"]},
    "annotations": {"readOnlyHint": True},
}
OPEN = LIST | {
    "name": "open_notes",
    "title": "Open notes",
    "description": "The notes of a meeting.",
    "inputSchema": {"type": "object", "properties": {"id": {"type": "string"}}, "required": ["id"]},
}
FIND = LIST | {
    "name": "search_by_words",
    "title": "Search",
    "description": "Find notes by words.",
    "inputSchema": OPEN["inputSchema"],
}


def _id(meeting: str) -> str:
    """As Google makes them: letters alone."""
    return "".join(each for each in meeting.lower() if each.isalnum())


def note_taker() -> FakeMcp:
    return FakeMcp(lets="anyone", tools={each["name"]: each for each in (LIST, OPEN, FIND)})


@dataclass
class AfterMeetings:
    """`desk.now` begins at noon; a meeting of `ends` ends then."""

    desk: SortingMail
    server: FakeMcp
    noting: Noting = field(init=False)

    def __post_init__(self) -> None:
        self.noting = Noting(self.desk)

    @property
    def drive(self) -> FakeDrive:
        return self.desk.jess.google.accounts[ACCOUNT].drive

    async def write(self, method: str, path: str, body: Any = None) -> Any:  # noqa: ANN401
        headers = write_headers() | {"Idempotency-Key": str(uuid7())}
        return ok(await self.desk.jess.api.request(method, f"/api{path}", json=body, headers=headers))

    async def projects(self) -> None:
        async with self.desk.session() as session:
            for name in ("Kitchen", "Garden"):
                await item(session, name, preset=Preset.PROJECT, space_id=self.desk.jess.space)

    async def let_see_drive(self) -> None:
        await self.write(
            "PUT", f"/connections/{self.desk.account}/drive", {"sees": "meet", "write": False, "folders": []}
        )
        await self.desk.jess.sign_in(str(self.desk.account), ACCOUNT)

    async def connect(self, name: str = "Notetaker", *, links_only: bool = False) -> str:
        body = {"name": name, "address": ADDRESS, "space_id": str(self.desk.jess.space), "way": "open"}
        server_id = (await self.write("POST", "/mcp/servers", body | {"links_only": links_only}))["value"]["id"]
        await self.write("POST", f"/mcp/servers/{server_id}/try")
        return server_id

    async def ask(self, *services: str, **event: Any) -> dict[str, Any]:  # noqa: ANN401
        """You ask once, and the routine is on once it was tried."""
        schedule = {"kind": "when_happens", "event": {"on": "meeting_ended"} | event}
        body = {"name": "Notes", "schedule": schedule, "parts": [built_in(PART, services=list(services))]}
        routine = (await self.write("POST", "/routines", body))["value"]
        await self.write("POST", f"/automations/routines/{routine['runs_as']}/run-now")
        await self.desk.work()
        return routine

    async def end(self, name: str, *, with_: tuple[str, ...] = (ADA,), **more: Any) -> None:  # noqa: ANN401
        """It ended at noon, and its routine starts."""
        await self.noting.meet(name, with_=with_, hour=11, id=_id(name), **more)
        await self.start()

    async def cancel(self, name: str) -> None:
        await self.noting.meet(name, hour=11, id=_id(name), status="cancelled")

    async def start(self) -> None:
        async with self.desk.session() as session:
            await watch_events(session, self.desk.now)
            await claim_due_wakes(session, self.desk.now, UP)
        await self.desk.work()

    async def attach(self, meeting: str, file_id: str, words: str, name: str = "Notes") -> None:
        """Its app adds a file to the event, now."""
        self.drive.put(file_id, name, kind=DOCUMENT, content=words.encode(), byMeet=True)
        self.drive.files[file_id]["modifiedTime"] = self.desk.now.isoformat().replace("+00:00", "Z")
        await self.noting.meet(
            meeting, with_=(ADA,), hour=11, id=_id(meeting), attachments=[{"fileId": file_id, "title": name}]
        )

    async def later(self, *answers: Any, minutes: int = 0) -> None:  # noqa: ANN401
        """That long after, with what the models say in turn. Whatever isn't due yet does nothing."""
        self.desk.now += timedelta(minutes=minutes)
        self.desk.models.answers = list(answers)
        await self.desk.run(
            "UPDATE procrastinate_jobs SET scheduled_at = now() WHERE status = 'todo' AND scheduled_at <= :at",
            at=self.desk.now,
        )
        await self.desk.work()
        assert self.desk.models.answers == []

    def takes(self, *steps_: tuple[str, dict[str, Any]], **said: Any) -> list[Any]:  # noqa: ANN401
        """The run in the service: the tools it calls, then what it says. The last call has the notes."""

        def tool(name: str) -> str:
            offered = [each["function"]["name"] for each in json.loads(self.desk.models.calls[-1].content)["tools"]]
            return next(each for each in offered if name in each)

        def use(name: str, given: dict[str, Any]) -> Any:  # noqa: ANN401
            return lambda _: calls(tool(name), **given)

        def end(_: str) -> Reply:
            its = {"tool": tool(steps_[-1][0]), "arguments": steps_[-1][1]} if said.get("title") else {}
            return calls_all(("final_result", its | said))

        return [*(use(name, given) for name, given in steps_), end]

    def in_service(
        self, title: str = "Kitchen and garden", people: tuple[str, ...] = (ADA,), when: str = ""
    ) -> list[Any]:
        """It lists the day's meetings and opens the notes of one."""
        when = when or self.starts()
        listed = {"id": "m1", "title": title, "started": when, "people": list(people)}
        self.server.answers["list_meetings"] = json.dumps([listed])
        day = when[:10]
        found = {"title": title, "when": when, "people": list(people)}
        return self.takes(("list_meetings", {"day": day}), ("open_notes", {"id": "m1"}), **found)

    def starts(self) -> str:
        return self.desk.now.replace(hour=11, minute=0).isoformat()

    async def searches(self) -> list[tuple[str, str]]:
        return [tuple(each) for each in await self.desk.run("SELECT title, state FROM notes_searches ORDER BY id")]

    async def wrap(self) -> Sequence[PartRow]:
        """Those that the evening wrap tells of."""
        moment = Moment(self.desk.now, None)
        async with self.desk.session() as session:
            assert IN_THE_WRAP.of_run is not None
            return await IN_THE_WRAP.of_run(session, NoSettings(), moment)

    async def read_source(self, source_id: UUID) -> str:
        """What a chat reads of it."""
        work = Work(self.desk.database, self.desk.user)
        desk = EffectDesk(work, self.desk.jess.secrets, Things(), self.desk.models, self.desk.jess.space, uuid7())
        async with desk.run("chat", said="What did we say?") as held:
            answered = await call_tool(held, "read_source", {"source_id": str(source_id)})
        return json.dumps(answered.content)

    async def cards(self) -> list[dict[str, Any]]:
        return await self.desk.cards(CARD)

    async def things(self) -> list[tuple[str, str | None]]:
        """What the only card shows: each thing, and its project."""
        capture_id = (await self.desk.run("SELECT id FROM captures")).scalar_one()
        review = ok(await self.desk.jess.api.get(f"/api/captures/{capture_id}/review"))
        names = {str(each.id): each.title for each in await self.desk.run("SELECT id, title FROM items")}
        return [(each["reading"]["title"], names.get(str(each["project_id"]))) for each in review["things"]]


def picks(*notes: int) -> Reply:
    """Which of the files attached are notes."""
    return calls("final_result", notes=list(notes))


def about() -> list[Any]:
    return steps(*ABOUT)


def no_projects() -> list[Any]:
    return steps(*(Found(each.excerpt, each.title) for each in ABOUT))
