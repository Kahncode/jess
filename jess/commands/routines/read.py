"""What a routine showed, now or in an earlier run, as the app reads it."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.coaching.questions import CoachingQuestionView, questions_of
from jess.commands.decisions.views import DecisionState
from jess.commands.layer import NotFoundError
from jess.commands.routines.kinds import PartRow
from jess.db.brain_models import BrainPage
from jess.db.models import Decision
from jess.db.routine_models import RoutineRun, RoutineRunPart
from jess.db.time_models import Run

type PartState = Literal["shown", "nothing", "failed", "working", "waiting", "stopped", "chat"]


class RoutineRunNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such run of a routine")


class ShownPart(BaseModel):
    id: UUID
    name: str
    # The built-in one it was; None: your own, a script or a skill
    kind: str | None
    # The script it ran, or the skill it followed
    script: str | None
    skill: str | None
    # `chat`: yours to do in a chat. `working`: Jess is on it. `waiting`: it asked you something, on a card in the Inbox
    state: PartState
    rows: list[PartRow]
    # What one with a run of its own ended with: Markdown, its dates, times and amounts as markers
    text: str | None
    # Why it failed
    problem: str | None
    # Its chat, once you started it
    chat_id: UUID | None
    # The open card with what it asked you, while it waits
    decision_id: UUID | None
    # The page it was kept on, while it is there
    page: str | None
    # What the coaching asks
    question: CoachingQuestionView | None = None


class RoutineRunView(BaseModel):
    run_id: UUID
    routine_id: UUID
    # As they were then
    name: str
    ran_at: datetime
    # The first lines, by a model. None: there are none, or not yet
    lines: list[str] | None
    parts: list[ShownPart]


async def routine_runs(session: AsyncSession, routine_id: UUID, limit: int) -> list[RoutineRunView]:
    """The latest first."""
    query = (
        select(RoutineRun).where(RoutineRun.routine_id == routine_id).order_by(RoutineRun.run_id.desc()).limit(limit)
    )
    return await _views(session, list((await session.execute(query)).scalars()))


async def routine_run(session: AsyncSession, run_id: UUID) -> RoutineRunView:
    found = list((await session.execute(select(RoutineRun).where(RoutineRun.run_id == run_id))).scalars())
    if not found:
        raise RoutineRunNotFoundError
    return (await _views(session, found))[0]


async def _views(session: AsyncSession, runs: list[RoutineRun]) -> list[RoutineRunView]:
    query = (
        select(RoutineRunPart, Run, BrainPage.path)
        .outerjoin(Run, Run.id == RoutineRunPart.part_run_id)
        .outerjoin(BrainPage, BrainPage.id == RoutineRunPart.page_id)
        .where(RoutineRunPart.run_id.in_([each.run_id for each in runs]))
        .order_by(RoutineRunPart.position)
        .execution_options(populate_existing=True)
    )
    found = (await session.execute(query)).all()
    questions = await questions_of(session, [part.id for part, _run, _page in found])
    asked = await _asked(session, [run.id for _part, run, _page in found if run is not None])
    parts: dict[UUID, list[ShownPart]] = {}
    for part, run, page in found:
        before = parts.setdefault(part.run_id, [])
        shown = _shown(part, run, page, asked.get(run.id) if run else None)
        shown.question = questions.get(part.id)
        if part.state == "next" and any(each.state == "stopped" for each in before):
            shown.state = "stopped"
        before.append(shown)
    return [
        RoutineRunView(
            run_id=each.run_id,
            routine_id=each.routine_id,
            name=each.name,
            ran_at=each.created_at,
            lines=each.lines,
            parts=parts.get(each.run_id, []),
        )
        for each in runs
    ]


async def _asked(session: AsyncSession, run_ids: list[UUID]) -> dict[UUID, UUID]:
    """The open card of each run that waits for an answer."""
    by_run = Decision.about["run_id"].astext
    query = select(by_run, Decision.id).where(
        Decision.state == DecisionState.OPEN, by_run.in_([str(each) for each in run_ids])
    )
    rows = await session.execute(query.order_by(Decision.id.desc()))
    return {UUID(run_id): decision_id for run_id, decision_id in rows}


def _shown(part: RoutineRunPart, run: Run | None, page: str | None, asked: UUID | None) -> ShownPart:
    state = PART_STATES[part.state] if part.state != "yours" else "chat" if run is None else of_run(run)
    said = run.output if run is not None and state in {"shown", "failed"} else None
    if part.state == "shown" and run is not None and run.result != "deliver":
        said = None  # its rows are there, whatever became of their words
    return ShownPart(
        id=part.id,
        name=part.name,
        kind=part.kind,
        script=part.script,
        skill=part.skill,
        state=state,
        rows=[PartRow.model_validate(each) for each in part.rows],
        text=said if state == "shown" else None,
        problem=part.problem or (said if state == "failed" else None),
        chat_id=part.chat_id,
        decision_id=asked if state == "waiting" else None,
        page=page,
    )


# `next`: those before it are at work
PART_STATES: dict[str, PartState] = {"shown": "shown", "nothing": "nothing", "failed": "failed", "next": "working"}
_RESULTS: dict[str, PartState] = {"silent": "nothing", "needs_you": "waiting", "failed": "failed"}


def of_run(run: Run) -> PartState:
    if run.status == "running":
        return "working"
    if run.status == "stopped":
        return "stopped"
    # Cut short with its process, it said nothing
    return _RESULTS.get(run.result, "shown") if run.result else "failed"
