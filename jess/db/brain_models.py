"""
The brain's pages (tech §6.2): which version of each the command layer last left, for undo and Activity.

The files are the record, in the data repository. A row holds no text: its version is the id git gives the page's
content, which the repository's history keeps.
"""

from uuid import UUID

from sqlalchemy import CheckConstraint, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, user_id_column


class BrainPage(Base):
    __tablename__ = "brain_pages"
    __table_args__ = (
        UniqueConstraint("user_id", "path"),
        CheckConstraint("length(path) BETWEEN 1 AND 500", name="path"),
        CheckConstraint("version ~ '^[0-9a-f]{40}$'", name="version"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # In `brain/`: "companies/Contoso.md"
    path: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
