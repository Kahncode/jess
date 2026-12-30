"""
The tool for a planning rule in the user's own words (tech §3.6), when no kind of rule there is says it.

Only a chat may ask, with the user's very words, and the script that says so, written and checked before. It raises a
card, and writes nothing.
"""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints

from jess.commands.brain.files import version_of
from jess.commands.brain.in_runs import NotSaidError, find_said, run_at_work
from jess.commands.decisions.raising import RaiseApproval
from jess.commands.library.changing import look_over
from jess.commands.library.recorded import Library
from jess.commands.planning.own_week import week_with
from jess.commands.planning.refusing import why_words
from jess.commands.planning.result import RefusedError
from jess.commands.proposals.own_words import propose_own_rule, settled
from jess.commands.refused import CommandError
from jess.commands.scheduling.kinds import OwnWordsRule, Strength
from jess.commands.scheduling.scope import Scope
from jess.library.bench import Bench
from jess.library.ruling import is_rule, wrong_rule
from jess.library.tree import script_path
from jess.tools.asking import Asked, asked
from jess.tools.registry import CHATS, Call, Result, tool
from jess.tools.scripts import NoSuchScriptError


class OwnRuleWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The rule, copied word for word from the user's message
    words: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    # The planning rule that says so, by its name in library/scripts/
    script: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,59}$")]
    # Null: when possible, or as the rule it takes the place of
    strength: Strength | None = None
    applies_to: Scope = Scope()
    # The rule in the user's own words it takes the place of, which keeps what it applies to
    instead_of: UUID | None = None


class NotARuleError(CommandError):
    status = 422
    code = "not_a_rule"

    def __init__(self, why: str) -> None:
        super().__init__(f"This script is no planning rule: {why}")


class NoAnswerError(CommandError):
    status = 422
    code = "rule_unanswered"

    def __init__(self, error: RefusedError) -> None:
        detail = f": {error.refusal.detail}" if error.refusal.detail else ""
        super().__init__(f"Nothing was asked. {why_words(error.refusal)}{detail}")


def _version(library: Library, name: str) -> str:
    """The version in use, as it passed its checks."""
    if (content := library.in_use.get(script_path(name))) is None:
        raise NoSuchScriptError([name])
    if not is_rule(content):
        msg = "it imports nothing of library.planning"
        raise NotARuleError(msg)
    if wrong := "; ".join(wrong_rule(content)):
        raise NotARuleError(wrong)
    return str(version_of(content))


@tool(
    "rules_propose_own_words",
    "Ask the user, with a card that shows a week of theirs, to follow a planning rule in their own words. Only when"
    " no kind of rules_propose_add says the same, whatever its parameters: that one first, always, and no script. Then"
    " find or write the script (scripts_find, scripts_write): scripts_read with library/planning.py says what it takes"
    " and gives. Nothing changes until they tap yes.",
    OwnRuleWanted,
    given_to=CHATS,
    answers=Asked,
    commands=(RaiseApproval,),
)
async def propose_own_words(call: Call, wanted: OwnRuleWanted) -> Result:
    library = await look_over(Bench.of(call.held))
    said = OwnWordsRule(words=wanted.words, script=wanted.script, version=_version(library, wanted.script))
    async with call.transaction() as session:
        run = await run_at_work(session)
        if run is None or await find_said(session, run, wanted.words) is None:
            raise NotSaidError
        action = await settled(session, said, wanted.strength, wanted.applies_to, wanted.instead_of)
    if action is None:
        return asked(None)
    try:
        week = await week_with(call.work, said, action.applies_to, call.clock())
    except RefusedError as error:
        raise NoAnswerError(error) from error
    async with call.transaction() as session:
        return asked(await propose_own_rule(session, action, week))
