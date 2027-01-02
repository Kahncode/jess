"""
Chats (tech §2.4, features §9b): what was said, and the items each chat is linked to.

Not written by commands: a deleted chat's words go for good, where a change set would keep them. What its turns changed
and cost is in their runs' change sets and in the ledger, and stays.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

ENDINGS = "('answer', 'stopped', 'failed', 'interrupted')"


class Chat(Base):
    __tablename__ = "chats"
    __table_args__ = (
        CheckConstraint("length(title) BETWEEN 1 AND 200", name="title"),
        CheckConstraint("(place IS NULL) = (model IS NULL)", name="model"),
        Index("ix_chats_user_id_updated_at", "user_id", "updated_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # The key of the agent of yours that writes in it (tech §1.20): each of its turns is limited to that key's spaces
    agent_key_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("agent_keys.id"), index=True)
    # The start of its first message
    title: Mapped[str] = mapped_column(Text)
    # Its own model, and the place it comes from, tried before those conversations use. None: those alone
    place: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    # The setup guide it was opened on: its steps, the one you are at, and what its last test found
    guide: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # The page of the brain it was opened on, by its path
    page: Mapped[str | None] = mapped_column(Text)
    # The stable part of its prompt, as every turn sends it until the chat is compacted (tech §4.5)
    stable: Mapped[str | None] = mapped_column(Text)
    # What the messages compacted so far said
    summary: Mapped[str | None] = mapped_column(Text)
    # A turn read something someone else may have written: every later one has it in its context
    tainted: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()
    # The last thing said, or asked
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Message(Base):
    """
    Something you or an agent of yours wrote, or a reply. What was written has no run until one read it.

    `author` alone says whose words they are: an agent's never count as yours (D183).
    """

    __tablename__ = "messages"
    __table_args__ = (
        CheckConstraint("author IN ('you', 'agent', 'jess')", name="author"),
        CheckConstraint(f"ended IN {ENDINGS} AND (author = 'jess') = (ended IS NOT NULL)", name="ended"),
        CheckConstraint("author = 'jess' OR (steps IS NULL AND over_limit IS NULL AND reason IS NULL)", name="reply"),
        CheckConstraint("author = 'you' OR own_words IS NULL", name="own_words"),
        Index("ix_messages_chat_id_id", "chat_id", "id"),
        Index("ix_messages_run_id", "run_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    chat_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("chats.id", ondelete="CASCADE"))
    author: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    # What of a message of yours you wrote, when Jess put your answer to a card in it. None: all of it
    own_words: Mapped[str | None] = mapped_column(Text)
    # The turn that read it, or wrote it
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # How the turn ended, and what stopped it: a code, and its words
    ended: Mapped[str | None] = mapped_column(Text)
    reason: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # The limit the turn went on over (D99): what it is for, its amount and what is used
    over_limit: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # All the turn exchanged with the model, for the next one's context. None once compacted
    # JSON, as it is sent again byte for byte: JSONB would reorder it
    steps: Mapped[list[Any] | None] = mapped_column(JSON(none_as_null=True))
    created_at: Mapped[datetime] = created_at_column()


class MessagePicture(Base):
    """A picture sent with a message: outside material (tech §1.3). It goes with the message."""

    __tablename__ = "message_pictures"
    __table_args__ = (
        CheckConstraint("media_type LIKE 'image/%'", name="media_type"),
        Index("ix_message_pictures_message_id", "message_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    message_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("messages.id", ondelete="CASCADE"))
    media_type: Mapped[str] = mapped_column(Text)
    content: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = created_at_column()


class HandedWork(Base):
    """
    Work a turn handed over, which goes on in the background and reports in the chat (features §9b).

    Whoever changes its state holds the chat's row. Its words go with the chat.
    """

    __tablename__ = "handed_work"
    __table_args__ = (
        CheckConstraint("length(title) BETWEEN 1 AND 200", name="title"),
        CheckConstraint("state IN ('working', 'waiting', 'ended')", name="state"),
        CheckConstraint("(state = 'ended') = (ended_at IS NOT NULL)", name="ended"),
        UniqueConstraint("run_id"),
        Index("ix_handed_work_chat_id", "chat_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    chat_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("chats.id", ondelete="CASCADE"))
    # The run at it: another goes on from each answer of yours
    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"))
    title: Mapped[str] = mapped_column(Text)
    # What to do, for its run
    task: Mapped[str] = mapped_column(Text)
    # `waiting`: for an answer of yours, or a yes. `ended`: the chat has its report
    state: Mapped[str] = mapped_column(Text, server_default="working")
    # What it is at, in a line; while it waits for a yes, what it has so far
    doing: Mapped[str | None] = mapped_column(Text)
    # What it makes, shown beside the chat: its name, and what there is of it, as Markdown
    makes: Mapped[str] = mapped_column(Text)
    made: Mapped[str | None] = mapped_column(Text)
    # Of an import gone through (`jess.commands.importing`), which goes on by itself and says in the chat what it must
    import_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("imports.id"))
    created_at: Mapped[datetime] = created_at_column()
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ChatCard(Base):
    """
    An Inbox card talked about in a chat (features §9a), in the order they came. The first still open is the one in hand.

    Kept by `jess.chat.cards`, which holds the chat's row.
    """

    __tablename__ = "chat_cards"
    __table_args__ = (UniqueConstraint("chat_id", "decision_id"), Index("ix_chat_cards_decision_id", "decision_id"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    chat_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("chats.id", ondelete="CASCADE"))
    # None: the card is gone, as when what raised it is undone
    decision_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("decisions.id", ondelete="SET NULL"))
    # It was open when last looked at: once it isn't, the next card follows
    waits: Mapped[bool] = mapped_column(Boolean, server_default=true())
    created_at: Mapped[datetime] = created_at_column()


class ChatItem(Base):
    __tablename__ = "chat_items"
    __table_args__ = (UniqueConstraint("chat_id", "item_id"), Index("ix_chat_items_item_id", "item_id"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    chat_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("chats.id", ondelete="CASCADE"))
    # Gone with the item, as when what a turn added is undone
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = created_at_column()
