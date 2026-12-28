"""The tables of signing in (tech §1.9): passkeys, sign-in sessions, the setup code and passkey challenges."""

from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Text,
    Uuid,
    false,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

# A session unused for longer is refused
MAX_IDLE = timedelta(days=90)


class Passkey(Base):
    """
    A passkey that signs in (tech §1.9): only its public half.

    Removing one removes the sessions it opened, and the database refuses to remove the last one
    (`jess_keep_one_passkey`).

    `multi_device`: synced by a password manager, rather than kept on one device or security key.
    """

    __tablename__ = "passkeys"
    __table_args__ = (
        CheckConstraint("length(credential_id) BETWEEN 16 AND 1023", name="credential_id"),
        CheckConstraint("sign_count >= 0", name="sign_count"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    credential_id: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    public_key: Mapped[bytes] = mapped_column(LargeBinary)
    sign_count: Mapped[int] = mapped_column(BigInteger)
    transports: Mapped[list[str]] = mapped_column(ARRAY(Text))
    aaguid: Mapped[UUID] = mapped_column(Uuid)
    multi_device: Mapped[bool] = mapped_column(Boolean)
    backed_up: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = created_at_column()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SignInSession(Base):
    """
    A signed-in device (tech §1.9), opened by a passkey. Only the token's SHA-256 is stored, never the token.
    """

    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint("length(user_agent) <= 500", name="user_agent"),
        CheckConstraint("length(model) BETWEEN 1 AND 64", name="model"),
        Index("ix_sessions_passkey_id", "passkey_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = created_at_column()
    last_used_at: Mapped[datetime] = created_at_column()
    passkey_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("passkeys.id", ondelete="CASCADE"))
    # The browser that signed in, as it named itself, for the list of devices
    user_agent: Mapped[str | None] = mapped_column(Text)
    # What the app there last said of itself, for its name in the list: the device's model where the browser gives it,
    # Brave, which names itself Chrome, and whether it was opened as the installed app
    model: Mapped[str | None] = mapped_column(Text)
    brave: Mapped[bool] = mapped_column(Boolean, server_default=false())
    installed: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # A notification there says only that something needs you (tech §3.12)
    hide_details: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # The app is in front there until then, as it last said: a notification shows in it instead
    in_front_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SetupCode(Base):
    """
    The one setup code (tech §1.9): its hash, until when it works, its wrong tries and when it was used.

    A system table, without `user_id`: the first code comes before the user. The app account reaches it only through
    `jess_new_setup_code` and `jess_redeem_setup_code`.
    """

    __tablename__ = "setup_codes"
    __table_args__ = (
        CheckConstraint("id", name="single_row"),
        CheckConstraint("wrong_tries >= 0", name="wrong_tries"),
    )

    id: Mapped[bool] = mapped_column(Boolean, primary_key=True, server_default=true())
    code_hash: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    wrong_tries: Mapped[int] = mapped_column(Integer)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PasskeyChallenge(Base):
    """
    A challenge the server gave for one passkey ceremony, taken once when its answer comes back.

    So an answer can't be replayed. A system table: signing in comes before any user is known.
    """

    __tablename__ = "passkey_challenges"
    __table_args__ = (
        CheckConstraint("purpose IN ('sign_in', 'setup', 'add', 'confirm_add', 'going_back')", name="purpose"),
        CheckConstraint("num_nonnulls(go_back_at, undoes) = (purpose = 'going_back')::integer", name="going_back"),
        Index("ix_passkey_challenges_expires_at", "expires_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    purpose: Mapped[str] = mapped_column(Text)
    challenge: Mapped[bytes] = mapped_column(LargeBinary)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # What `going_back` asks to confirm: the time to go back to, or the going back to undo
    go_back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    undoes: Mapped[UUID | None] = mapped_column(Uuid)
