"""How you get around (tech §3.7), one row of `travel_rules`. While you never changed it, the defaults below hold."""

from enum import StrEnum
from typing import Annotated, Self

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, Done, execute
from jess.db.scheduling_models import TravelRulesRow
from jess.db.user import require_user


class TravelMode(StrEnum):
    """Stored with your rules: never rename one."""

    BIKE = "bike"
    TRANSIT = "transit"
    DRIVING = "driving"
    WALKING = "walking"
    TAXI = "taxi"


Kilometers = Annotated[int, Field(ge=1, le=100)]
Buffer = Annotated[int, Field(ge=0, le=120)]


class TravelRules(BaseModel):
    # In your city: both ends within `city_radius_km` of home. Distances are in a straight line
    city_mode: TravelMode = TravelMode.BIKE
    city_radius_km: Kilometers = 10
    # Further than this, `away_mode`, as outside your city
    city_mode_up_to_km: Kilometers = 8
    away_mode: TravelMode = TravelMode.TRANSIT
    # On foot instead of a taxi, when the usual way doesn't get you there in time
    walking_up_to_km: Annotated[int, Field(ge=0, le=20)] = 2
    # Waiting for the taxi, and parking the bike
    taxi_pickup_minutes: Buffer = 10
    bike_parking_minutes: Buffer = 5


_LABELS = {
    "city_mode": "in your city",
    "city_radius_km": "how far your city goes",
    "city_mode_up_to_km": "how far you go that way",
    "away_mode": "further away",
    "walking_up_to_km": "how far you walk",
    "taxi_pickup_minutes": "waiting for a taxi",
    "bike_parking_minutes": "parking the bike",
}


async def read_travel_rules(session: AsyncSession) -> TravelRules:
    query = select(TravelRulesRow).execution_options(populate_existing=True)
    row = (await session.execute(query)).scalar_one_or_none()
    return TravelRules() if row is None else TravelRules.model_validate(row, from_attributes=True)


class ChangeTravelRules(Command[TravelRules], TravelRules):
    """Change what is given; the rest stays."""

    command = "travel.change_rules"

    async def apply(self, session: AsyncSession) -> Done[TravelRules]:
        current = await read_travel_rules(session)
        given = self.model_dump(include=self.model_fields_set)
        rules = current.model_copy(update=given)
        changed = [label for name, label in _LABELS.items() if getattr(rules, name) != getattr(current, name)]
        if changed:
            values = rules.model_dump()
            statement = upsert(TravelRulesRow).values(user_id=await require_user(session), **values)
            await session.execute(statement.on_conflict_do_update(index_elements=["user_id"], set_=values))
        return Done(f"Changed how you get around: {', '.join(changed) or 'nothing'}", rules)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(session, cls(city_mode=TravelMode.WALKING), actor=Actor.YOU)
        return cls(city_mode=TravelMode.TAXI, taxi_pickup_minutes=15)
