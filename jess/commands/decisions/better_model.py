"""Beside a card that suggests a change of model (features §21, D160): the two side by side, as they were compared."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict

from shared.models_contract import Place


class ModelSide(BaseModel):
    """A model, its price in dollars, and what it makes of last month's use. None: it isn't known, or not of its kind."""

    model_config = ConfigDict(frozen=True)
    place: Place
    model: str
    # The provider's words: only ever text
    name: str
    score: float | None = None
    read_per_million: float | None = None
    written_per_million: float | None = None
    # Of one that transcribes: about an hour of sound
    per_hour: float | None = None
    # What was read and written last month, at this model's price of today
    last_month: float | None = None


class ModelBeside(BaseModel):
    model_config = ConfigDict(frozen=True)
    kind: Literal["model"] = "model"
    # `main`, `cheap`, or a role that has its own
    slot: str
    yours: ModelSide
    other: ModelSide
    # It scores clearly higher, and it costs less
    better: bool
    costs_less: bool
    # When yours ends. None: it doesn't
    ends_on: date | None = None
