"""`/api/plan` and `/api/blocks`: replanning, what a run did, the ways out, and moving a block (features §7)."""

from datetime import UTC, date, datetime, timedelta
from http import HTTPStatus
from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import AwareDatetime, BaseModel, model_validator

from jess.api.calendar import LONGEST
from jess.api.dependencies import Session
from jess.api.items import REFUSED, run
from jess.api.written import Written
from jess.commands.items.common import ItemView, Owner
from jess.commands.items.lists import ItemFilter
from jess.commands.pace.reading import LearnedPace, read_pace
from jess.commands.planning.days import PlanDay, read_days
from jess.commands.planning.moving import UnpinBlock, move_block
from jess.commands.planning.place import BlockPlace, read_place
from jess.commands.planning.runs import PlanRunView, has_plan, read_run
from jess.commands.planning.slipped_day import SlippedDay, read_slipped
from jess.commands.planning.starting import allow_exception, keep_plan_shown, keep_to_limit, preview_plan, start_replan
from jess.commands.planning.timeline import Timeline, read_timeline
from jess.commands.planning.view import PlanView, read_plan
from jess.commands.planning.ways_out import MoveToNextWeek, next_week
from jess.commands.secrets.client import SecretsClient
from jess.commands.series import clock

router = APIRouter(tags=["plan"])


class ExceptionAllowed(BaseModel):
    """As a run's `did_not_fit` offered it."""

    item_id: UUID
    rule_id: UUID
    starts_at: AwareDatetime


class FirstPlan(BaseModel):
    # A plan of the week, the first or a later one, put something in your calendar and wasn't undone
    kept: bool


class NewTimes(BaseModel):
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.starts_at.replace(microsecond=0) >= self.ends_at.replace(microsecond=0):
            msg = "A block ends after it starts"
            raise ValueError(msg)
        return self


@router.get("/plan")
async def get_plan(session: Session) -> PlanView:
    """The run under way, the last replan, and what still doesn't fit."""
    return await read_plan(session, clock.now())


@router.get("/plan/days")
async def get_days(
    session: Session,
    first: Annotated[date, Query(description="The first day, where you are")],
    last: Annotated[date, Query(description="The last one, at most 100 days with the first")],
) -> list[PlanDay]:
    """Each day's windows, and the time it has left for tasks, from Jess's copy of your calendars."""
    if not timedelta(0) <= last - first < LONGEST:
        raise HTTPException(HTTPStatus.UNPROCESSABLE_ENTITY, "The last day comes after the first, within 100 days")
    return await read_days(session, first, last, clock.now())


@router.get("/plan/timeline")
async def get_timeline(  # noqa: PLR0913 - the filters
    session: Session,
    *,
    space_id: UUID | None = None,
    project_id: UUID | None = None,
    label_id: UUID | None = None,
    owner: Owner | None = None,
    goal_id: UUID | None = None,
) -> Timeline:
    """What a project or a filter finds, over time: when each is planned, what it comes after and how far it can slip."""
    where = ItemFilter(space_id=space_id, project_id=project_id, label_id=label_id, owner=owner, goal_id=goal_id)
    return await read_timeline(session, where, clock.now())


@router.get("/plan/learned")
async def get_learned(session: Session) -> LearnedPace:
    """What you usually get done in a day, and how long things take against what was said, each with what it rests on."""
    return await read_pace(session)


@router.get("/plan/slipped/{day}")
async def get_slipped(session: Session, day: date) -> SlippedDay:
    """What was planned that day and wasn't done in its time, with when it is now, and what undoes that."""
    return await read_slipped(session, day, clock.now())


@router.get("/plan/runs/{run_id}", responses=REFUSED)
async def get_run(session: Session, run_id: UUID) -> PlanRunView:
    if (found := await read_run(session, run_id)) is None:
        raise HTTPException(HTTPStatus.NOT_FOUND, "No such run")
    return found


@router.post("/plan/replan", status_code=HTTPStatus.ACCEPTED, responses=REFUSED)
async def replan(session: Session) -> PlanRunView:
    """Start a replan, or give the one under way. Its end is told as `plan_runs` in the live stream."""
    return await start_replan(session)


@router.post("/plan/days/{day}/keep-to-limit", status_code=HTTPStatus.ACCEPTED, responses=REFUSED)
async def keep_day_to_limit(session: Session, day: date) -> PlanRunView:
    """
    Plan again with that day within your limit, whatever is urgent. Its change set undoes both.

    409 `nothing_to_keep` for a day that isn't planned or is over, or when no daily limit is "when possible".
    """
    return await keep_to_limit(session, day, clock.now())


@router.get("/plan/first")
async def get_first_plan(session: Session) -> FirstPlan:
    """Whether you have a plan already: the first one is shown before it is written."""
    return FirstPlan(kept=await has_plan(session))


@router.post("/plan/first", status_code=HTTPStatus.ACCEPTED, responses=REFUSED)
async def preview(session: Session) -> PlanRunView:
    """
    Plan the rest of the week to show it, writing nothing: the run's `result`, once it has ended.

    409 `no_jess_calendar`, `no_time_zone` or `nothing_to_plan` when there is nothing to show.
    """
    return await preview_plan(session, clock.now())


@router.post("/plan/first/{run_id}/keep", status_code=HTTPStatus.ACCEPTED, responses=REFUSED)
async def keep(session: Session, run_id: UUID) -> PlanRunView:
    """
    Write the plan that run showed, exactly. Its own run ends as a `replan` once it is written, with its change set.

    When something changed since, it ends as a `preview`: nothing is written, and its `result` is a new plan to show.
    """
    return await keep_plan_shown(session, run_id)


@router.post("/plan/exceptions", status_code=HTTPStatus.ACCEPTED, responses=REFUSED)
async def allow(session: Session, body: ExceptionAllowed) -> PlanRunView:
    """Place a task at the time shown, against one firm rule. The run is refused, `no_longer_free`, once it is taken."""
    return await allow_exception(session, body.item_id, body.rule_id, body.starts_at)


@router.post("/plan/items/{item_id}/next-week", responses=REFUSED)
async def move_to_next_week(session: Session, item_id: UUID) -> Written[ItemView]:
    """The task isn't planned before the first week after those planned. 409 `no_time_zone` before you set yours."""
    return await run(session, MoveToNextWeek(item_id=item_id, week=await next_week(session)))


@router.get("/blocks/{block_id}/place", responses=REFUSED)
async def get_place(session: Session, block_id: UUID) -> BlockPlace:
    """Why a block is there, what it comes before and after, and up to three other times it fits."""
    return await read_place(session, block_id, clock.now())


@router.post("/blocks/{block_id}/move", responses=REFUSED)
async def move(request: Request, session: Session, block_id: UUID, body: NewTimes) -> Written[None]:
    """Move a block, with its event, and pin it. 409 `calendar_write_failed` when the event can't be written."""
    client: SecretsClient = request.app.state.secrets
    now = datetime.now(UTC)
    return Written.of(await move_block(session, client, block_id, body.starts_at, body.ends_at, now=now))


@router.post("/blocks/{block_id}/unpin", responses=REFUSED)
async def unpin(session: Session, block_id: UUID) -> Written[None]:
    """The next replan may move it again."""
    return await run(session, UnpinBlock(block_id=block_id))
