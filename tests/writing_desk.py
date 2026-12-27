"""How you write, for its tests: the page through the API, emails you sent, and a row in each of its tables."""

from datetime import timedelta
from typing import Any
from uuid import UUID, uuid7

from httpx2 import AsyncClient
from sqlalchemy import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.chat.interview import open_interview
from jess.commands.writing.interviews import Topic, note_asked
from jess.commands.writing.page import EVERYWHERE
from jess.db.user import require_user
from jess.db.writing_models import WritingCorrectedDraft, WritingCorrection
from tests.brain_desk import ok
from tests.conftest import write_headers
from tests.mail_sorting_desk import SortingMail

YOU = "Alex Example <alex.example@gmail.com>"


async def fill_writing(session: AsyncSession) -> None:
    opened = await open_interview(session)
    await note_asked(session, opened.interview.id, Topic.GREETING, "Everywhere", uuid7())
    user, correction = {"user_id": await require_user(session)}, uuid7()
    await session.execute(insert(WritingCorrection).values(id=correction, **user, part_id=EVERYWHERE, line="Thanks,"))
    of_draft = {"correction_id": correction, "draft": "1"}
    await session.execute(insert(WritingCorrectedDraft).values(id=uuid7(), **user, **of_draft))


async def page(api: AsyncClient) -> list[dict[str, Any]]:
    return ok(await api.get("/api/writing"))["parts"]


async def write(api: AsyncClient, method: str, route: str, **body: Any) -> Any:  # noqa: ANN401
    return await api.request(method, f"/api/writing{route}", json=body, headers=write_headers())


async def add_part(api: AsyncClient, name: str, text: str, **about: Any) -> UUID:  # noqa: ANN401
    added = ok(await write(api, "POST", "/parts", name=name, text=text, **about))
    return UUID(added["value"]["parts"][-1]["id"])


def send(desk: SortingMail, to: str, text: str, *, days_ago: int = 1, **headers: str) -> str:
    """An email you sent before now."""
    given = {"From": YOU, "To": to} | headers
    return desk.box.receive("Hello", text, labels=("SENT",), at=desk.now - timedelta(days=days_ago), headers=given)
