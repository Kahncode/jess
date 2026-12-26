"""Each way there and back as Jess keeps it (`travel_blocks`), and the command that writes them."""

import uuid
from collections.abc import Collection, Iterable
from datetime import UTC, datetime, timedelta
from typing import Any, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import delete, or_, select
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.writes import WritableCalendar
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.travel.between import Key, Way
from jess.commands.travel.choosing import ModeReason
from jess.commands.travel.rules import TravelMode
from jess.commands.travel.stops import Anchor
from jess.commands.travel.times import NO_TRIP, WhyUnknown
from jess.db.planning_models import TravelBlock
from jess.db.user import require_user


class TripRow(BaseModel):
    """A row of `travel_blocks`, which says what each column is."""

    model_config = ConfigDict(frozen=True, extra="forbid", from_attributes=True)

    id: UUID
    way: Way
    calendar_id: str | None = None
    event_id: str | None = None
    block_id: UUID | None = None
    at: AwareDatetime
    origin: str | None = None
    destination: str | None = None
    origin_place_id: UUID | None = None
    destination_place_id: UUID | None = None
    made_from: str
    mode: TravelMode | None = None
    reason: ModeReason | None = None
    instead_of: TravelMode | None = None
    asked_mode: TravelMode | None = None
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    why: WhyUnknown | None = None
    in_time: bool = True
    account_id: str | None = None
    google_calendar_id: str | None = None
    google_event_id: str | None = None
    yours: bool = False

    @property
    def key(self) -> Key:
        return Anchor(self.calendar_id, self.event_id, self.block_id), self.way

    @property
    def written_in(self) -> WritableCalendar | None:
        """The main calendar that holds its event."""
        if self.account_id is None or self.google_calendar_id is None:
            return None
        return WritableCalendar(self.account_id, self.google_calendar_id, main=True)


async def read_rows(session: AsyncSession, since: datetime, anchors: Iterable[Anchor] = ()) -> dict[Key, TripRow]:
    """Those since then, and those of these events and blocks, which may have been long before."""
    row, given = TravelBlock, list(anchors)
    of_events = row.event_id.in_([each.event_id for each in given if each.event_id])
    of_blocks = row.block_id.in_([each.block_id for each in given if each.block_id])
    query = select(row).where(or_(row.at >= since, of_events, of_blocks)).order_by(row.id)
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars()
    found = [TripRow.model_validate({name: getattr(each, name) for name in TripRow.model_fields}) for each in rows]
    return {each.key: each for each in found}


async def save_rows(session: AsyncSession, rows: Collection[TripRow]) -> None:
    user = await require_user(session)
    for each in rows:
        values: dict[str, Any] = each.model_dump() | {"user_id": user}
        changed = {name: value for name, value in values.items() if name not in ("id", "user_id")}
        statement = upsert(TravelBlock).values(**values)
        await session.execute(statement.on_conflict_do_update(index_elements=["id"], set_=changed))


class WriteTravel(Command[None]):
    """The ways that are new or changed, and those that go with what they were for. It goes with their events' writes."""

    command = "travel.write"
    rows: tuple[TripRow, ...] = ()
    gone: tuple[UUID, ...] = ()

    async def apply(self, session: AsyncSession) -> Done[None]:
        if self.gone:
            await session.execute(delete(TravelBlock).where(TravelBlock.id.in_(self.gone)))
        await save_rows(session, self.rows)
        written = sum(each.starts_at is not None for each in self.rows)
        unknown = sum(each.why is not None and each.why not in NO_TRIP for each in self.rows)
        counts = (("wrote", written), ("removed", len(self.gone)), ("found no time for", unknown))
        said = [f"{verb} {_trips(count)}" for verb, count in counts if count]
        return Done(f"Travel: {', '.join(said) or 'nothing to write'}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        gone = example_row()
        await save_example(session, gone)
        return cls(rows=(example_row(),), gone=(gone.id,))


def _trips(count: int) -> str:
    return "1 trip" if count == 1 else f"{count} trips"


def example_row() -> TripRow:
    starts_at = datetime(2099, 1, 5, 9, tzinfo=UTC)
    return TripRow(
        id=uuid.uuid7(),
        way=Way.THERE,
        calendar_id="me@example.com",
        event_id=uuid.uuid7().hex,
        at=starts_at + timedelta(minutes=20),
        destination="Rue Haute 12, Exampleton",
        made_from="example",
        mode=TravelMode.BIKE,
        reason=ModeReason.IN_YOUR_CITY,
        starts_at=starts_at,
        ends_at=starts_at + timedelta(minutes=20),
        account_id="account-1",
        google_calendar_id="me@example.com",
        google_event_id=uuid.uuid7().hex,
    )


async def save_example(session: AsyncSession, row: TripRow) -> None:
    await execute(session, WriteTravel(rows=(row,)), actor=Actor.JESS)
