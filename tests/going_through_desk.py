"""What a model says of a source gone through, in its three steps, found in what it was told rather than written by number."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID, uuid7

from sqlalchemy import insert

from jess.commands import Actor
from jess.commands.going_through.starting import go_through
from jess.commands.layer import ChangeSetRow, recording
from jess.commands.mail.polling import poll_mailbox
from jess.db.capture_models import Capture
from jess.db.source_models import SourceRow, SourceSegment
from tests.fake_openrouter import Reply, calls
from tests.mail_sorting_desk import SortingMail

type Said = Callable[[str], Reply]
CARD = "captures.proposals"


@dataclass(frozen=True)
class Found:
    """A topic. `same_as`, `project` and `person` are names: the model picks the short one it was told."""

    excerpt: str
    title: str
    kind: str = "your_task"
    same_as: str | None = None
    project: str | None = None
    person: str | None = None
    # Not in the text
    made_up: bool = False
    more: dict[str, Any] = field(default_factory=dict)
    new_project: str | None = None


def steps(*found: Found) -> list[Reply | int | Said]:
    """The answers of the three calls about one part of a source."""

    def split(told: str) -> Reply:
        topics = []
        for each in found:
            there = re.search(rf"\[(\d+)\] [^\n]*{re.escape(each.excerpt)}", told)
            assert (there is None) == each.made_up, (each.excerpt, told)
            at = int(there[1]) if there else 0
            topics.append({"summary": each.title, "first": at, "last": at, "excerpt": each.excerpt})
        return calls("final_result", topics=topics)

    real = [each for each in found if not each.made_up]

    def sort(told: str) -> Reply:
        assert len(re.findall(r"^Topic \d+, sentences", told, re.MULTILINE)) == len(real), told
        said = [{"number": at, "kind": each.kind, "title": each.title} | each.more for at, each in enumerate(real)]
        return calls("final_result", topics=said)

    def match(told: str) -> Reply:
        said = [
            {
                "number": at,
                "same_as": _ref(told, "I", each.same_as),
                "project": _ref(told, "P", each.project),
                "person": _ref(told, "H", each.person),
                "new_project": each.new_project,
            }
            for at, each in enumerate(real)
        ]
        return calls("final_result", topics=said)

    return [split, sort, match] if real else [split]


def _ref(told: str, letter: str, name: str | None) -> str | None:
    if name is None:
        return None
    there = re.search(rf"^- ({letter}\d+): .*{re.escape(name)}", told, re.MULTILINE)
    assert there is not None, (name, told)
    return there[1]


async def go(desk: SortingMail, *found: Found) -> None:
    """The jobs that are due, with the model's answers."""
    desk.models.answers = steps(*found)
    await desk.work()
    assert desk.models.answers == []


async def add_file(desk: SortingMail, name: str, words: str, *found: Found, added_to: UUID | None = None) -> UUID:
    """A file of one passage, gone through. `added_to`: the project you gave with it."""
    source_id = uuid7()
    async with desk.session() as session:
        row = {"id": source_id, "user_id": desk.user, "sha256": "a" * 64, "name": name, "state": "ready"}
        await session.execute(insert(SourceRow).values(**row, media_type="text/plain", size_bytes=len(words)))
        passage = {"id": uuid7(), "user_id": desk.user, "source_id": source_id, "position": 0, "label": ""}
        await session.execute(insert(SourceSegment).values(**passage, start=0, end=len(words), text=words))
        if added_to is not None:
            capture = {"id": uuid7(), "user_id": desk.user, "source": "file", "outside": True, "state": "sorted"}
            async with recording(session, ChangeSetRow(actor=Actor.YOU, summary="Added")):
                await session.execute(insert(Capture).values(**capture, source_id=source_id, project_id=added_to))
        await go_through(session, source_id)
    await go(desk, *found)
    return source_id


async def label(desk: SortingMail, email_id: str) -> None:
    """You put "Jess" on it, and the mailbox is read."""
    desk.box.move(email_id, add=next(each for each, name in desk.box.labels.items() if name == "Jess"))
    async with desk.session() as session:
        await poll_mailbox(session, desk.jess.secrets, desk.account, desk.now)
