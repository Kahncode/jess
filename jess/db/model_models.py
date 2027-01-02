"""
Models and what they cost (tech §2.5, §4.3).

- `model_prices`: the models of each place with their prices, as its list last said (`jess.commands.models.prices`).
- `speech_models`: those that turn a recording into text and keep nothing of it (`jess.commands.models.speech`).
- `embedding_models`: those that find by meaning and keep nothing of it (`jess.commands.models.embeddings`).
- `voice_models`: those that read aloud and keep nothing of it (`jess.commands.models.voices`).
- `model_choices`: your picks, each an ordered list: the main and the cheap models, and those set for a role of their own.
  Written by commands.
- `model_rests`: the models, and the places, that are at a limit or down, and until when (`jess.commands.models.rests`).
- `cost_entries`: the ledger. One row per call: its worst case, reserved before it, then what it cost. History.
- `allowances`: your limits a month, for everything, or for a space, a project or a routine. Written by commands.
"""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column
from jess.db.time_models import ROUTINE_NAME, ROUTINE_NAME_LENGTH
from shared.models_contract import PLACE_HOSTS

MODEL_LENGTH = 200
ROLES = (
    "chat",
    "planning",
    "drafting",
    "research",
    "vision",
    "classifier",
    "summaries",
    "speech_to_text",
    "embeddings",
    "text_to_speech",
)
_ROLES = ", ".join(f"'{role}'" for role in ROLES)
PLACE_CHECK = f"place IN ({', '.join(f"'{place}'" for place in PLACE_HOSTS)})"
# Dollars a token, and dollars
_PRICE, _DOLLARS = Numeric(20, 12), Numeric(16, 8)


