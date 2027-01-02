"""`/api/activity`: change sets newest first, paged, filtered and searched, and the undo of one (tech §2.7)."""

from datetime import UTC, datetime
from http import HTTPStatus
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel
from sqlalchemy import select

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor
from jess.commands.activity import ActivityFilter, EffectEntry, Entry, UndoState, read_activity
from jess.commands.activity_why import WhyCould
from jess.commands.calendars.undoing import undo_change_set
from jess.commands.library.own_changes import OwnChange
from jess.commands.notifications.read import NotificationView
from jess.commands.secrets.client import SecretsClient
from jess.db.models import ChangeSet

router = APIRouter(prefix="/activity", tags=["activity"])


class ChangeOut(BaseModel):
    table: str
    row_id: UUID
    # The row's name (a task's title, a space's name), as it is now or as it last was; None for a row without one
    name: str | None
    kind: Literal["added", "changed", "removed"]
    # The values before and after: all of a row added or removed, only those that changed otherwise
    before: dict[str, Any] | None
    after: dict[str, Any] | None


class ChangedSinceOut(BaseModel):
    table: str
    row_id: UUID
    state: Literal["changed", "removed", "added"]
    columns: list[str]


class EntryOut(BaseModel):
    id: UUID
    created_at: datetime
    actor: Actor
    # The agent of yours that did it, as its key is named; None: another did
    agent: str | None = None
    summary: str
    space_id: UUID | None
    failure: str | None
    # The change set this one undid
    undoes: UUID | None
    changes: list[ChangeOut]
    # available, or why not: changed_since (with what changed), undone already, or not_undoable (an undo, a failure)
    undo: UndoState
    changed_since: list[ChangedSinceOut]
    # What Jess did outside its own database, and why it was allowed
    effect: EffectEntry | None = None
    # Why Jess could do it; None for what you did, an undo, or a failure
    why: WhyCould | None = None
    # "Why did you ping me?": what a notification told you of, each with why. Empty for any other entry
    notified: list[NotificationView] = []
    # What Jess changed by itself in its skills and scripts, in plain words, before and after
    own_changes: list[OwnChange] = []


class ActivityPage(BaseModel):
    entries: list[EntryOut]
    # Give it as `before` for the next page; None on the last
    next_before: UUID | None


def _entry(entry: Entry) -> EntryOut:
    return EntryOut(
        id=entry.id,
        created_at=entry.created_at,
        actor=entry.actor,
        agent=entry.agent,
        summary=entry.summary,
        space_id=entry.space_id,
        failure=entry.failure,
        undoes=entry.undoes,
        changes=[
            ChangeOut(
                table=c.table_name,
                row_id=c.row_id,
                name=entry.names.get(c.row_id),
                kind=c.kind,
                before=c.before,
                after=c.after,
            )
            for c in entry.changes
        ],
        undo=entry.undo,
        effect=entry.effect,
        why=entry.why,
        notified=entry.notified,
        own_changes=entry.own_changes,
        changed_since=[
            ChangedSinceOut(table=c.table_name, row_id=c.row_id, state=c.state, columns=list(c.columns))
            for c in entry.changed_since
        ],
    )


@router.get("")
async def get_activity(  # noqa: PLR0913 - the filters
    session: Session,
    *,
    actor: Annotated[list[Actor] | None, Query()] = None,
    agent_key_id: UUID | None = None,
    space_id: UUID | None = None,
    failed: bool | None = None,
    q: Annotated[str | None, Query(max_length=200)] = None,
    before: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> ActivityPage:
    """Newest first. `actor` may be given several times: any of them. `agent_key_id`: what the agent of a key did."""
    actors = frozenset(actor) if actor else None
    where = ActivityFilter(actors, space_id, failed, search=q, agent_key_id=agent_key_id)
    page = await read_activity(session, where, before=before, limit=limit)
    return ActivityPage(entries=[_entry(e) for e in page.entries], next_before=page.next_before)


@router.post(
    "/{change_set_id}/undo",
    responses={HTTPStatus.NOT_FOUND: {"description": "No such entry"}, HTTPStatus.CONFLICT: {"description": "Refused"}},
)
async def undo_change(request: Request, session: Session, change_set_id: UUID) -> Written[None]:
    """
    Refused with 409 `changed_since`, naming what changed, once anything it wrote changed since.

    Its events in your calendars are put back with it: `calendar_write_failed` when they can't be, with what is `left`.
    """
    client: SecretsClient = request.app.state.secrets
    undone = await undo_change_set(session, client, change_set_id, actor=Actor.YOU, now=datetime.now(UTC))
    summary = (await session.execute(select(ChangeSet.summary).where(ChangeSet.id == undone))).scalar_one()
    return Written(change_set_id=undone, summary=summary, value=None)
