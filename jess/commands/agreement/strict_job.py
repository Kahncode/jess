"""
After a save, a look at the lines that changed (D106): apart from the save, which works with no model too.

Separate from the run (`strict_run`), so that saving needs neither models nor agents.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.agreement.strict import not_offered
from jess.commands.agreement.texts import read_revision, read_text
from jess.commands.decisions.views import database_now
from jess.commands.models.roles import Role, model_for
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.policy import BACKOFF
from jess.jobs import defer, defer_at, job


async def changed_lines(session: AsyncSession, space_id: UUID | None, since: UUID | None) -> list[str]:
    """The lines there now that weren't at that revision, less those offered already."""
    before = set((await read_revision(session, space_id, since)).lines())
    now = (await read_text(session, space_id)).lines()
    return await not_offered(session, space_id, [line for line in now if line not in before])


async def look_after(session: AsyncSession, space_id: UUID | None, since: UUID | None) -> None:
    """In the command that saves. `since`: the revision the save started from."""
    await defer(session, look, space_id=space_id and str(space_id), since=since and str(since))


async def look_again(session: AsyncSession, space_id: UUID | None, since: UUID | None, tries: int) -> None:
    """When the model couldn't be reached: later, a few times."""
    if tries < len(BACKOFF):
        at = await database_now(session) + BACKOFF[tries]
        given = {"space_id": space_id and str(space_id), "since": since and str(since)}
        await defer_at(session, at, look, **given, tries=tries + 1)


@job(name="agreement.look")
async def look(session: AsyncSession, space_id: str | None, since: str | None, tries: int = 0) -> None:
    from jess.commands.agreement.strict_run import read_strict  # noqa: PLC0415 - it uses this module
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415 - its jobs use the commands

    if await model_for(session, Role.CLASSIFIER) is None:
        return
    page, revision = space_id and UUID(space_id), since and UUID(since)
    if await changed_lines(session, page or None, revision or None):
        state = {"space_id": space_id, "since": since, "tries": tries}
        await queue_run(session, read_strict, NewRun(RunKind.MODEL, "background", state=state))
