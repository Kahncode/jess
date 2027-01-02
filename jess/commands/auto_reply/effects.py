"""
Turning on Gmail's automatic reply, and turning it off (D207), as effects that always ask.

The card has the account, the dates, who gets it and the whole text, and `secrets` lets out exactly that. The reply that
is there is read before the card and again before the change: another one by then asks again. So one you set in Gmail
never goes without a card that shows it.
"""

from abc import abstractmethod
from typing import Annotated, ClassVar
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.auto_reply.away import Away, away_during
from jess.commands.auto_reply.opening import open_auto_reply
from jess.commands.auto_reply.recording import RecordReply, target_of
from jess.commands.auto_reply.saying import Audience, days, moment, said_now, until, who
from jess.commands.connections.views import read_row
from jess.commands.decisions.templates import Fact, PlainText
from jess.commands.decisions.views import database_now
from jess.commands.effects.actions import (
    Declared,
    Doing,
    Effect,
    EffectFailedError,
    TargetState,
    register_effect,
)
from jess.commands.effects.limits import Limit
from jess.commands.layer import Actor, execute
from jess.commands.mail.organizing_effects import NoAnswerFromMailError
from jess.commands.zones import zone_or_utc
from jess.providers.auto_reply import AutoReplyProvider
from jess.providers.problems import PermissionMissingError, ProviderError, UnreachableError
from jess.providers.registry import auto_reply_page
from jess.providers.writing import WriteError
from shared.reply_contract import AutoReply, ReplyAction
from shared.secrets_contract import Connection
from shared.sign_in_contract import Provider

_NOW = "In Gmail now"
ReplyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class _Replying(Effect):
    provider: ClassVar[Provider | None] = Provider.GOOGLE
    limit = Limit.EACH_TIME
    connection: Connection
    connection_id: UUID
    space_id: UUID
    # The account's name, for the card
    account: PlainText
    # Your time zone when it was asked for, for the card
    zone: str
    # It changes the one Jess set, as the time off it is for did: its row, and what changed
    follows: UUID | None = None
    why: PlainText | None = None

    @property
    def _zone(self) -> ZoneInfo:
        return ZoneInfo(self.zone)

    @abstractmethod
    def reply(self, now: AutoReply) -> AutoReply:
        """The whole of what is written. `now`: what is there."""

    @abstractmethod
    def _done(self) -> str:
        """For Activity."""

    @property
    def matter(self) -> str:
        """One question for the account, so a card takes the place of the one before. Another for each time of a time off."""
        return (
            target_of(self.connection_id) if self.follows is None else f"{target_of(self.connection_id)}/{self._when}"
        )

    @property
    def _when(self) -> str:
        """Of what changed: a no to these dates is none to the next ones the time off takes."""
        return str(self.follows)

    def _away(self) -> Away | None:
        return None

    async def read_target(self, doing: Doing) -> TargetState | None:
        now = await self._read(await self._open(doing))
        async with doing.work.outside_run().transaction() as session:
            said = said_now(now, self._zone, await database_now(session))
        return TargetState(version=now.version, facts={_NOW: said}, reply=now)

    def declare(self, target: TargetState | None) -> Declared:
        reply = self.reply(target.reply if target and target.reply else AutoReply(on=False))
        return Declared(
            connection=self.connection,
            space_id=self.space_id,
            target=target_of(self.connection_id),
            matter=self.matter,
            text=reply.text if reply.on else None,
            reaches_others=reply.on,
            undoable=True,
            asks=self.no_label if self.follows is None else "Leave it as it is",
            reply=reply,
        )

    def facts(self, target: TargetState | None) -> list[Fact]:
        why = [Fact(label="Why", value=self.why)] if self.why else []
        now = [Fact(label=_NOW, value=target.facts[_NOW])] if target and target.facts.get(_NOW) != "None" else []
        return [*why, Fact(label="Account", value=self.account), *now]

    def for_checker(self, target: TargetState | None) -> list[Fact]:  # noqa: ARG002 - it always asks you
        return [Fact(label="Automatic reply", value="Whoever writes gets it")]

    async def page(self, session: AsyncSession) -> str | None:
        account = await read_row(session, self.connection_id)
        return auto_reply_page(Provider(account.provider), account.name)

    async def _open(self, doing: Doing) -> AutoReplyProvider:
        """Raises `EffectFailedError` when the account doesn't allow it, or can't be used."""
        try:
            async with doing.work.outside_run().transaction() as session:
                return await open_auto_reply(session, doing.client, self.connection_id)
        except PermissionMissingError:
            words = "Automatic replies are off for this account"
        except ProviderError:
            words = "I can't use this mailbox now: look at the account in Connections"
        raise EffectFailedError(words)

    async def _read(self, provider: AutoReplyProvider) -> AutoReply:
        try:
            return await provider.read()
        except ProviderError:
            words = "The mailbox isn't answering now"
            raise EffectFailedError(words) from None

    async def perform(self, doing: Doing) -> None:
        provider = await self._open(doing)
        before = await self._read(provider)
        if before.version != doing.version:
            words = "The automatic reply changed in Gmail meanwhile, so I left it as it is"
            raise EffectFailedError(words)
        after = await _write(provider, self.reply(before))
        # Whatever became of the run: it changed, so there is something to undo
        async with doing.work.outside_run().transaction() as session:
            away = self._away()
            if away is None and after.on and after.starts_at and after.ends_at:
                # Written after the reply was asked for, as when its own card waited
                zone = await zone_or_utc(session)
                away = await away_during(session, self.space_id, after.starts_at, after.ends_at, zone)
            said = RecordReply(
                effect_id=UUID(doing.key),
                connection_id=self.connection_id,
                space_id=self.space_id,
                before=before,
                after=after,
                away=away,
                summary=self._done(),
            )
            await execute(session, said, actor=Actor.JESS)


