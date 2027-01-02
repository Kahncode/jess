"""
Raising a card, at most once per matter (features §9).

`matter_key` names the matter, and `material` the state it was raised with:

- No card for the matter: a new one.
- An open card: kept as it is while nothing material changed; otherwise it takes the new payload, as a new version,
  so an answer to the old one is refused.
- A closed card (answered, dismissed or expired): not raised again until something material changed. Only a change you
  said yes to may be asked again (`again_after_yes`), when it is no longer so.
"""

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import AwareDatetime, StringConstraints
from sqlalchemy import insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import ActionRef, expire
from jess.commands.decisions.expiry import expire_decision
from jess.commands.decisions.kinds import ApprovalKind, get_kind
from jess.commands.decisions.templates import QuestionPayload, Template
from jess.commands.decisions.views import (
    DecisionState,
    DecisionView,
    card_view,
    database_now,
    is_due,
    item_space,
)
from jess.commands.layer import AgentsRight, Command, CommandError, Done
from jess.db.models import Decision
from jess.db.user import require_user
from jess.jobs import defer_at

KindName = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.]{0,79}$")]
MatterKey = Annotated[str, StringConstraints(min_length=1, max_length=200)]
Material = Annotated[str, StringConstraints(max_length=200)]


class WrongTemplateError(CommandError):
    code = "wrong_template"

    def __init__(self, kind: str, template: Template) -> None:
        super().__init__(f"The kind {kind} asks with the {template.value} template")


class GuardedKindError(CommandError):
    code = "guarded_kind"

    def __init__(self, kind: str) -> None:
        super().__init__(f"Only its own code raises a card of the kind {kind}")


class UndatedCardError(RuntimeError):
    """Its kind doesn't say why a card of it may have no time to decide by (features §9b): a mistake in code."""

    def __init__(self, kind: str) -> None:
        super().__init__(f"A card of the kind {kind} needs a time to decide by")


@dataclass(frozen=True)
class Card:
    kind: str
    template: Template
    payload: dict[str, Any]
    action: dict[str, Any] | None
    matter_key: str
    material: str
    item_id: UUID | None
    decide_by: datetime | None
    expires_at: datetime | None
    about: dict[str, Any] | None = None


async def _latest(session: AsyncSession, matter_key: str) -> Decision | None:
    # Until the transaction ends: two raises of one matter take turns
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"decision:{await require_user(session)}:{matter_key}"},
    )
    statement = (
        select(Decision)
        .where(Decision.matter_key == matter_key)
        .order_by(Decision.created_at.desc(), Decision.id.desc())
        .limit(1)
        .with_for_update()
    )
    return (await session.execute(statement)).scalar_one_or_none()


async def expire_due(session: AsyncSession, matter_key: str) -> Decision | None:
    """The matter's latest card, marked expired first when it is due and its job hasn't run yet."""
    latest, now = await _latest(session, matter_key), await database_now(session)
    if latest is not None and is_due(latest, now):
        await expire(session, latest, now)
    return latest


def _approved(card: Decision) -> bool:
    return card.state == DecisionState.ANSWERED and (card.answer or {}).get("approved") is True


def _values(card: Card) -> dict[str, Any]:
    names = ("kind", "template", "payload", "action", "material", "item_id", "decide_by", "expires_at", "about")
    return {name: getattr(card, name) for name in names}


async def raise_card(
    session: AsyncSession,
    card: Card,
    *,
    again: bool = False,
    again_after_yes: bool = False,
    again_once_closed: bool = False,
) -> Done[DecisionView | None]:
    if card.decide_by is None and get_kind(card.kind).undated is None:
        raise UndatedCardError(card.kind)
    now = await database_now(session)
    latest = await expire_due(session, card.matter_key)
    again = again or (again_once_closed and latest is not None and latest.state != DecisionState.OPEN)
    again = again or (again_after_yes and latest is not None and _approved(latest))
    if latest is not None and latest.material == card.material and not again:
        # Raised already with this material state: open, it stays as it is; closed, it stays closed
        view = card_view(latest, now) if latest.state == DecisionState.OPEN else None
        return Done("Raised already", view)
    if latest is not None and latest.state == DecisionState.OPEN:
        statement = update(Decision).where(Decision.id == latest.id)
        await session.execute(statement.values(**_values(card), version=Decision.version + 1))
        decision_id, verb = latest.id, "Asked again"
    else:
        decision_id, verb = uuid.uuid7(), "Asked"
        await session.execute(
            insert(Decision).values(
                id=decision_id,
                user_id=await require_user(session),
                matter_key=card.matter_key,
                state=DecisionState.OPEN.value,
                version=1,
                **_values(card),
            )
        )
    if get_kind(card.kind).own_times:
        from jess.commands.decisions.while_off import wait_while_off  # noqa: PLC0415 - time off asks with cards

        raised = select(Decision).where(Decision.id == decision_id).execution_options(populate_existing=True)
        await wait_while_off(session, [(await session.execute(raised)).scalar_one()])
    if card.expires_at is not None:
        await defer_at(session, card.expires_at, expire_decision, decision_id=str(decision_id))
    statement = select(Decision).where(Decision.id == decision_id).execution_options(populate_existing=True)
    row = (await session.execute(statement)).scalar_one()
    view = card_view(row, now)
    return Done(f"{verb}: {view.payload.title}", view, space_id=await item_space(session, card.item_id))


