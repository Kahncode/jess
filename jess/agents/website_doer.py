"""
The run that does what you approved on a website (tech §1.3, §5.5): it starts with your yes, and only so.

It reads what anyone wrote and has a way out, so it has nothing of yours but what the card said: the thing, its values
and its files. Its one tool is the browser, and it is told neither how to work with you nor what Jess knows.
"""

import asyncio
import contextlib
from collections.abc import Mapping, Sequence
from uuid import UUID

from sqlalchemy import select

from jess.agents.loop import AgentLoop, Waiting
from jess.agents.prompts import prompt
from jess.ai.client import ModelCalls
from jess.browser.in_sandbox import LIMITS
from jess.browser.local import LocalBrowser, local_browser
from jess.commands.costs.ledger import Purpose
from jess.commands.effects.actions import Doing, EffectFailedError
from jess.commands.models.roles import Role
from jess.commands.refused import CommandError
from jess.commands.runs.leases import HeldRun, NewRun, RunKind, finish, hold, open_run
from jess.commands.runs.on_a_website import OnAWebsite
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.websites.action import DoOnWebsite, Given
from jess.commands.websites.ending import Ending, problem, settle
from jess.commands.workspaces.folder import digest
from jess.commands.workspaces.kept import open_workspace, put_back
from jess.db.effect_models import EffectRow
from jess.db.fencing import RunStoppedError
from jess.db.time_models import Run
from jess.outside.gate import Gate
from jess.tools.grants import grants_for
from shared.core.logging import get_logger

_MOST_REQUESTS = 40
# Less than the browser may be there
_MOST_SECONDS = LIMITS.seconds - 120
# Where what the site gave is, among the files of the task, and the page as it was at the end
_FOLDER, _PICTURE = "from-websites", "last-page.jpg"


async def do_on_website(doing: Doing, wanted: DoOnWebsite) -> None:
    """Returns when it was done. Raises as `Effect.perform` does: any other error leaves it uncertain once it began."""
    run_id = await _opened(doing)
    async with hold(doing.work.outside_run(), doing.client.without_effect().outside_run(), run_id) as held:
        try:
            ending, site = await _do(held, doing, wanted)
            said = f"{ending.outcome}: {ending.words}" if ending.words else ending.outcome
            result = RunResult.PROGRESS if ending.outcome == "done" else RunResult.SILENT
            refused = {"refused": sorted(site.refused), "ending": ending.model_dump(mode="json")}
            await finish(held, Outcome(result=result, output=said), refused)
        except RunStoppedError:
            raise
        except Exception as error:
            words = str(error) if isinstance(error, CommandError) else type(error).__name__
            await finish(held, Outcome(result=RunResult.FAILED, output=words))
            raise
    settle(ending, site)


async def _opened(doing: Doing) -> UUID:
    """A run of its own, for the task or the chat of the one that asked. It starts tainted: it is there to read a page."""
    async with doing.work.outside_run().transaction() as session:
        asked = select(Run).join(EffectRow, EffectRow.run_id == Run.id).where(EffectRow.id == UUID(doing.key))
        asker = (await session.execute(asked)).scalar_one_or_none()
        new = NewRun(
            RunKind.AGENT,
            "background",
            grants_for(RunKind.AGENT, "website"),
            item_id=asker.item_id if asker else None,
            works_for_id=(asker.chat_id or asker.works_for_id) if asker else None,
            tainted=True,
        )
        return await open_run(session, new, job_id=doing.work.job_id)


async def _do(held: HeldRun, doing: Doing, wanted: DoOnWebsite) -> tuple[Ending, OnAWebsite]:
    uploads = await _files(held, wanted)
    async with local_browser(held, wanted.sites, uploads, doing.client.effect) as browser:
        site = held.website = OnAWebsite(
            browser,
            wanted.address,
            {each.name: each.value for each in wanted.values},
            frozenset(uploads),
            doing.client.may_have_acted,
        )
        async with asyncio.timeout(_MOST_SECONDS):
            ending = await _asked(held, site, wanted)
        await _keep_what_it_gave(held, browser)
    return ending, site


async def _asked(held: HeldRun, site: OnAWebsite, wanted: DoOnWebsite) -> Ending:
    user_id = held.record.user_id
    assert user_id is not None  # noqa: S101 - a run is someone's
    purpose = Purpose(Role.RESEARCH, item_id=held.item_id, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user_id, purpose)
    loop = AgentLoop(
        held,
        model,
        # Its own name, never the one you gave: it isn't told anything of yours
        prompt("website", "Jess"),
        Ending,
        gate=Gate(held),
        most_requests=_MOST_REQUESTS,
        problem=lambda ending: problem(ending, site),
    )
    ended = await loop.run(_told(wanted))
    assert not isinstance(ended, Waiting)  # noqa: S101 - it has no tool that waits
    return ended


def _told(wanted: DoOnWebsite) -> str:
    values = "\n\n".join(f"{each.name}:\n{each.value}" for each in wanted.values) or "None."
    files = "\n".join(each.name for each in wanted.files) or "None."
    return (
        f"The thing to do, on {wanted.site}:\n{wanted.what}\n\nThe page it starts from:\n{wanted.address}\n\n"
        f"Your values, by name:\n\n{values}\n\nYour files:\n{files}"
    )


async def _files(held: HeldRun, wanted: DoOnWebsite) -> dict[str, bytes]:
    if not wanted.files:
        return {}
    async with held.work().transaction() as session:
        return approved((await open_workspace(session, held, to_read=True)).held.files, wanted.files)


def approved(there: Mapping[str, bytes], files: Sequence[Given]) -> dict[str, bytes]:
    """Of the files there are, those you approved. `EffectFailedError`: one isn't as it was then."""
    found = {each.name: there[each.name] for each in files if each.name in there}
    if any(each.name not in found or digest(found[each.name]) != each.digest for each in files):
        msg = "A file it gives changed, or is gone, since you said yes"
        raise EffectFailedError(msg)
    return found


async def _keep_what_it_gave(held: HeldRun, browser: LocalBrowser) -> None:
    """With the files of the task. What came of the action stands, whether or not these can be kept."""
    files = dict[str, bytes]()
    try:
        files[_PICTURE] = await browser.picture()
        files |= {name.rpartition("/")[2]: content for name, content in (await browser.close()).items()}
    except CommandError as error:
        get_logger().warning("What a website gave is lost", run=str(held.id), error=error.code)
    if not files:
        return
    with contextlib.suppress(CommandError):
        async with held.work().transaction() as session:
            opened = await open_workspace(session, held)
            own = {f"{_FOLDER}/{held.id}/{name}": content for name, content in files.items()}
            await put_back(session, held, opened, {**opened.held.files, **own}, outside=True)
