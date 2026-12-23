"""Reminders on items (features §3): read, added, changed and removed, each write with undo."""

from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.items import REFUSED, run
from jess.api.written import Written
from jess.commands.items.common import get_item
from jess.commands.reminders.commands import AddReminder, ChangeReminder, RemoveReminder
from jess.commands.reminders.views import ReminderView, ReminderWhen, item_reminders

router = APIRouter(tags=["reminders"])


class ReminderBody(BaseModel):
    when: ReminderWhen


@router.get("/items/{item_id}/reminders", responses=REFUSED)
async def list_reminders(session: Session, item_id: UUID) -> list[ReminderView]:
    """The item's reminders, the oldest first, each with when it comes next and what Jess says back."""
    await get_item(session, item_id)
    return await item_reminders(session, item_id)


@router.post("/items/{item_id}/reminders", responses=REFUSED)
async def add_reminder(session: Session, item_id: UUID, body: ReminderBody) -> Written[ReminderView]:
    """Refused with 409: `in_the_past`, `no_due_date`, `condition_met` (it holds already), or `closed`."""
    return await run(session, AddReminder(item_id=item_id, when=body.when))


@router.put("/reminders/{reminder_id}", responses=REFUSED)
async def change_reminder(session: Session, reminder_id: UUID, body: ReminderBody) -> Written[ReminderView]:
    """When it comes, replaced: it comes again, as a new one. Refused as adding one is."""
    return await run(session, ChangeReminder(reminder_id=reminder_id, when=body.when))


@router.delete("/reminders/{reminder_id}", responses=REFUSED)
async def remove_reminder(session: Session, reminder_id: UUID) -> Written[ReminderView]:
    return await run(session, RemoveReminder(reminder_id=reminder_id))