async def _write(provider: AutoReplyProvider, wanted: AutoReply) -> AutoReply:
    try:
        return await provider.change(wanted)
    except UnreachableError:
        pass  # read below: it may have been changed
    except WriteError, ProviderError:
        words = "Gmail or my own rules don't let me change the automatic reply"
        raise EffectFailedError(words) from None
    try:
        now = await provider.read()
    except ProviderError:
        raise NoAnswerFromMailError from None
    if now != wanted:
        raise NoAnswerFromMailError
    return now


@register_effect
class TurnOnReply(_Replying):
    action = ReplyAction.TURN_ON.value
    does = "turn on automatic replies"
    happened, did_not = "It is on", "It isn't"
    yes_label, no_label = "Turn it on", "Don't"
    starts_at: AwareDatetime
    # The moment it stops
    ends_at: AwareDatetime
    audience: Audience
    text: ReplyText
    away: Away | None = None

    def reply(self, now: AutoReply) -> AutoReply:  # noqa: ARG002 - it takes the place of all of it
        return AutoReply(
            on=True,
            text=self.text,
            contacts_only=self.audience is Audience.CONTACTS,
            organization_only=self.audience is Audience.ORGANIZATION,
            starts_at=self.starts_at,
            ends_at=self.ends_at,
        )

    @property
    def _when(self) -> str:
        return f"{self.follows}/{self.starts_at.isoformat()}/{self.ends_at.isoformat()}"

    def _away(self) -> Away | None:
        return self.away

    def title(self) -> str:
        return "Turn on an automatic reply" if self.follows is None else "Change the dates of your automatic reply"

    def _done(self) -> str:
        return f"Turned on an automatic reply: {days(self.starts_at, self.ends_at, self._zone)}"

    def facts(self, target: TargetState | None) -> list[Fact]:
        return [
            *super().facts(target),
            Fact(label="From", value=moment(self.starts_at, self._zone)),
            Fact(label="Until", value=until(self.ends_at, self._zone)),
            Fact(label="Who gets it", value=who(self.audience)),
        ]

    def quoted(self, target: TargetState | None) -> str | None:  # noqa: ARG002
        return self.text


@register_effect
class TurnOffReply(_Replying):
    action = ReplyAction.TURN_OFF.value
    does = "turn off automatic replies"
    happened, did_not = "It is off", "It is still on"
    yes_label, no_label = "Turn it off", "Leave it on"

    def reply(self, now: AutoReply) -> AutoReply:
        """Its text stays in Gmail, as when you turn it off there."""
        return now.model_copy(update={"on": False})

    def title(self) -> str:
        return "Turn off your automatic reply"

    def _done(self) -> str:
        return "Turned off the automatic reply"
