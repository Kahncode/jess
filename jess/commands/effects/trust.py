"""
What you let Jess do alone (features §9, tech §2.6): your rules, and the list of what each connection can do.

A rule comes from the tick on a card or from Settings, never from a run. Each keeps how far code lets its action go, and
the database refuses a rule beyond it (`trust_rules.ceiling`). An action with no rule asks, as D119 says.
"""

import uuid
from typing import Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.actions import OWN, Declared, Effect, OwnAction, allowable
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.commands.spaces import SpaceNotFoundError
from jess.db.effect_models import TrustRuleRow
from jess.db.models import Connection as ConnectionRow
from jess.db.models import Space
from jess.db.user import require_user
from shared.effect_contract import LADDER, ActionName, Address, Level, TrustRule
from shared.secrets_contract import Connection
from shared.sign_in_contract import Provider, connection_name


class TrustRuleView(BaseModel):
    id: UUID
    space_id: UUID
    # None: whoever the action reaches
    recipient: str | None
    level: Level


class ActionView(BaseModel):
    action: str
    # After "Jess may": "move events"
    does: str
    # The most you can allow
    ceiling: Level
    # With no rule, Jess asks: only what touches you alone, and can be undone, is done at once when you ask for it
    rules: list[TrustRuleView]


class ConnectionActions(BaseModel):
    """What Jess can do through one connection; `jess`: what goes through none."""

    connection: str
    name: str
    actions: list[ActionView]


class TrustRuleNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such permission")


class NoSuchActionError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No connection of yours has this action")


class AboveCeilingError(CommandError):
    code = "above_ceiling"

    def __init__(self, ceiling: Level) -> None:
        says = "always asks" if ceiling is Level.ASK else "always tells you after"
        super().__init__(f"Jess {says} for this")


async def _connections(session: AsyncSession) -> list[tuple[str, str, Provider | None]]:
    query = select(ConnectionRow.provider, ConnectionRow.id, ConnectionRow.name).order_by(ConnectionRow.id)
    rows = [(Provider(row[0]), row[1], row[2]) for row in (await session.execute(query)).all()]
    return [(OWN, "Jess", None), *((connection_name(which, id_), name, which) for which, id_, name in rows)]


async def list_actions(session: AsyncSession) -> list[ConnectionActions]:
    """Every connection that can do something, with its actions as code registered them, and your rules."""
    rules: dict[tuple[str, str], list[TrustRuleView]] = {}
    for row in (await session.execute(select(TrustRuleRow).order_by(TrustRuleRow.id))).scalars():
        view = TrustRuleView(id=row.id, space_id=row.space_id, recipient=row.recipient, level=Level(row.level))
        rules.setdefault((row.connection, row.action), []).append(view)
    found = []
    for connection, name, provider in await _connections(session):
        actions = [
            ActionView(
                action=action,
                does=effect.does,
                ceiling=effect.limit.ceiling,
                rules=rules.get((connection, action), []),
            )
            for action, effect in sorted(allowable().items())
            if effect.provider == provider
        ]
        if actions:
            found.append(ConnectionActions(connection=connection, name=name, actions=actions))
    return found


async def _save(session: AsyncSession, effect: type[Effect] | OwnAction, rule: TrustRule) -> TrustRuleView:
    values = {
        "id": uuid.uuid7(),
        "user_id": await require_user(session),
        "connection": rule.connection,
        "action": rule.action,
        "space_id": rule.space,
        "recipient": rule.recipient,
        "level": rule.level.value,
        "ceiling": effect.limit.ceiling.value,
    }
    new = insert(TrustRuleRow).values(**values)
    kept = new.on_conflict_do_update(
        index_elements=["user_id", "connection", "action", "space_id", "recipient"],
        set_={"level": new.excluded.level, "ceiling": new.excluded.ceiling},
    ).returning(TrustRuleRow.id)
    rule_id = (await session.execute(kept)).scalar_one()
    return TrustRuleView(id=rule_id, space_id=rule.space, recipient=rule.recipient, level=rule.level)


async def allow(session: AsyncSession, effect: Effect, declared: Declared) -> None:
    """The tick, inside the command of its yes: told from now on, for each recipient it named, or in the space."""
    people = [each.address for each in declared.recipients] if effect.does_for is not None else []
    for recipient in people or [None]:
        rule = TrustRule(
            connection=declared.connection,
            action=effect.action,
            space=declared.space_id,
            recipient=recipient,
            level=Level.TELL,
        )
        # One that is silent already stays so
        silent = select(func.count()).where(
            TrustRuleRow.connection == declared.connection,
            TrustRuleRow.action == effect.action,
            TrustRuleRow.space_id == declared.space_id,
            TrustRuleRow.recipient.is_not_distinct_from(recipient),
            TrustRuleRow.level == Level.SILENT.value,
        )
        if not (await session.execute(silent)).scalar_one():
            await _save(session, type(effect), rule)


class SetTrustRule(Command[TrustRuleView]):
    """Allow an action of a connection in a space, for everyone or one recipient, or have it always ask."""

    command = "trust.set_rule"
    connection: Connection
    action: ActionName
    space_id: UUID
    recipient: Address | None = None
    level: Level

    async def apply(self, session: AsyncSession) -> Done[TrustRuleView]:
        effect = allowable().get(self.action)
        known = {connection: provider for connection, _, provider in await _connections(session)}
        if effect is None or self.connection not in known or known[self.connection] != effect.provider:
            raise NoSuchActionError
        if isinstance(effect, OwnAction) and self.recipient is not None:
            raise NoSuchActionError
        if LADDER.index(self.level) > LADDER.index(effect.limit.ceiling):
            raise AboveCeilingError(effect.limit.ceiling)
        name = (await session.execute(select(Space.name).where(Space.id == self.space_id))).scalar_one_or_none()
        if name is None:
            raise SpaceNotFoundError
        wanted = TrustRule(
            connection=self.connection,
            action=self.action,
            space=self.space_id,
            recipient=self.recipient,
            level=self.level,
        )
        rule = await _save(session, effect, wanted)
        whom = f" for {self.recipient}" if self.recipient else ""
        says = {Level.ASK: "Asks", Level.TELL: "Tells you after", Level.SILENT: "Just does it"}[self.level]
        return Done(f"{says}: {effect.does} in {name}{whom}", rule, space_id=self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.effects.examples import example_effect  # noqa: PLC0415 - examples use the commands

        effect = await example_effect(session)
        rule = {"connection": OWN, "action": effect.action, "space_id": effect.space_id}
        return cls.model_validate(rule | {"recipient": "marta@example.com", "level": Level.TELL})


class RemoveTrustRule(Command[None]):
    """Jess asks again for what the rule allowed."""

    command = "trust.remove_rule"
    rule_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        removed = delete(TrustRuleRow).where(TrustRuleRow.id == self.rule_id).returning(TrustRuleRow)
        if (row := (await session.execute(removed)).scalar_one_or_none()) is None:
            raise TrustRuleNotFoundError
        known = allowable().get(row.action)
        does = known.does if known is not None else row.action
        whom = f" for {row.recipient}" if row.recipient else ""
        return Done(f"No longer allowed by a rule: {does}{whom}", None, space_id=row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        for_one = (await SetTrustRule.example(session)).model_copy(update={"recipient": "anna@example.com"})
        rule = await execute(session, for_one, actor=Actor.YOU)
        return cls(rule_id=rule.value.id)
