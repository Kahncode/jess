"""
Putting one of your own events back as it was (tech §2.7, §5.1): your undo is its own yes, for that one change.

`secrets` lets a write to your events out only with a grant or a rule, so an undo makes a grant, used at once. Never in a
run, which can't pass one on: a run's change to your events is an effect.
"""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from jess.commands.connections.broker import calendars_through
from jess.commands.secrets.calling import Sent
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import EffectNotAllowedError, SecretsUnavailableError, VaultCannotOpenError
from jess.providers.problems import UnreachableError
from jess.providers.writing import CalendarRef, EventContent, KeptEvent, WriteRefusedError, change_to
from shared.calendar_contract import EventChange, OwnEventAction, event_target
from shared.effect_contract import Claim, Grant
from shared.sign_in_contract import SignedInAccount

_GOOD_FOR = timedelta(minutes=5)


@dataclass(frozen=True)
class YourAccount:
    client: SecretsClient
    account: SignedInAccount
    space_id: UUID

    async def put_back(
        self, calendar: CalendarRef, event_id: str, kept: KeptEvent, to: EventContent | None
    ) -> str | None:
        """Its new version, None once deleted. Raises as the provider's writes do."""
        change = change_to(kept.content, to, brings_back=kept.deleted)
        claim = await self._allowed(event_target(calendar.name, event_id), kept.etag, change)
        provider = calendars_through(self.client.for_effect(claim, Sent()), self.account)
        try:
            if change.deletes:
                await provider.delete_event(calendar, event_id, kept.etag)
                return None
            return await provider.change_own_event(calendar, event_id, kept.etag, change, tell_guests=False)
        except EffectNotAllowedError:
            raise WriteRefusedError from None

    async def _allowed(self, target: str, version: str, change: EventChange) -> Claim:
        same: dict[str, Any] = {
            "action": OwnEventAction.PUT_BACK,
            "target": target,
            "version": version,
            "digest": hashlib.sha256(change.model_dump_json().encode()).hexdigest(),
            "event": change,
        }
        account, grant_id = self.account, uuid.uuid7()
        expires_at = datetime.now(UTC) + _GOOD_FOR
        grant = Grant(id=grant_id, user=account.user, connection=account.connection, expires_at=expires_at, **same)
        try:
            await self.client.keep_grant(grant)
        except SecretsUnavailableError, VaultCannotOpenError:
            raise UnreachableError from None
        asked = {"reaches_others": False, "undoable": True, "tainted": False, "answers_you": False}
        return Claim.model_validate({"space": self.space_id, "grant": grant_id} | same | asked)
