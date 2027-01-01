"""
The notes of a meeting in a connected service (tech §5.2), with no code for any one of them.

A run of its own has the tools of that service that read, and nothing else. It says which answer holds the notes, and
what they say of the meeting; code takes the text from that answer and holds it to the event (`matching`).
"""

from collections.abc import Callable
from uuid import UUID

from pydantic import BaseModel

from jess.commands.after_meetings.found import Looked, Notes
from jess.commands.after_meetings.matching import NotesSaid, is_of
from jess.commands.after_meetings.meetings import Meeting
from jess.commands.going_through.meeting_text import call_named, text_of
from jess.commands.mcp.views import read_server_row
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun, RunKind
from jess.commands.runs.one_service import OneService, ServiceSaid

# Few, as some services take few calls an hour
_REQUESTS, _SECONDS = 8, 300


class ServiceLook(BaseModel):
    """What is kept with the run: never the notes."""

    found: bool
    wait_minutes: int


async def look_in_service(held: HeldRun, server_id: UUID, meeting: Meeting) -> Looked:
    """Raises a `CommandError` when the run gave nothing."""
    from jess.agents.prompts import prompt  # noqa: PLC0415 - the agents use the commands
    from jess.agents.sub_runs import SubTask, in_sub_run  # noqa: PLC0415
    from jess.tools.grants import grants_for  # noqa: PLC0415 - tools use the commands

    async with held.record.transaction() as session:
        server = await read_server_row(session, server_id)
    given, taken = OneService(server_id), list[ServiceSaid]()

    def prepare(finder: HeldRun) -> None:
        finder.service = given

    task = SubTask(
        Role.CLASSIFIER,
        prompt("find-meeting-notes", "Jess"),
        _about(meeting, held.mark),
        NotesSaid,
        grants_for(RunKind.AGENT, "notes_finder"),
        _held_to(meeting, given, taken),
        prepare,
        most_requests=_REQUESTS,
        most_seconds=_SECONDS,
    )
    said = await in_sub_run(held, task)
    if not taken:
        return Looked(wait_minutes=said.wait_minutes)
    (answer,) = taken
    named = call_named(answer.name, answer.arguments)
    copied = not server.links_only
    text = text_of(answer.text)
    return Looked(Notes(server_id, named, meeting.title, None, server.space_id, text, copied=copied))


def _held_to(
    meeting: Meeting, given: OneService, taken: list[ServiceSaid]
) -> Callable[[HeldRun, NotesSaid], ServiceLook]:
    def held_to(_: HeldRun, said: NotesSaid) -> ServiceLook:
        its = [each for each in given.answers if each.tool == said.tool and each.arguments == said.arguments]
        # An app may answer with empty notes while it still writes them
        if its and text_of(its[-1].text).strip() and is_of(said, [each.text for each in given.answers], meeting):
            taken.append(its[-1])
        return ServiceLook(found=bool(taken), wait_minutes=said.wait_minutes or 0)

    return held_to


def _about(meeting: Meeting, mark: str) -> str:
    """The guests' addresses and their names as you know them. The title may be someone else's words."""
    from jess.outside.markers import marked  # noqa: PLC0415 - as above

    starts, ends = (each.astimezone(meeting.zone) for each in (meeting.starts_at, meeting.ends_at))
    title = marked(meeting.title, mark) if meeting.untrusted else meeting.title
    people = [f"{name} ({address})" if name else address for address, name in meeting.others.items()]
    return "\n".join(
        (
            f"The meeting: {title}",
            f"It was on {starts:%A %Y-%m-%d}, from {starts:%H:%M} to {ends:%H:%M} ({starts.isoformat()} to {ends.isoformat()}).",
            f"With: {', '.join(people[:20])}",
        )
    )
