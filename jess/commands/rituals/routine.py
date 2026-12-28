"""
A ritual as a routine (tech §3.13): when it is next, and the script of its run.

The script asks each part in turn, and keeps what each showed with the run. A built-in part gives its rows, or nothing;
one that fails says so, and the others go on. Then, in the same transaction, it queues what needs a model: a run for each
part of your own, unless you answer the ritual, and one that words the rows. Whatever comes of those, the rows are there.
"""

import uuid
from functools import partial
from typing import Any
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.rituals.hours import next_run, your_hours
from jess.commands.rituals.kinds import PartRow, part_kind
from jess.commands.rituals.rows import PREFIX, list_rituals
from jess.commands.rituals.shipping import SHIPPED
from jess.commands.rituals.spec import BuiltInPart, OwnPart, RitualPartView, RitualView
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.registry import Kept, Outcome, Routine, RunResult, register_kept
from jess.db.fencing import RunStoppedError, fence_of
from jess.db.ritual_models import RitualPart, RitualRun, RitualRunPart
from jess.db.user import require_user
from shared.core.logging import get_logger


async def read_routines(session: AsyncSession) -> dict[str, Routine]:
    if not (rituals := await list_rituals(session)):
        return {}
    hours = await your_hours(session)
    return {
        each.routine: Routine(
            name=each.routine,
            label=f'the ritual "{each.name}"',
            script=partial(run_ritual, ritual=each),
            next_time=partial(next_run, hours, each),
            calls_model=not each.answered,
            check_in=each.name,
            empty=each.empty,
        )
        for each in rituals
    }


register_kept(Kept(prefix=PREFIX, read=read_routines, gone="a ritual that is gone"))


async def run_ritual(session: AsyncSession, ritual: RitualView) -> Outcome:
    fence = fence_of(session)
    assert fence is not None  # noqa: S101 - a script works for its run
    if ritual.shipped is not None and (runs := SHIPPED[ritual.shipped].runs) is not None:
        return await runs(session, ritual, fence.run_id)
    return outcome_of(await show_parts(session, ritual, fence.run_id))


async def show_parts(session: AsyncSession, ritual: RitualView, run_id: UUID) -> list[str]:
    """What each part shows, kept with the run. Their states, in their order."""
    user_id = await require_user(session)
    kept = {"run_id": run_id, "user_id": user_id, "ritual_id": ritual.id, "name": ritual.name}
    await session.execute(insert(RitualRun).values(**kept))
    states, untrusted = [], False
    for position, part in enumerate(each for each in ritual.parts if each.is_on):
        if isinstance(part.part, OwnPart):
            shown = await _yours(session, part, answered=ritual.answered)
        else:
            shown = {"kind": part.part.kind, **await _built_in(session, part, part.part)}
        untrusted |= any(row["untrusted"] for row in shown["rows"])
        states.append(shown["state"])
        ids = {"id": uuid.uuid7(), "user_id": user_id, "run_id": run_id, "part_id": part.id}
        await session.execute(insert(RitualRunPart).values(**ids, position=position, name=part.name, **shown))
    # One you answer is read part by part: a model words those that are only read
    if "shown" in states and not ritual.answered:
        wording = await _word(session, tainted=untrusted)
        await session.execute(update(RitualRun).where(RitualRun.run_id == run_id).values(wording_run_id=wording))
    return states


def outcome_of(states: list[str]) -> Outcome:
    if states and set(states) == {"failed"}:
        return Outcome(result=RunResult.FAILED, output="None of its parts could be read")
    if not {"shown", "yours", "failed"} & set(states):
        return Outcome(result=RunResult.SILENT, output="Nothing to say")
    failed = states.count("failed")
    more = f". {failed} could not be read" if failed else ""
    said = len(states) - states.count("nothing") - failed
    return Outcome(result=RunResult.DELIVER, output=f"{said} parts{more}" if said != 1 else f"1 part{more}")


async def _built_in(session: AsyncSession, view: RitualPartView, part: BuiltInPart) -> dict[str, Any]:
    try:
        async with session.begin_nested():
            kind = part_kind(part.kind)
            rows = await kind.rows(session, kind.settings.model_validate(part.settings), await database_now(session))
            said = [PartRow.model_validate(each).model_dump(mode="json") for each in rows]
    except RunStoppedError:
        raise
    except Exception as error:  # noqa: BLE001 - whatever stops one part, the others go on
        get_logger().exception("A part of a ritual failed", part=view.name, kind=part.kind)
        return {"state": "failed", "rows": [], "problem": type(error).__name__}
    return {"state": "shown" if said else "nothing", "rows": said}


async def _yours(session: AsyncSession, view: RitualPartView, *, answered: bool) -> dict[str, Any]:
    row = (await session.execute(select(RitualPart).where(RitualPart.id == view.id))).scalar_one()
    kept = {"words": row.words, "template_id": row.page_id, "new_page": row.new_page}
    shown = {"state": "yours", "rows": [], **kept}
    if answered:
        return shown  # a chat, from when you come to it (`jess.chat.rituals`)
    from jess.commands.rituals.part_run import run_part  # noqa: PLC0415 - it uses models, which use commands
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415
    from jess.tools.grants import grants_for  # noqa: PLC0415 - tools use the commands

    new = NewRun(RunKind.AGENT, "ritual", grants=grants_for(RunKind.AGENT, "ritual"))
    return shown | {"part_run_id": await queue_run(session, run_part, new)}


async def _word(session: AsyncSession, *, tainted: bool) -> UUID:
    from jess.commands.rituals.word_run import word_rows  # noqa: PLC0415 - as above
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415

    # Of kind `model`: one answer, with no tools, so that rows of someone else's words can start nothing
    return await queue_run(session, word_rows, NewRun(RunKind.MODEL, "background", tainted=tainted))
