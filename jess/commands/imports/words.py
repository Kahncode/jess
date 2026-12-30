"""The words of a piece as a run reads them: always someone else's (tech §1.3, §4.8)."""

from uuid import UUID

from pydantic import BaseModel


class PieceWords(BaseModel):
    import_id: UUID
    # Where it is in the dump
    path: str
    text: str
    untrusted: bool = True
