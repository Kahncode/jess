"""
What you write for Jess to read in every conversation (tech §2.6): the soul file; the working agreement joins in M7.

Each document has one row, naming its current revision, and every revision it had, as an item's notes do. The size cap
is enforced by the command that saves (`jess.commands.agreement`), and here.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

# Characters: about 500 tokens, read in every conversation
SOUL_CAP = 2_000


class AgreementDoc(Base):
    __tablename__ = "agreement_docs"
    __table_args__ = (
        UniqueConstraint("user_id", "kind"),
        CheckConstraint("kind IN ('soul')", name="kind"),
        CheckConstraint(f"length(body) <= {SOUL_CAP}", name="body"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    # The revision a save must start from. Not a key: each of the two rows names the other
    revision_id: Mapped[UUID] = mapped_column(Uuid)


class AgreementRevision(Base):
    __tablename__ = "agreement_revisions"
    __table_args__ = (CheckConstraint(f"length(body) <= {SOUL_CAP}", name="body"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    doc_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("agreement_docs.id"), index=True)
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