class RaiseDecision(Command[DecisionView | None]):
    """
    Raise a question card: choose, confirm or fill in.

    Its value is the open card, or None when the matter was closed with this material state already.
    """

    command = "decisions.raise"
    apart = True
    agents_right = AgentsRight.ASK_YOU
    kind: KindName
    matter_key: MatterKey
    # The state the matter is raised with: a closed card is raised again only once it differs
    material: Material = ""
    payload: QuestionPayload
    item_id: UUID | None = None
    decide_by: AwareDatetime | None = None
    expires_at: AwareDatetime | None = None
    # What its kind keeps with it, which `beside` and the answer read
    about: dict[str, Any] | None = None
    # Also when it was raised with this material already: an open card takes the new words, a closed one opens again
    again: bool = False

    async def apply(self, session: AsyncSession) -> Done[DecisionView | None]:
        kind = get_kind(self.kind)
        if kind.template != self.payload.template:
            raise WrongTemplateError(self.kind, kind.template)
        card = Card(
            self.kind,
            kind.template,
            self.payload.model_dump(mode="json"),
            None,
            self.matter_key,
            self.material,
            self.item_id,
            self.decide_by,
            self.expires_at,
            self.about,
        )
        return await raise_card(session, card, again=self.again)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.decisions.examples import example_question  # noqa: PLC0415 - examples raise cards

        return cls.model_validate((await example_question(session)).model_dump())


class RaiseApproval(Command[DecisionView | None]):
    """
    Raise an approval for an action, which its kind writes the card from. A yes runs exactly that action.

    Build it with `approval`, from the action itself. The action is its matter's material state: a card answered or
    dismissed is raised again only for a different action.
    """

    command = "decisions.raise_approval"
    apart = True
    kind: KindName
    matter_key: MatterKey
    action: ActionRef
    item_id: UUID | None = None
    decide_by: AwareDatetime | None = None
    expires_at: AwareDatetime
    # Also when you said yes to this very action before. Only for one that is known not to be so any more
    again_after_yes: bool = False
    # What code knows of why it asks, for the card alone: no part of the action, so another reason never asks again
    about: dict[str, Any] | None = None

    async def apply(self, session: AsyncSession) -> Done[DecisionView | None]:
        kind = get_kind(self.kind)
        if not isinstance(kind, ApprovalKind):
            raise WrongTemplateError(self.kind, kind.template)
        if kind.guarded:
            raise GuardedKindError(self.kind)
        action = self.action.build()
        material = hashlib.sha256(json.dumps(self.action.model_dump(mode="json"), sort_keys=True).encode()).hexdigest()
        card = Card(
            self.kind,
            Template.APPROVE,
            kind.describe_for(action, self.about).model_dump(mode="json"),
            ActionRef.of(action).model_dump(mode="json"),
            self.matter_key,
            material,
            self.item_id,
            self.decide_by,
            self.expires_at,
            self.about,
        )
        return await raise_card(session, card, again_after_yes=self.again_after_yes)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.decisions.examples import example_approval_command  # noqa: PLC0415

        return cls.model_validate((await example_approval_command(session)).model_dump())


def approval(  # noqa: PLR0913 - the card's fields
    kind: ApprovalKind,
    action: Command[Any],
    *,
    matter_key: str,
    expires_at: datetime,
    item_id: UUID | None = None,
    decide_by: datetime | None = None,
    again_after_yes: bool = False,
    about: dict[str, Any] | None = None,
) -> RaiseApproval:
    """The command that raises an approval for this exact action."""
    return RaiseApproval(
        kind=kind.name,
        matter_key=matter_key,
        action=ActionRef.of(action),
        item_id=item_id,
        decide_by=decide_by,
        expires_at=expires_at,
        again_after_yes=again_after_yes,
        about=about,
    )
