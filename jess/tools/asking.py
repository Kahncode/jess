"""
The tools for what only you change (D93): your settings and your scheduling rules. Each raises a card, and writes nothing.

The card says the exact change, written by code from it. Nothing happens until you tap yes.
"""

from uuid import UUID

from pydantic import BaseModel, ConfigDict

from jess.commands.decisions.raising import RaiseApproval
from jess.commands.decisions.views import DecisionView
from jess.commands.proposals.rules import (
    RuleChange,
    RuleToRemove,
    propose_new_rule,
    propose_no_rule,
    propose_rule_change,
)
from jess.commands.proposals.settings import SettingsWanted, propose_settings
from jess.commands.scheduling.rules import NewRule, RuleView, list_rules
from jess.commands.settings import SettingsView, read_settings
from jess.tools.registry import NOT_SUB_RUNS, Call, Result, tool


class NoArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Rules(BaseModel):
    rules: list[RuleView]


class Asked(BaseModel):
    """The card that waits for a tap. Null: it is so already, or the user said no to this very change."""

    decision_id: UUID | None


def asked(card: DecisionView | None) -> Result:
    said = "Nothing to ask" if card is None else f"Asked: {card.payload.title}"
    raised = card.id if card else None
    return Result(said, Asked(decision_id=raised), raised)


@tool("settings_read", "Read the user's settings.", NoArguments, answers=SettingsView)
async def read_the_settings(call: Call, _: NoArguments) -> Result:
    async with call.transaction() as session:
        found: SettingsView = await read_settings(session)
    return Result("Read the settings", found)


@tool("rules_read", "Read the scheduling rules, with their ids.", NoArguments, answers=Rules)
async def read_rules(call: Call, _: NoArguments) -> Result:
    async with call.transaction() as session:
        rules = await list_rules(session)
    return Result(f"Read {len(rules)} rules", Rules(rules=rules))


@tool(
    "settings_propose",
    "Ask the user, with a card, to change settings. Nothing changes until they tap yes.",
    SettingsWanted,
    given_to=NOT_SUB_RUNS,
    answers=Asked,
    commands=(RaiseApproval,),
)
async def settings(call: Call, wanted: SettingsWanted) -> Result:
    async with call.transaction() as session:
        return asked(await propose_settings(session, wanted))


@tool(
    "rules_propose_add",
    'Ask the user, with a card, to add a scheduling rule. Look here first whenever they say how to plan: "nothing before'
    ' 9" is no_go. Nothing changes until they tap yes.',
    NewRule,
    given_to=NOT_SUB_RUNS,
    answers=Asked,
    commands=(RaiseApproval,),
)
async def add_rule(call: Call, new: NewRule) -> Result:
    async with call.transaction() as session:
        return asked(await propose_new_rule(session, new))


@tool(
    "rules_propose_change",
    "Ask the user, with a card, to change a scheduling rule. Nothing changes until they tap yes.",
    RuleChange,
    given_to=NOT_SUB_RUNS,
    answers=Asked,
    commands=(RaiseApproval,),
)
async def change_rule(call: Call, change: RuleChange) -> Result:
    async with call.transaction() as session:
        return asked(await propose_rule_change(session, change))


@tool(
    "rules_propose_remove",
    "Ask the user, with a card, to remove a scheduling rule. Nothing changes until they tap yes.",
    RuleToRemove,
    given_to=NOT_SUB_RUNS,
    answers=Asked,
    commands=(RaiseApproval,),
)
async def remove_rule(call: Call, rule: RuleToRemove) -> Result:
    async with call.transaction() as session:
        return asked(await propose_no_rule(session, rule))
