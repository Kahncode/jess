"""Your settings and shortcuts (tech §2.6), written by `jess.commands.settings`."""

from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, Text, UniqueConstraint, Uuid, text, true
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, user_id_column


class UserSettings(Base):
    """The user's settings (tech §2.6), one row, written by the first change: without it, all have their defaults."""

    __tablename__ = "settings"
    __table_args__ = (
        CheckConstraint("name = btrim(name) AND length(name) BETWEEN 1 AND 100", name="name"),
        CheckConstraint("length(home_place) BETWEEN 1 AND 500", name="home_place"),
        CheckConstraint("length(home_time_zone) BETWEEN 1 AND 64", name="home_time_zone"),
        CheckConstraint("length(locale) BETWEEN 2 AND 35", name="locale"),
        CheckConstraint("length(time_zone) BETWEEN 1 AND 64", name="time_zone"),
        CheckConstraint("region_override ~ '^[A-Z]{2}$'", name="region_override"),
        CheckConstraint("update_mode IN ('auto', 'ask')", name="update_mode"),
        CheckConstraint("backup_limit_gb > 0", name="backup_limit_gb"),
        CheckConstraint("planning_weeks BETWEEN 1 AND 4", name="planning_weeks"),
        CheckConstraint("slow_burn_a_week BETWEEN 1 AND 7", name="slow_burn_a_week"),
        CheckConstraint("slow_burn_under_way BETWEEN 1 AND 7", name="slow_burn_under_way"),
        CheckConstraint("notify_limit BETWEEN 1 AND 100", name="notify_limit"),
        CheckConstraint("web_search IN ('jess', 'provider', 'connection')", name="web_search"),
        CheckConstraint("upkeep IN ('weekly', 'monthly', 'off')", name="upkeep"),
    )

    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), primary_key=True)
    name: Mapped[str | None] = mapped_column(Text)
    home_place: Mapped[str | None] = mapped_column(Text)
    home_time_zone: Mapped[str | None] = mapped_column(Text)
    # The browser's language and the device's time zone, as the app last reported them
    locale: Mapped[str | None] = mapped_column(Text)
    time_zone: Mapped[str | None] = mapped_column(Text)
    region_override: Mapped[str | None] = mapped_column(Text)
    theme_enabled: Mapped[bool] = mapped_column(Boolean)
    update_mode: Mapped[str] = mapped_column(Text)
    # Keys shown on buttons, on a computer
    keys_shown: Mapped[bool] = mapped_column(Boolean, server_default=true())
    backup_limit_gb: Mapped[int] = mapped_column(Integer, server_default=text("5"))
    # How many weeks a replan places blocks in, this one included
    planning_weeks: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    # Of what you never get to: how many are brought up a week, and under way at once at most
    slow_burn_a_week: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    slow_burn_under_way: Mapped[int] = mapped_column(Integer, server_default=text("2"))
    # Which of the five kinds may notify you (tech §3.12), and how many a day; None: no limit
    notify_decisions: Mapped[bool] = mapped_column(Boolean, server_default=true())
    notify_failures: Mapped[bool] = mapped_column(Boolean, server_default=true())
    notify_asked: Mapped[bool] = mapped_column(Boolean, server_default=true())
    notify_check_ins: Mapped[bool] = mapped_column(Boolean, server_default=true())
    notify_together: Mapped[bool] = mapped_column(Boolean, server_default=true())
    notify_limit: Mapped[int | None] = mapped_column(Integer)
    # What searches the web: Jess itself, or the model provider
    web_search: Mapped[str] = mapped_column(Text, server_default=text("'jess'"))
    # How often Jess keeps your scripts and skills in order
    upkeep: Mapped[str] = mapped_column(Text, server_default=text("'weekly'"))
    # Whether Jess looks back on its work for what to do better
    looks_back: Mapped[bool] = mapped_column(Boolean, server_default=true())


class Shortcut(Base):
    """A keyboard shortcut: action → key, each unique per user (tech §1.16)."""

    __tablename__ = "shortcuts"
    __table_args__ = (
        UniqueConstraint("user_id", "action"),
        UniqueConstraint("user_id", "key"),
        CheckConstraint("action ~ '^[a-z][a-z0-9_.-]{0,63}$'", name="action"),
        CheckConstraint("length(key) BETWEEN 1 AND 32", name="key"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    action: Mapped[str] = mapped_column(Text)
    key: Mapped[str] = mapped_column(Text)
