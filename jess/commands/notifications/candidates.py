"""
What may interrupt you: made from the cards of the Inbox, at the end of each change set that wrote one (tech §3.12).

No code asks for a notification. A kind of card says in code which of the five reasons it is of (`DecisionKind.notifies`),
and an open card is a candidate once for its matter in a state: raised with the same one, or failing again in the same
incident, it is the same. One whose card is no longer open is settled, and never goes out. A check-in is a routine that
says it is one (`Routine.check_in`). A session will be a candidate with M15.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import KINDS
from jess.commands.decisions.templates import PAYLOAD
from jess.commands.decisions.views import DecisionState
from jess.commands.followers import follow_tables
from jess.commands.notifications.gate import Verdict
from jess.commands.notifications.passing import look_again, look_at
from jess.commands.notifications.words import plain
from jess.commands.series import clock
from jess.db.models import Decision
from jess.db.notification_models import NotificationKind, NotificationReason, NotificationRow, NotificationState
from jess.db.user import require_user

# What comes together is said together, and an answer you give at once is no interruption
GATHER = timedelta(minutes=1)
_HELD = Verdict(NotificationState.HELD, NotificationReason.GATHERING)


@dataclass(frozen=True)
class _Told:
    """An open card, as a notification of it would be."""

    matter: str
    material: str
    values: dict[str, Any]


async def _open_cards(session: AsyncSession, now: datetime) -> dict[tuple[str, str], _Told]:
    columns = (Decision.id, Decision.kind, Decision.matter_key, Decision.material, Decision.payload, Decision.decide_by)
    query = select(*columns).where(Decision.state == DecisionState.OPEN, func.coalesce(Decision.expires_at > now, True))
    found = {}
    for card_id, name, matter, material, payload, decide_by in await session.execute(query):
        if (kind := KINDS.get(name)) is None:
            continue
        reason = kind.notifies
        if reason is NotificationKind.DECISION and decide_by is None:
            continue  # nothing makes it urgent: it waits in the Inbox
        if reason is NotificationKind.FAILURE:
            material = kind.incident(card_id, material)  # noqa: PLW2901 - what is one candidate
        said = PAYLOAD.validate_python(payload)
        sort = None if reason is NotificationKind.ASKED else kind.depends_on(matter) or f"card:{name}"
        values = {
            "kind": reason.value,
            "sort": sort,
            "decision_id": card_id,
            "title": said.title,
            "line": plain(getattr(said, "line", None)),
            "opens": f"/inbox?open={card_id}",
            "decide_by": decide_by,
        }
        found[matter, material] = _Told(matter, material, values)
    return found


async def follow_cards(session: AsyncSession) -> None:
    now = clock.now()
    cards = await _open_cards(session, now)
    matters = {matter for matter, _ in cards}
    row = NotificationRow
    of_cards = row.kind != NotificationKind.CHECK_IN.value
    query = select(row).where(of_cards, (row.state == NotificationState.HELD) | row.matter.in_(matters))
    # Locked in the order of a pass, so that one of them waits for the other, and what went out meanwhile is seen as sent
    locked = query.order_by(row.created_at, row.id).with_for_update().execution_options(populate_existing=True)
    known = {(each.matter, each.material): each for each in (await session.execute(locked)).scalars()}
    over = [each.id for key, each in known.items() if each.state == NotificationState.HELD and key not in cards]
    if over:
        await _settle(session, over)
    came: list[datetime] = []
    for key, card in cards.items():
        was = known.get(key)
        at = now if card.values["kind"] == NotificationKind.ASKED else now + GATHER
        if was is None:
            await _add(session, card.matter, card.material, card.values, at)
            came.append(at)
        elif was.state == NotificationState.SETTLED:  # open again, as once its answer was undone
            await _change(session, was.id, card.values | _waiting(at))
            came.append(at)
        elif was.state == NotificationState.HELD and any(getattr(was, name) != it for name, it in card.values.items()):
            await _change(session, was.id, card.values)
    if came:
        await look_at(session, min(came))


def _waiting(at: datetime) -> dict[str, Any]:
    """A candidate from now on: only a check-in after this had it."""
    words = "I wait a moment for what comes with it."
    held = {"state": _HELD.state.value, "reason": _HELD.reason.value}
    return held | {"why": words, "look_at": at, "since": clock.now()}


async def _settle(session: AsyncSession, ids: list[UUID]) -> None:
    said = {"reason": NotificationReason.SETTLED.value, "why": "It was settled before I could tell you."}
    over = update(NotificationRow).where(NotificationRow.id.in_(ids), NotificationRow.state == NotificationState.HELD)
    await session.execute(over.values(state=NotificationState.SETTLED.value, look_at=None, **said))


async def _change(session: AsyncSession, id_: UUID, values: dict[str, Any]) -> None:
    await session.execute(update(NotificationRow).where(NotificationRow.id == id_).values(**values))


async def _add(session: AsyncSession, matter: str, material: str, values: dict[str, Any], at: datetime) -> None:
    ids = {"id": uuid.uuid7(), "user_id": await require_user(session), "matter": matter, "material": material}
    new = insert(NotificationRow).values(**ids, **values, **_waiting(at), created_at=clock.now())
    await session.execute(new.on_conflict_do_nothing(index_elements=["user_id", "matter", "material"]))


async def note_check_in(session: AsyncSession, routine: str, title: str, run_id: UUID, line: str | None = None) -> None:
    """One of your check-ins has something to tell you: `line`, or only that it is there."""
    values = {"kind": NotificationKind.CHECK_IN.value, "title": title, "opens": "/"}
    values["line"] = line or "It's ready."
    now = clock.now()
    await _add(session, f"check_in:{routine}", str(run_id), values, now)
    await look_at(session, now)


follow_tables({"decisions"}, follow_cards)
follow_tables(
    {"windows", "time_ranges", "settings", "made_routines", "routines", "spaces", "less_of_this"},
    look_again,
)
