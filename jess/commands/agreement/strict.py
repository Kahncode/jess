"""
A strict line of how to work with you, offered once as a scheduling rule (features §6, D106).

The line itself is only read by Jess. A model says which built-in rule it would be (`strict_run`), a card shows that
rule, and only your yes makes it: an ordinary rule from then on, which stays when the line goes. A line is the matter
of its card, so it is offered again only once it reads differently.
"""

import hashlib
from collections.abc import Collection, Sequence
from typing import Any, Self, override
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import RuleBeside
from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionState, DecisionView, get_decision
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.scheduling.kinds import HoursRule, LongestTaskRule, OwnWordsRule, Strength
from jess.commands.scheduling.rules import AddRule, ChangeRule, NewRule, RuleView, list_rules
from jess.commands.scheduling.scope import Scope, ScopeView
from jess.db.models import Decision, Space
from jess.db.scheduling_models import SINGLE_KINDS

KIND = "agreement.rule"
_KEEP = "keep"
_OPTIONS = [
    Option(key=Strength.ASK_FIRST, label="Yes, and ask me before breaking it"),
    Option(key=Strength.WHEN_POSSIBLE, label="Yes, when it is possible"),
    Option(key=_KEEP, label="No, just keep it in mind"),
]
_WHY = "Here I only read it. As a rule, every plan follows it, and you change it in Schedule rules."
_LINE_SHOWN = 80


class _About(BaseModel):
    """What the card keeps: the rule a yes makes."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    rule: NewRule


def _page(space_id: UUID | None) -> str:
    return f"{KIND}:{space_id or 'yours'}:"


def _matter(space_id: UUID | None, line: str) -> str:
    """Case, spaces and the final stop don't make another line."""
    said = " ".join(line.casefold().split()).rstrip(". ")
    return _page(space_id) + hashlib.sha256(said.encode()).hexdigest()


async def not_offered(session: AsyncSession, space_id: UUID | None, lines: Sequence[str]) -> list[str]:
    """Those no card was ever raised for."""
    query = select(Decision.matter_key).where(Decision.matter_key.in_([_matter(space_id, line) for line in lines]))
    offered = set((await session.execute(query)).scalars())
    return [line for line in lines if _matter(space_id, line) not in offered]


async def close_gone(session: AsyncSession, space_id: UUID | None, lines: Collection[str]) -> None:
    """In the command that saves the page: an offer still open for a line that isn't there any more is closed."""
    there = {_matter(space_id, line) for line in lines}
    query = select(Decision).where(
        Decision.state == DecisionState.OPEN, Decision.matter_key.startswith(_page(space_id), autoescape=True)
    )
    for row in (await session.execute(query.with_for_update())).scalars().all():
        if row.matter_key not in there:
            await close(session, row, DecisionState.DISMISSED, None)


async def _settled(session: AsyncSession, new: NewRule) -> tuple[RuleView | None, NewRule]:
    """
    The rule it takes the place of, as a second of its kind would contradict it, and the rule as it would then be.

    Hours keep what the line doesn't say: the days of a rule that names its windows, or the other way round.
    """
    parameters = new.parameters
    for rule in await list_rules(session):
        same_scope = Scope(**rule.applies_to.model_dump(exclude={"name"})) == new.applies_to
        if not same_scope or rule.parameters.kind != parameters.kind:
            continue
        if isinstance(parameters, HoursRule) and isinstance(rule.parameters, HoursRule):
            was = rule.parameters
            parameters = HoursRule(windows=parameters.windows or was.windows, days=parameters.days or was.days)
        if rule.parameters == parameters or parameters.kind in SINGLE_KINDS:
            return rule, new.model_copy(update={"parameters": parameters})
    return None, new


async def offer(session: AsyncSession, space_id: UUID | None, line: str, rule: NewRule) -> None:
    """Ask, once for the line. Nothing when there is such a rule already."""
    there, settled = await _settled(session, rule)
    if there is not None and there.parameters == settled.parameters:
        return
    said = line.rstrip(". ")
    said = said if len(said) <= _LINE_SHOWN else f"{said[: _LINE_SHOWN - 1].rstrip()}…"
    raised = RaiseDecision(
        kind=KIND,
        matter_key=_matter(space_id, line),
        payload=ChoosePayload(title=f'Make "{said}" a schedule rule?', line=_WHY, options=_OPTIONS),
        about=_About(rule=rule).model_dump(mode="json"),
    )
    await execute(session, raised, actor=Actor.JESS)


class MakeOfferedRule(Command[RuleView]):
    """Your yes: the rule on the card, added, or in the place of the one it would contradict."""

    command = "agreement.make_rule"
    decision_id: UUID
    strength: Strength

    async def apply(self, session: AsyncSession) -> Done[RuleView]:
        card = await get_decision(session, self.decision_id)
        rule = _About.model_validate(card.about).rule
        there, settled = await _settled(session, rule)
        if there is not None:
            change = ChangeRule(rule_id=there.id, parameters=settled.parameters, strength=self.strength)
            return await change.apply(session)
        new = AddRule(parameters=settled.parameters, strength=self.strength, applies_to=settled.applies_to)
        return await new.apply(session)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        line = "Never more than 90 minutes on one thing."
        await offer(session, None, line, NewRule(parameters=LongestTaskRule(minutes=90)))
        query = select(Decision.id).where(Decision.matter_key == _matter(None, line))
        return cls(decision_id=(await session.execute(query)).scalar_one(), strength=Strength.ASK_FIRST)


class RuleOffer(DecisionKind):
    name = KIND
    template = Template.CHOOSE
    undated = "A suggestion: what you wrote is read as it is until you say yes"

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if not isinstance(answer, ChooseAnswer) or answer.option == _KEEP:
            return None
        return MakeOfferedRule(decision_id=card.id, strength=Strength(answer.option))

    @override
    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:
        keeps = isinstance(answer, ChooseAnswer) and answer.option == _KEEP
        return "No rule. I keep it in mind." if keeps else None

    @override
    async def beside(self, session: AsyncSession, card: DecisionView) -> RuleBeside | None:
        rule = _About.model_validate((await get_decision(session, card.id)).about).rule
        there, settled = await _settled(session, rule)
        scope = settled.applies_to
        query = select(Space.name).where(Space.id == scope.space_id)
        name = (await session.execute(query)).scalar_one_or_none()
        return RuleBeside(
            parameters=settled.parameters,
            applies_to=ScopeView(**scope.model_dump(), name=name),
            instead_of=None if there is None or isinstance(there.parameters, OwnWordsRule) else there.parameters,
        )


register_kind(RuleOffer())
