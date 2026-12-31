"""
The send list (features §13): the messages Jess prepared that only you can send, in the wrap or at a time of its own.

They are on cards of the Inbox, each with its text: one for WhatsApp, or a draft in an account Jess doesn't send from.
Opened to send, or skipped, one leaves the list for good. A WhatsApp message's card is answered with it, since nothing
else could tell; a draft's stays as it is, and closes once the mailbox says what became of it.
"""

import uuid
from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from sqlalchemy import delete, func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.answering import AnswerDecision
from jess.commands.decisions.templates import ConfirmAnswer
from jess.commands.decisions.views import DecisionState, card_view, database_now, get_decision
from jess.commands.effects.emails import EmailTold
from jess.commands.layer import Command, CommandError, Done, NotFoundError
from jess.commands.mail_replies.hand_off import KIND as HAND_OFF
from jess.commands.mail_replies.hand_off import HandedOver
from jess.commands.mail_replies.offering import KIND as DRAFT
from jess.commands.mail_replies.offering import MATTER as DRAFT_MATTER
from jess.commands.routines.kinds import NoSettings, PartKind, PartRow, RowLink, register_part
from jess.commands.routines.rows import list_routines, write_routine
from jess.commands.routines.schedule import AtTime
from jess.commands.routines.shipped import turn_on
from jess.commands.routines.spec import BuiltInPart, RoutinePartSpec, RoutineSpec, RoutineView, Shipped
from jess.db.connection_models import Connection
from jess.db.mail_models import MailDraftRow
from jess.db.models import Decision
from jess.db.routine_models import MadeRoutine, RoutinePart, SendListLeft
from jess.db.time_models import Routine
from jess.db.user import require_user

NAME = "wrap.send_list"
_TITLE = "Send list"


class NotToSendError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("This message isn't on the send list")


class NoWrapError(CommandError):
    code = "no_wrap"

    def __init__(self) -> None:
        super().__init__("You have no evening wrap to put it in: give it a time of its own")


async def to_send(session: AsyncSession, _: NoSettings, now: datetime) -> list[PartRow]:
    """The oldest first."""
    left = select(SendListLeft.decision_id)
    query = select(Decision).where(Decision.kind.in_([HAND_OFF.name, DRAFT.name]), Decision.id.not_in(left))
    query = query.where(Decision.state == DecisionState.OPEN, func.coalesce(Decision.expires_at > now, True))
    cards = (await session.execute(query.order_by(Decision.created_at, Decision.id))).scalars().all()
    rows = []
    for card in cards:
        said = await _draft(session, card) if card.kind == DRAFT.name else _message(card)
        if said is not None:
            text, note = said
            # A name or a subject may be someone else's
            link = RowLink(to="decision", id=str(card.id))
            rows.append(PartRow(text=text, untrusted=True, note=note, link=link))
    return rows


def _message(card: Decision) -> tuple[str, str]:
    return HandedOver.model_validate(card.about).message.person or "Someone", "A message, written and ready"


async def _draft(session: AsyncSession, card: Decision) -> tuple[str, str] | None:
    """None: its account is no longer connected."""
    draft_id = UUID(card.matter_key.removeprefix(DRAFT_MATTER))
    query = select(MailDraftRow.shown).join(Connection, Connection.id == MailDraftRow.connection_id)
    query = query.where(MailDraftRow.id == draft_id, Connection.mail, Connection.account_id.is_not(None))
    if (shown := (await session.execute(query)).scalar_one_or_none()) is None:
        return None
    told = EmailTold.model_validate(shown)
    who = told.to[0] if told.to else "Someone"
    return f"{who}: {told.subject}" if told.subject else who, "An email, written and ready"


SEND_LIST = register_part(
    PartKind(
        NAME,
        "For you to send",
        NoSettings,
        to_send,
        about="Messages I wrote that only you can send",
        counted=("to send", "to send"),
        only_new=True,
    )
)


class LeaveSendList(Command[None]):
    """You opened it to send it, or skipped it."""

    command = "send_list.leave"
    decision_id: UUID
    how: Literal["opened", "skipped"]

    async def apply(self, session: AsyncSession) -> Done[None]:
        card = await get_decision(session, self.decision_id, lock=True)
        there = select(SendListLeft.id).where(SendListLeft.decision_id == card.id)
        gone = (await session.execute(there)).first() is not None
        if card.kind not in {HAND_OFF.name, DRAFT.name} or card.state != DecisionState.OPEN or gone:
            raise NotToSendError
        values = {"id": uuid.uuid7(), "user_id": await require_user(session), "decision_id": card.id, "how": self.how}
        await session.execute(insert(SendListLeft).values(**values))
        if card.kind == HAND_OFF.name:
            answer = ConfirmAnswer(confirmed=self.how == "opened")
            await AnswerDecision(decision_id=card.id, version=card.version, answer=answer).apply(session)
        title = card_view(card, await database_now(session)).payload.title
        return Done(f"{'Opened' if self.how == 'opened' else 'Skipped'}: {title}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.briefing.examples import example_message  # noqa: PLC0415 - examples raise cards

        return cls(decision_id=await example_message(session), how="skipped")


class SetSendListTime(Command[RoutineView | None]):
    """At a time of its own, as a check-in; or, with no time, in the wrap again."""

    command = "send_list.set_time"
    at: AtTime | None

    async def apply(self, session: AsyncSession) -> Done[RoutineView | None]:
        routines = {each.shipped: each for each in await list_routines(session) if each.shipped is not None}
        own, wrap = routines.get(Shipped.SEND_LIST), routines.get(Shipped.WRAP)
        if self.at is None:
            if wrap is None:
                raise NoWrapError
            await _in_the_wrap(session, wrap, on=True)
            if own is not None:
                await session.execute(delete(Routine).where(Routine.name == own.runs_as))
                await session.execute(delete(RoutinePart).where(RoutinePart.routine_id == own.id))
                await session.execute(delete(MadeRoutine).where(MadeRoutine.id == own.id))
            return Done("Your send list is in the evening wrap", None)
        if wrap is not None:
            await _in_the_wrap(session, wrap, on=False)
        spec = own.spec if own else RoutineSpec(name=_TITLE, schedule=self.at, parts=(_part(on=True),))
        routine_id = await write_routine(session, spec.model_copy(update={"schedule": self.at}), own, Shipped.SEND_LIST)
        now = next(each for each in await list_routines(session) if each.id == routine_id)
        if not now.is_on:
            await turn_on(session, now)
        return Done(f"Your send list comes at {self.at.at:%H:%M}, on its own", now)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(at=AtTime.model_validate({"at": "17:00", "days": [0, 1, 2, 3, 4]}))


def _part(*, on: bool) -> RoutinePartSpec:
    return RoutinePartSpec(is_on=on, part=BuiltInPart(kind=NAME))


async def _in_the_wrap(session: AsyncSession, wrap: RoutineView, *, on: bool) -> None:
    """The part on or off, where you put it; at the end if you had taken it out."""
    spec, is_it = wrap.spec, [isinstance(each.part, BuiltInPart) and each.part.kind == NAME for each in wrap.parts]
    parts = [
        each.model_copy(update={"is_on": on}) if its else each for each, its in zip(spec.parts, is_it, strict=True)
    ]
    if on and not any(is_it):
        parts.append(_part(on=True))
    await write_routine(session, spec.model_copy(update={"parts": tuple(parts)}), wrap)