class ModelPrice(Base):
    __tablename__ = "model_prices"
    __table_args__ = (
        UniqueConstraint("user_id", "place", "model"),
        CheckConstraint(PLACE_CHECK, name="place"),
        CheckConstraint(f"length(model) BETWEEN 1 AND {MODEL_LENGTH} AND length(name) BETWEEN 1 AND 200", name="names"),
        CheckConstraint(
            "read_price >= 0 AND written_price >= 0 AND call_price >= 0 AND plain_price >= 0 AND cached_price >= 0",
            name="prices",
        ),
        CheckConstraint("context_tokens > 0 AND max_written_tokens > 0", name="tokens"),
        CheckConstraint("score > 0 AND score <= 100", name="score"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    place: Mapped[str] = mapped_column(Text)
    # As the place names it
    model: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    # Dollars for a token read and for one written, the dearest way each can be billed, and for a call
    read_price: Mapped[Decimal] = mapped_column(_PRICE)
    written_price: Mapped[Decimal] = mapped_column(_PRICE)
    call_price: Mapped[Decimal] = mapped_column(_PRICE)
    # For a token read that is neither written to the cache nor found there, and for one found there
    plain_price: Mapped[Decimal] = mapped_column(_PRICE)
    cached_price: Mapped[Decimal] = mapped_column(_PRICE)
    context_tokens: Mapped[int] = mapped_column(Integer)
    max_written_tokens: Mapped[int] = mapped_column(Integer)
    # It takes tools, and pictures
    tools: Mapped[bool] = mapped_column(Boolean)
    sees: Mapped[bool] = mapped_column(Boolean)
    # In public benchmarks, out of 100. None: the list gives none
    score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    # When the provider stops it. None: it hasn't said so
    ends_on: Mapped[date | None] = mapped_column(Date)
    # When the list last said so
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SpeechModel(Base):
    """A model that transcribes with zero data retention: another kind of model, billed by what it hears."""

    __tablename__ = "speech_models"
    __table_args__ = (
        UniqueConstraint("user_id", "model"),
        CheckConstraint(f"length(model) BETWEEN 1 AND {MODEL_LENGTH} AND length(name) BETWEEN 1 AND 200", name="names"),
        CheckConstraint("second_price >= 0", name="price"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    model: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    # Dollars for a second of sound, at the dearest of those that may answer
    second_price: Mapped[Decimal] = mapped_column(_PRICE)
    ends_on: Mapped[date | None] = mapped_column(Date)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class EmbeddingModel(Base):
    """A model that finds by meaning with zero data retention: another kind of model, billed by what it reads."""

    __tablename__ = "embedding_models"
    __table_args__ = (
        UniqueConstraint("user_id", "model"),
        CheckConstraint(f"length(model) BETWEEN 1 AND {MODEL_LENGTH} AND length(name) BETWEEN 1 AND 200", name="names"),
        CheckConstraint("read_price >= 0", name="price"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    model: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    # Dollars for a token read, at the dearest of those that may answer
    read_price: Mapped[Decimal] = mapped_column(_PRICE)
    ends_on: Mapped[date | None] = mapped_column(Date)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class VoiceModel(Base):
    """A model that reads aloud with zero data retention: another kind, billed by what it reads or by its sound."""

    __tablename__ = "voice_models"
    __table_args__ = (
        UniqueConstraint("user_id", "model"),
        CheckConstraint(f"length(model) BETWEEN 1 AND {MODEL_LENGTH} AND length(name) BETWEEN 1 AND 200", name="names"),
        CheckConstraint("character_price >= 0 AND second_price >= 0", name="prices"),
        CheckConstraint("cardinality(voices) > 0", name="voices"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    model: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    # Dollars for a character read, and for a second of sound, at the dearest of those that may answer
    character_price: Mapped[Decimal] = mapped_column(_PRICE)
    second_price: Mapped[Decimal] = mapped_column(_PRICE)
    # As the provider names them, in its order
    voices: Mapped[list[str]] = mapped_column(ARRAY(Text))
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class ModelChoice(Base):
    """One model of a pick. The first by `position` is tried first; a position may be missing."""

    __tablename__ = "model_choices"
    __table_args__ = (
        # At the end of the transaction: what reorders a list, or undoes it, goes through two at the same place in it
        UniqueConstraint("user_id", "slot", "position", deferrable=True, initially="DEFERRED"),
        UniqueConstraint("user_id", "slot", "place", "model", deferrable=True, initially="DEFERRED"),
        CheckConstraint(f"slot IN ('main', 'cheap', {_ROLES})", name="slot"),
        CheckConstraint(PLACE_CHECK, name="place"),
        CheckConstraint(f"length(model) BETWEEN 1 AND {MODEL_LENGTH}", name="model"),
        CheckConstraint("position >= 0", name="position"),
        CheckConstraint("(voice IS NOT NULL) = (slot = 'text_to_speech')", name="voice"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # `main`, `cheap`, or a role that has its own
    slot: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer)
    place: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    # Of reading aloud alone: the voice of that model
    voice: Mapped[str | None] = mapped_column(Text)


class ModelRest(Base):
    """What can't answer until then. Its row stays once it is over, until the model answers: the next rest is longer."""

    __tablename__ = "model_rests"
    __table_args__ = (
        UniqueConstraint("user_id", "place", "model", postgresql_nulls_not_distinct=True),
        CheckConstraint(PLACE_CHECK, name="place"),
        CheckConstraint(f"length(model) BETWEEN 1 AND {MODEL_LENGTH}", name="model"),
        CheckConstraint("failures >= 1", name="failures"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    place: Mapped[str] = mapped_column(Text)
    # None: everything of that place
    model: Mapped[str | None] = mapped_column(Text)
    # Why, as the code of the call's error (`jess.ai.failures`)
    why: Mapped[str] = mapped_column(Text)
    # In a row
    failures: Mapped[int] = mapped_column(Integer)
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CostEntry(Base):
    """A call, with what it was for. Its tags are plain ids: a space removed keeps its history."""

    __tablename__ = "cost_entries"
    __table_args__ = (
        CheckConstraint(f"role IN ({_ROLES})", name="role"),
        CheckConstraint(PLACE_CHECK, name="place"),
        CheckConstraint("reserved >= 0 AND cost >= 0", name="amounts"),
        CheckConstraint("(cost IS NULL) = (settled_at IS NULL)", name="settled"),
        CheckConstraint("read_tokens >= 0 AND written_tokens >= 0", name="tokens"),
        Index("ix_cost_entries_user_id_created_at", "user_id", "created_at"),
        Index("ix_cost_entries_run_id", "run_id", postgresql_where=text("run_id IS NOT NULL")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    place: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)
    # It wasn't the first of its pick's list: those before it were at a limit or down
    instead: Mapped[bool] = mapped_column(Boolean, server_default=false())
    role: Mapped[str] = mapped_column(Text)
    space_id: Mapped[UUID | None] = mapped_column(Uuid)
    project_id: Mapped[UUID | None] = mapped_column(Uuid)
    item_id: Mapped[UUID | None] = mapped_column(Uuid)
    routine: Mapped[str | None] = mapped_column(Text)
    run_id: Mapped[UUID | None] = mapped_column(Uuid)
    # The agent of yours it was for, by its key
    agent_key_id: Mapped[UUID | None] = mapped_column(Uuid)
    # For a message you typed, which runs over the limits too (D99)
    typed: Mapped[bool] = mapped_column(Boolean)
    # The most it could cost, which counts until `cost` is known
    reserved: Mapped[Decimal] = mapped_column(_DOLLARS)
    cost: Mapped[Decimal | None] = mapped_column(_DOLLARS)
    read_tokens: Mapped[int | None] = mapped_column(Integer)
    written_tokens: Mapped[int | None] = mapped_column(Integer)
    # The provider didn't say what it cost, as when it was cut: worked out from what was sent and received
    estimated: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Allowance(Base):
    """A limit a month. The one for everything has no target; without a row, it is the default."""

    __tablename__ = "allowances"
    __table_args__ = (
        CheckConstraint("num_nonnulls(space_id, project_id, routine, agent_key_id) <= 1", name="target"),
        CheckConstraint("amount >= 0 AND amount <= 100000", name="amount"),
        CheckConstraint(f"routine ~ '{ROUTINE_NAME}' AND length(routine) <= {ROUTINE_NAME_LENGTH}", name="routine"),
        UniqueConstraint(
            "user_id", "space_id", "project_id", "routine", "agent_key_id", postgresql_nulls_not_distinct=True
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    space_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("spaces.id"))
    project_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("items.id"))
    routine: Mapped[str | None] = mapped_column(Text)
    agent_key_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("agent_keys.id"))
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2))
