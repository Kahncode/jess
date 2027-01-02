"""The files of projects, and where each project or space keeps its own (tech §4.9, D221). What is in them is read where they are."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Text, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class ProjectFile(Base):
    """A file of a project, as its place has it now. Its earlier versions are its place's."""

    __tablename__ = "project_files"
    __table_args__ = (
        UniqueConstraint("project_id", "place", "path"),
        CheckConstraint("place IN ('jess', 'drive')", name="place"),
        CheckConstraint("length(path) BETWEEN 1 AND 500 AND length(version) BETWEEN 1 AND 200", name="named"),
        CheckConstraint("size_bytes >= 0", name="size_bytes"),
        CheckConstraint("made_by IN ('you', 'jess')", name="made_by"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    project_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"))
    place: Mapped[str] = mapped_column(Text)
    # Its path in the project's folder, or its id there
    path: Mapped[str] = mapped_column(Text)
    # A commit in Jess, or a revision in Drive
    version: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    # That version
    made_by: Mapped[str] = mapped_column(Text)
    # Someone else's words may be in it (D193)
    untrusted: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = created_at_column()
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class FilePlace(Base):
    """Where new files go: those of a project, or of every project of a space that has no choice of its own."""

    __tablename__ = "file_places"
    __table_args__ = (
        UniqueConstraint("space_id"),
        UniqueConstraint("project_id"),
        CheckConstraint("(space_id IS NULL) <> (project_id IS NULL)", name="of_one"),
        CheckConstraint("place IN ('jess', 'drive')", name="place"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    space_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("spaces.id"))
    project_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("items.id"))
    place: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
