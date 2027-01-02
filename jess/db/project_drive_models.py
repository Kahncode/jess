"""
Where projects keep their files in Drive, and who made each version there (tech §4.9): what Google itself doesn't say.

An account is named by its own id at Google, which stays when it is removed and connected again.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class DriveFolder(Base):
    """The folder of a project. Those Jess makes are in one named "Jess", which is found by its mark."""

    __tablename__ = "drive_folders"
    __table_args__ = (
        UniqueConstraint("project_id"),
        CheckConstraint("length(account_id) BETWEEN 1 AND 255 AND length(folder_id) BETWEEN 1 AND 200", name="named"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    project_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"))
    account_id: Mapped[str] = mapped_column(Text)
    folder_id: Mapped[str] = mapped_column(Text)
    # You had it, and pointed the project to it
    yours: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = created_at_column()


class DriveVersion(Base):
    """A version Jess made there, or gave another name: whose words it holds. Any other counts as yours, with others' words."""

    __tablename__ = "drive_versions"
    __table_args__ = (
        UniqueConstraint("user_id", "file_id", "version"),
        CheckConstraint("length(file_id) BETWEEN 1 AND 200 AND length(version) BETWEEN 1 AND 200", name="named"),
        CheckConstraint("made_by IN ('you', 'jess')", name="made_by"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    file_id: Mapped[str] = mapped_column(Text)
    # Google's revision, then a number when the file only got another name
    version: Mapped[str] = mapped_column(Text)
    # Of what is in it: the same words are whoever's they were
    md5: Mapped[str] = mapped_column(Text)
    made_by: Mapped[str] = mapped_column(Text)
    untrusted: Mapped[bool] = mapped_column(Boolean)
    summary: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
