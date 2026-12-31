"""
Keeping what comes out of a part of your own on a page of the brain (features §10, tech §3.13).

- On a page with parts marked for Jess (`jess.commands.brain.marks`), it writes in one of them, and nowhere else.
- On a page without any, it adds a line to its history.
- From a template, each time or each week gets a copy of its own, made when the first thing is kept, beside the template.

After reading someone else's words, what a run writes says so, as a claim does: whoever reads the page is told.
"""

import uuid
from collections.abc import Collection
from datetime import date, timedelta
from typing import Annotated, Self
from uuid import UUID

from pydantic import StringConstraints
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.identity import with_id
from jess.commands.brain.in_runs import run_at_work
from jess.commands.brain.known import Confidence, Known
from jess.commands.brain.marks import NoSuchPlaceError, places, written_in
from jess.commands.brain.named import has_row
from jess.commands.brain.page import HISTORY, Page, one_line
from jess.commands.brain.pages import BrainCommand, example_page, read_content
from jess.commands.brain.paths import SUFFIX, folder_of, name_of, page_path, same_name
from jess.commands.brain.recorded import brain_files, in_files, today, write_page
from jess.commands.layer import Actor, CommandError, Done, execute
from jess.commands.routines.commands import AddRoutine
from jess.commands.routines.schedule import Follows, FollowsHours
from jess.commands.routines.spec import KeptOn, OwnPart, RoutinePartSpec, RoutineSpec
from jess.db.brain_models import BrainPage
from jess.db.routine_models import RoutineRunPart

KeptText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=10_000, pattern=r"^[^\x00]*$")
]
_WHAT_IT_READ = "what I read for this"


class NoPageError(CommandError):
    code = "no_page"

    def __init__(self) -> None:
        super().__init__("This part isn't kept on a page")


class TemplateGoneError(CommandError):
    code = "template_gone"

    def __init__(self) -> None:
        super().__init__("The page this part is kept on is gone: it is chosen again on the routine's page")


async def _path_of(session: AsyncSession, page_id: UUID | None) -> str | None:
    return (await session.execute(select(BrainPage.path).where(BrainPage.id == page_id))).scalar_one_or_none()


async def page_to_keep_on(session: AsyncSession, shown: RoutineRunPart) -> str | None:
    """The page it writes on now, or the template of the one it will. None: it is kept nowhere, or the page is gone."""
    return await _path_of(session, shown.page_id) or await _path_of(session, shown.template_id)


class KeepInRoutine(BrainCommand[str]):
    """Keep a text for a part of a routine's run. Its value: the path of the page."""

    command = "routines.keep"
    # The part as its run has it, given by code
    shown_id: UUID
    text: KeptText
    # The name of the marked part it goes in; None on a page that has none
    place: str | None = None

    async def apply(self, session: AsyncSession) -> Done[str]:
        query = select(RoutineRunPart).where(RoutineRunPart.id == self.shown_id).with_for_update()
        shown = (await session.execute(query.execution_options(populate_existing=True))).scalar_one()
        if shown.template_id is None:
            raise NoPageError
        on = await today(session)
        path, was, page = await self._page(session, shown, on)
        marked = places(page)
        text = await self._said(session, on)
        if marked:
            if self.place is None:
                raise NoSuchPlaceError(marked)
            page = written_in(page, self.place, text)
        else:
            page = page.adding(HISTORY, f"- {one_line(text)}")
        summary = f'Kept "{shown.name}" on the page "{name_of(path)}"'
        await write_page(session, path, was, page, summary)
        page_id = (await session.execute(select(BrainPage.id).where(BrainPage.path == path))).scalar_one()
        if page_id != shown.page_id:
            # The week is that of the page: going on with it later doesn't make it another week's
            noted = update(RoutineRunPart).where(RoutineRunPart.id == shown.id)
            await session.execute(noted.values(page_id=page_id, page_week=_monday(on)))
        return Done(summary, path)

    async def _said(self, session: AsyncSession, on: date) -> str:
        run = await run_at_work(session)
        if run is None or not run.tainted:
            return self.text
        return f"{self.text} {Known(Confidence.CLAIMED, _WHAT_IT_READ, on)}"

    async def _page(self, session: AsyncSession, shown: RoutineRunPart, on: date) -> tuple[str, bytes | None, Page]:
        """Where it goes, as it is now, and the page to write in: a new copy of the template has nothing before it."""
        template = await _path_of(session, shown.template_id)
        path = template if shown.new_page is None else await _path_of(session, await _copy_of(session, shown, on))
        if path is not None:
            content = await read_content(session, path)
            return path, content, Page.read(content or b"")
        if template is None:
            raise TemplateGoneError
        page = with_id(Page.read(await read_content(session, template) or b""), None)
        path = _new_path(template, shown.new_page, on, await in_files(brain_files(session).pages))
        return path, None, with_id(page, uuid.uuid7()) if has_row(path) else page

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.routines.rows import get_routine  # noqa: PLC0415
        from jess.commands.routines.running import run_parts  # noqa: PLC0415 - which queues runs that keep
        from jess.commands.runs.starting import start_run  # noqa: PLC0415
        from jess.db.fencing import Fence, fenced  # noqa: PLC0415

        text = "My words.\n\n<!-- jess: mood -->\n<!-- /jess -->"
        kept = KeptOn(page=(await example_page(session, text)).path, new="each_time")
        part = RoutinePartSpec(part=OwnPart(name="Check-in", words="Ask me how the week felt", kept_on=kept))
        schedule = FollowsHours(follows=Follows.WORK_WEEK_END)
        spec = RoutineSpec(name="Review", schedule=schedule, answered=True, parts=(part,))
        routine = (await execute(session, AddRoutine(routine=spec), actor=Actor.YOU)).value
        run_id = await start_run(session, routine.runs_as, "test_fire")
        with fenced(session, Fence(run_id, 1)):
            await run_parts(session, await get_routine(session, routine.id))
        shown = select(RoutineRunPart.id).where(RoutineRunPart.run_id == run_id)
        return cls(shown_id=(await session.execute(shown)).scalar_one(), text="Busy but good.", place="mood")


async def _copy_of(session: AsyncSession, shown: RoutineRunPart, on: date) -> UUID | None:
    """The copy this run, or this week, has already."""
    if shown.page_id is not None or shown.new_page == "each_time":
        return shown.page_id
    this_week = (RoutineRunPart.part_id == shown.part_id) & (RoutineRunPart.page_week == _monday(on))
    same = (RoutineRunPart.template_id == shown.template_id) & (RoutineRunPart.new_page == shown.new_page)
    query = select(RoutineRunPart.page_id).where(this_week, same, RoutineRunPart.page_id.is_not(None))
    return (await session.execute(query.order_by(RoutineRunPart.id.desc()).limit(1))).scalar_one_or_none()


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _new_path(template: str, new_page: str | None, on: date, pages: Collection[str]) -> str:
    """Beside the template, with its name and the day, or the week."""
    year, week, _ = on.isocalendar()
    when = f"{year}-W{week:02}" if new_page == "each_week" else on.isoformat()
    folder, taken = folder_of(template), {same_name(each) for each in pages}
    number = 1
    while True:
        name = f"{name_of(template)} {when}" + (f" ({number})" if number > 1 else "")
        path = page_path(f"{folder}/{name}{SUFFIX}".removeprefix("/"))
        if same_name(path) not in taken:
            return path
        number += 1
