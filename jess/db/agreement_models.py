"""
What you write for Jess to read (tech §2.6): how to work with you, and the soul file.

The first is one for you and optionally one per space. Each document has one row, naming its current revision, and every revision it had, as an item's notes do. The size caps
are enforced by the commands that save (`jess.commands.agreement`), and here.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

# Characters: about 500 tokens, read in every conversation
SOUL_CAP = 2_000
# Its two texts together: about 1,000 tokens, read in every run
WORKING_CAP = 4_000


class AgreementDoc(Base):
    __tablename__ = "agreement_docs"
    __table_args__ = (
        UniqueConstraint("user_id", "kind", "space_id", postgresql_nulls_not_distinct=True),
        CheckConstraint("kind IN ('soul', 'working')", name="kind"),
        CheckConstraint("kind = 'working' OR (space_id IS NULL AND judging = '')", name="working"),
        CheckConstraint(
            f"length(body) + length(judging) <= CASE kind WHEN 'soul' THEN {SOUL_CAP} ELSE {WORKING_CAP} END",
            name="body",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    # The space it adds to yours; None: it holds everywhere
    space_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("spaces.id"), index=True)
    # The soul file, or the first heading of how to work with you: working together
    body: Mapped[str] = mapped_column(Text)
    # Its second heading: how to judge your tasks
    judging: Mapped[str] = mapped_column(Text, server_default="")
    # The revision a save must start from. Not a key: each of the two rows names the other
    revision_id: Mapped[UUID] = mapped_column(Uuid)


class AgreementRevision(Base):
    __tablename__ = "agreement_revisions"
    __table_args__ = (CheckConstraint(f"length(body) + length(judging) <= {WORKING_CAP}", name="body"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    doc_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("agreement_docs.id"), index=True)
    body: Mapped[str] = mapped_column(Text)
    judging: Mapped[str] = mapped_column(Text, server_default="")
    created_at: Mapped[datetime] = created_at_column()
