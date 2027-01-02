"""
The tools on Gmail's automatic reply (features §7b, D207): turned on or off when the user asks in a chat, always with a card.

The model says for when, for whom and what to say. The `drafting` role writes the text, and code finds the account.
Where the account doesn't let Jess do it, the user gets the text and Gmail's page instead.
"""

from datetime import date, timedelta
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.auto_reply.away import away_during
from jess.commands.auto_reply.effects import TurnOffReply, TurnOnReply
from jess.commands.auto_reply.opening import accounts_in, is_allowed
from jess.commands.auto_reply.saying import Audience
from jess.commands.auto_reply.writing import Wish, write_reply
from jess.commands.calendars.days import starts
from jess.commands.connections.views import AccountKind, vault_name
from jess.commands.decisions.views import database_now
from jess.commands.effects.requesting import RequestEffect
from jess.commands.layer import CommandError
from jess.commands.zones import current_zone
from jess.db.connection_models import Connection
from jess.outside.sources import Whose, declare
from jess.providers.registry import auto_reply_page
from jess.tools.effects import EffectResult, run_effect
from jess.tools.registry import CHAT_ONLY, Call, Result, tool
from shared.sign_in_contract import Provider


class CantReplyError(CommandError):
    code = "cant_set_auto_reply"


class WhichAccount(BaseModel):
    """`connection_id`: of an account, when the user has several. `space_id`: or its space."""

    model_config = ConfigDict(extra="forbid")
    connection_id: UUID | None = None
    space_id: UUID | None = None


class NewReply(WhichAccount):
    """`first` and `last`: whole days, both away. `who`: everyone unless the user says otherwise."""

    first: date
    last: date
    who: Audience = Audience.EVERYONE
    # What the user wants said, or changed in `now_says`, in their words
    say: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)] | None = None
    # The text to change, whole, when the user asks for a change
    now_says: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)] | None = None
    # By its code, only when the user asks for another than theirs
    language: Annotated[str, StringConstraints(pattern=r"^[a-z]{2}$")] | None = None

    @model_validator(mode="after")
    def _forward(self) -> Self:
        if self.last < self.first:
            msg = "The last day is before the first"
            raise ValueError(msg)
        return self


class ReplyByHand(BaseModel):
    """`page`: Gmail's, where the user turns it on."""

    problem: str
    page: str


class ReplyResult(BaseModel):
    """`asked`: what became of it. None: I may not turn it on there, so the user does, as `by_hand` says."""

    text: str | None = None
    asked: EffectResult | None = None
    by_hand: ReplyByHand | None = Field(default=None)


# The text is what the user's own words and dates made
declare(ReplyResult, Whose.YOURS)
declare(ReplyByHand, Whose.YOURS)

_NOT_ALLOWED = (
    "This account doesn't let me turn on an automatic reply. Settings, Connections has the switch, and the user can turn"
    " the reply on in Gmail"
)


async def _account(session: AsyncSession, wanted: WhichAccount) -> Connection:
    found = await accounts_in(session, wanted.space_id)
    if wanted.connection_id is not None:
        found = [each for each in found if each.id == wanted.connection_id]
    if len(found) == 1:
        return found[0]
    if not found:
        words = "No such account is connected"
        raise CantReplyError(words)
    words = f"Say which account: {', '.join(f'{each.name} ({each.id})' for each in found)}"
    raise CantReplyError(words)


def _shared(account: Connection, zone: str) -> dict[str, object]:
    return {
        "connection": vault_name(account),
        "connection_id": account.id,
        "space_id": account.space_id,
        "account": account.name[:200],
        "zone": zone,
    }


@tool(
    "mail_auto_reply",
    "Turn on Gmail's automatic reply for the days the user is away, when they ask for one or say yes to your offer. Give"
    " what they want said in `say`, never the finished text: it is written the way they write. A card always shows the"
    " text, the dates and who gets it, and nothing changes before their yes. To change one you wrote, give its text in"
    " `now_says` and the change in `say`. With `by_hand`, give the user the page as a link and the whole text to copy.",
    NewReply,
    answers=ReplyResult,
    given_to=CHAT_ONLY,
    commands=(RequestEffect,),
)
async def turn_on(call: Call, new: NewReply) -> Result:
    async with call.transaction() as session:
        account, zone = await _account(session, new), await current_zone(session)
        starts_at, ends_at = starts(new.first, zone), starts(new.last + timedelta(days=1), zone)
        if ends_at <= await database_now(session):
            words = "Those days are over"
            raise CantReplyError(words)
        if new.who is Audience.ORGANIZATION and account.kind != AccountKind.WORK:
            words = "Only a work account can keep the reply to its organization"
            raise CantReplyError(words)
        away = await away_during(session, account.space_id, starts_at, ends_at, zone)
    wish = Wish(
        connection_id=account.id,
        space_id=account.space_id,
        starts_at=starts_at,
        ends_at=ends_at,
        zone=zone,
        say=new.say,
        now_says=new.now_says,
        language=new.language,
    )
    text = await write_reply(call.held, wish)
    if not is_allowed(account):
        page = auto_reply_page(Provider(account.provider), account.name)
        content = ReplyResult(text=text, by_hand=ReplyByHand(problem=_NOT_ALLOWED, page=page))
        return Result("Wrote an automatic reply to turn on in Gmail", content)
    effect = TurnOnReply.model_validate(
        _shared(account, zone.key)
        | {"starts_at": starts_at, "ends_at": ends_at, "audience": new.who, "text": text, "away": away}
    )
    made = await run_effect(call, effect)
    assert isinstance(made.content, EffectResult)  # noqa: S101 - what it answers
    return Result(made.said, ReplyResult(text=text, asked=made.content), made.decision_id)


@tool(
    "mail_auto_reply_off",
    "Turn off Gmail's automatic reply, when the user asks. A card asks first.",
    WhichAccount,
    answers=ReplyResult,
    given_to=CHAT_ONLY,
    commands=(RequestEffect,),
)
async def turn_off(call: Call, which: WhichAccount) -> Result:
    async with call.transaction() as session:
        account, zone = await _account(session, which), await current_zone(session)
    if not is_allowed(account):
        page = auto_reply_page(Provider(account.provider), account.name)
        return Result("Can't turn off the reply", ReplyResult(by_hand=ReplyByHand(problem=_NOT_ALLOWED, page=page)))
    made = await run_effect(call, TurnOffReply.model_validate(_shared(account, zone.key)))
    assert isinstance(made.content, EffectResult)  # noqa: S101 - what it answers
    return Result(made.said, ReplyResult(asked=made.content), made.decision_id)
