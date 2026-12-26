"""The answer of a write: the change set it recorded, which Activity and the undo route take, and its result."""

from typing import Self
from uuid import UUID

from pydantic import BaseModel

from jess.commands import Executed


class Written[T](BaseModel):
    # None when the write changed nothing, so nothing was recorded
    change_set_id: UUID | None
    # What it did, in plain words, for the undo line; None with the change set
    summary: str | None = None
    value: T

    @classmethod
    def of(cls, done: Executed[T]) -> Self:
        return cls(change_set_id=done.change_set_id, summary=done.summary, value=done.value)

    def showing[V](self, value: V) -> Written[V]:
        """The same write, answering with something else than what its command did."""
        return Written(change_set_id=self.change_set_id, summary=self.summary, value=value)
