"""What Jess keeps of the things you never get to (tech §3.13), written by `jess.commands.slow_burn`."""

from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, Uuid, false, text
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, user_id_column


class SlowBurn(Base):
    """
    How often an item was brought up and passed over, and whether you want it left alone.

    Apart from the item, so writing it is no edit of the item. No row: never passed over, nor left alone.
    """

    __tablename__ = "slow_burn"
    __table_args__ = (CheckConstraint("passed_over >= 0", name="passed_over"),)

    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    passed_over: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    left_alone: Mapped[bool] = mapped_column(Boolean, server_default=false())
