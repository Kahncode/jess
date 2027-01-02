"""A scheduling rule to add, change or remove, proposed: the yes makes exactly the change on the card."""

import hashlib
from typing import Any, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import ApprovalKind, register_kind
from jess.commands.decisions.templates import ApprovePayload, Fact
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.proposals.asking import ChangedSinceAskedError, propose
from jess.commands.scheduling.kinds import AnyParameters, OwnWordsRule, Parameters, Strength, words
from jess.commands.scheduling.rules import (
    AddRule,
    ChangeRule,
    NewRule,
    OtherKindError,
    RemoveRule,
    RuleView,
    get_rule,
    list_rules,
)
from jess.commands.scheduling.scope import Scope, ScopeView, named

STRENGTHS = {
    Strength.WHEN_POSSIBLE: "when possible",
    Strength.ASK_FIRST: "ask me first",
    Strength.ALWAYS: "always",
}


class RuleChange(BaseModel):
    """A rule to change: all of its parameters, how strict it is, or both."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    rule_id: UUID
    parameters: Parameters | None = None
    strength: Strength | None = None

    @model_validator(mode="after")
    def _something(self) -> Self:
        if self.parameters is None and self.strength is None:
            msg = "Give the parameters, the strength, or both"
            raise ValueError(msg)
        return self


class RuleToRemove(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    rule_id: UUID


class ApprovedRule(Command[None]):
    """The change on the card. Refused when the rule isn't as the card said it was."""

    command = "proposals.change_rule"
    # The rule there is, to change or remove; None: a new one
    was: RuleView | None
    # What it becomes; None: it is removed
    to: RuleView | None

    @model_validator(mode="after")
    def _a_change(self) -> Self:
        if self.was is None and self.to is None:
            msg = "A rule is added, changed or removed"
            raise ValueError(msg)
        return self

    async def apply(self, session: AsyncSession) -> Done[None]:
        if self.was is not None and await get_rule(session, self.was.id) != self.was:
            raise ChangedSinceAskedError
        done = await self._change().apply(session)
        return Done(done.summary, None, space_id=done.space_id)

    def _change(self) -> Command[Any]:
        if self.to is None:
            assert self.was is not None  # noqa: S101 - a change has one of the two
            return RemoveRule(rule_id=self.was.id)
        if self.was is not None:
            changed = None if self.to.parameters == self.was.parameters else _settled(self.to.parameters)
            return ChangeRule(rule_id=self.was.id, parameters=changed, strength=self.to.strength)
        to = self.to.applies_to
        scope = Scope(space_id=to.space_id, item_id=to.item_id, mode=to.mode)
        return AddRule(parameters=_settled(self.to.parameters), strength=self.to.strength, applies_to=scope)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        rule = (await execute(session, await AddRule.example(session), actor=Actor.YOU)).value
        return cls(was=rule, to=rule.model_copy(update={"strength": Strength.ALWAYS}))


def _settled(parameters: AnyParameters) -> Parameters:
    """One in your own words has a card of its own (`own_words`)."""
    if isinstance(parameters, OwnWordsRule):
        raise OtherKindError
    return parameters


class RuleKind(ApprovalKind):
    name = "proposals.rule"
    own_times = ("expires_at",)
    undated = "Nothing changes until you say yes, whenever that is"

    def describe(self, action: Command[Any]) -> ApprovePayload:
        if not isinstance(action, ApprovedRule):
            msg = f"{self.name} approves a change to a scheduling rule"
            raise TypeError(msg)
        rule = action.to or action.was
        assert rule is not None  # noqa: S101 - a change has one of the two
        facts = [Fact(label="Applies to", value=whom(rule.applies_to))]
        if action.was is not None:
            facts.append(Fact(label="Now", value=_said(action.was)))
        if action.to is not None:
            facts.append(Fact(label="New", value=_said(action.to)))
        verb = "Add a" if action.was is None else "Remove this" if action.to is None else "Change this"
        yes = verb.partition(" ")[0]
        return ApprovePayload(title=f"{verb} scheduling rule?", facts=facts, yes_label=yes, no_label="Keep as is")


def _said(rule: RuleView) -> str:
    return f"{words(rule.parameters)}, {STRENGTHS[rule.strength]}"[:200]


def whom(scope: ScopeView) -> str:
    if scope.mode is not None:
        return f"The mode {scope.mode}"
    return scope.name[:200] if scope.name else "Everything"


RULE = register_kind(RuleKind())


async def propose_new_rule(session: AsyncSession, new: NewRule) -> DecisionView | None:
    """Ask for this rule. None when there is nothing to ask: there is one just like it, or you said no."""
    scope, _ = await named(session, new.applies_to)
    if any(_same(rule, new) for rule in await list_rules(session)):
        return None
    # Its id is its content's: the same rule asked for twice is one matter
    digest = hashlib.sha256(new.model_dump_json().encode()).digest()
    to = RuleView(id=UUID(bytes=digest[:16]), parameters=new.parameters, strength=new.strength, applies_to=scope)
    return await propose(session, RULE, ApprovedRule(was=None, to=to), str(to.id))


def _same(rule: RuleView, new: NewRule) -> bool:
    applies_to = Scope(**rule.applies_to.model_dump(exclude={"name"}))
    return (rule.parameters, rule.strength, applies_to) == (new.parameters, new.strength, new.applies_to)


async def propose_rule_change(session: AsyncSession, change: RuleChange) -> DecisionView | None:
    was = await get_rule(session, change.rule_id)
    parameters = change.parameters or was.parameters
    if parameters.kind != was.parameters.kind:
        raise OtherKindError
    to = was.model_copy(update={"parameters": parameters, "strength": change.strength or was.strength})
    return None if to == was else await propose(session, RULE, ApprovedRule(was=was, to=to), str(was.id))


async def propose_no_rule(session: AsyncSession, rule: RuleToRemove) -> DecisionView | None:
    was = await get_rule(session, rule.rule_id)
    return await propose(session, RULE, ApprovedRule(was=was, to=None), str(was.id))
