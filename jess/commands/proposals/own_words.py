"""
A planning rule in your own words, proposed (features §7, tech §3.6, D93): nothing applies before your yes.

The card has your very words, how strict it is, and a week of yours with what it changes. The yes keeps the version of
the script that week was worked out with: one written since runs only after a card of its own.
"""

from typing import Any, Self, override
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import ActionRef
from jess.commands.decisions.kinds import ApprovalKind, register_kind
from jess.commands.decisions.own_rule import OwnRuleBeside, RuledDay
from jess.commands.decisions.templates import ApprovePayload, Fact
from jess.commands.decisions.views import DecisionView, get_decision
from jess.commands.items.common import Mode
from jess.commands.layer import Command, Done
from jess.commands.proposals.asking import ChangedSinceAskedError, propose
from jess.commands.proposals.rules import STRENGTHS, whom
from jess.commands.scheduling.kinds import OwnWordsRule, Strength, words
from jess.commands.scheduling.rules import (
    OtherKindError,
    RuleView,
    get_rule,
    insert_parameters,
    list_rules,
    update_rule,
)
from jess.commands.scheduling.scope import Scope, ScopeView, named, space_of


class KeepOwnWords(Command[RuleView]):
    """Your yes to the rule on the card: a new one, or in the place of what an earlier one said."""

    command = "rules.keep_own_words"
    only_yours = True
    parameters: OwnWordsRule
    strength: Strength = Strength.WHEN_POSSIBLE
    applies_to: ScopeView = ScopeView()
    # The rule it takes the place of, as it was when Jess asked
    was: RuleView | None = None

    async def apply(self, session: AsyncSession) -> Done[RuleView]:
        if self.was is None:
            scope = Scope(**self.applies_to.model_dump(exclude={"name"}))
            on, space_id = await named(session, scope)
            view = await get_rule(session, await insert_parameters(session, self.parameters, self.strength, scope))
            return Done(f"Added a rule{on.words()}: {words(self.parameters)}", view, space_id=space_id)
        if await get_rule(session, self.was.id) != self.was:
            raise ChangedSinceAskedError
        if not isinstance(self.was.parameters, OwnWordsRule):
            raise OtherKindError
        await update_rule(session, self.was.id, self.parameters, self.strength)
        view = await get_rule(session, self.was.id)
        summary = f"Changed a rule{view.applies_to.words()}: {words(self.parameters)}"
        return Done(summary, view, space_id=await space_of(session, view.applies_to))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        said = OwnWordsRule(words="No calls the day after a late event", script="calls_after_late", version="a" * 40)
        return cls(parameters=said, applies_to=ScopeView(mode=Mode.CALL))


class _About(BaseModel):
    week: list[RuledDay]


class OwnRuleKind(ApprovalKind):
    name = "proposals.own_rule"
    own_times = ("expires_at",)
    undated = "Nothing changes until you say yes, whenever that is"

    def describe(self, action: Command[Any]) -> ApprovePayload:
        if not isinstance(action, KeepOwnWords):
            msg = f"{self.name} approves a rule in your own words"
            raise TypeError(msg)
        facts = [
            Fact(label="Your words", value=action.parameters.words),
            Fact(label="How strict", value=STRENGTHS[action.strength].capitalize()),
            Fact(label="Applies to", value=whom(action.applies_to)),
        ]
        if action.was is not None and isinstance(action.was.parameters, OwnWordsRule):
            facts.append(Fact(label="In place of", value=action.was.parameters.words))
        title, yes = ("Add this scheduling rule?", "Add") if action.was is None else ("Change this rule?", "Change")
        return ApprovePayload(title=title, facts=facts, yes_label=yes, no_label="Keep as is")

    @override
    async def beside(self, session: AsyncSession, card: DecisionView) -> OwnRuleBeside | None:
        row = await get_decision(session, card.id)
        if row.action is None or row.about is None:
            return None
        action = ActionRef.model_validate(row.action).build()
        if not isinstance(action, KeepOwnWords):
            return None
        was = action.was.parameters if action.was else None
        return OwnRuleBeside(
            words=action.parameters.words,
            strength=action.strength,
            applies_to=action.applies_to,
            instead_of=was.words if isinstance(was, OwnWordsRule) else None,
            week=_About.model_validate(row.about).week,
        )


OWN_RULE = register_kind(OwnRuleKind())


async def settled(
    session: AsyncSession, said: OwnWordsRule, strength: Strength | None, applies_to: Scope, instead_of: UUID | None
) -> KeepOwnWords | None:
    """What the card would ask. None when there is this very rule already."""
    if instead_of is not None:
        was = await get_rule(session, instead_of)
        if not isinstance(was.parameters, OwnWordsRule):
            raise OtherKindError
        strength = strength or was.strength
        if (was.parameters, was.strength) == (said, strength):
            return None
        return KeepOwnWords(parameters=said, strength=strength, applies_to=was.applies_to, was=was)
    scope, _ = await named(session, applies_to)
    strength = strength or Strength.WHEN_POSSIBLE
    there = ((each.parameters, each.strength, each.applies_to) for each in await list_rules(session))
    return (
        None if (said, strength, scope) in there else KeepOwnWords(parameters=said, strength=strength, applies_to=scope)
    )


async def propose_own_rule(session: AsyncSession, action: KeepOwnWords, week: list[RuledDay]) -> DecisionView | None:
    """None when you said no to this very rule."""
    said = action.parameters
    where = action.was.id if action.was else action.applies_to.model_dump_json(exclude={"name"}, exclude_none=True)
    about = _About(week=week).model_dump(mode="json")
    return await propose(session, OWN_RULE, action, f"{said.script}:{said.version}:{action.strength}:{where}", about)
