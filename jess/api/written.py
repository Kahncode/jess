"""The answer of a write: the change set it recorded, which Activity and the undo route take, and its result."""

from uuid import UUID

from pydantic import BaseModel


class Written[T](BaseModel):
    # None when the write changed nothing, so nothing was recorded
    change_set_id: UUID | None
    value: T
