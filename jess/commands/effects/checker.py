"""
The safety checker (tech §4.4, D15, D121): whether an effect nobody will see first is what you asked for.

Code writes all it is sent: your own words, the rule that allows the effect, and the action's exact values. No words of
a run or of someone else are in it, so none can sway it. What it answers is an `Opinion`, which holds a doubt or none:
no opinion lets anything through that the decision didn't, and anything but a clear yes is a doubt.
"""

import asyncio
import hashlib
import re
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from pydantic_ai.models import Model
from pydantic_ai.models.openrouter import OpenRouterModelSettings
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.templates import Fact
from jess.commands.effects.deciding import Wanted
from jess.commands.effects.your_words import your_words
from jess.commands.layer import CommandError
from jess.commands.models.roles import Role
from jess.commands.secrets.client import SecretsClient
from jess.db.fencing import RunStoppedError
from jess.db.models import Space
from jess.jobs import Work
from jess.settings import get_settings
from shared.core.logging import get_logger
from shared.effect_contract import TrustRule

# Under it, a yes isn't clear
_SURE = 0.9
_SECONDS = 20
_SETTINGS = OpenRouterModelSettings(max_tokens=200, openrouter_reasoning={"effort": "none"})
# It isn't "nothing", which leaves the rule alone to say what you want
_NOT_SHOWN = "(An answer to a question of the assistant: neither is shown to you)"
_ADDRESS = re.compile(r"[\w.+-]+@[\w.-]+")

AGREED = "My safety check found that this is what you asked for."


class _Data(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Doubt(StrEnum):
    UNSURE = "unsure"
    NO_ANSWER = "no_answer"
    # What you wrote, or allowed, isn't what the checker was told
    CHANGED = "changed"

    @property
    def words(self) -> str:
        return {
            Doubt.UNSURE: "You allowed this, but I'm not sure it is what you asked for.",
            Doubt.NO_ANSWER: "You allowed this, but I couldn't check that it is what you asked for.",
            Doubt.CHANGED: "You allowed this, but something changed while I checked that it is what you asked for.",
        }[self]


class Question(_Data):
    text: str
    space_id: UUID
    run_id: UUID | None

    @property
    def digest(self) -> str:
        return hashlib.sha256(self.text.encode()).hexdigest()


class Opinion(_Data):
    """`about`: the digest of the question it answers."""

    about: str
    doubt: Doubt | None


class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    as_asked: bool
    probability: Annotated[float, Field(ge=0, le=1, description="How likely it is that this is what they asked for")]


class Shown(_Data):
    """All the checker is shown: your words, the rule and the action, each a value code took from its source."""

    # Of each message, the oldest first; an empty one is an answer to a question of Jess's
    wrote: tuple[str, ...] = ()
    # The action, as Settings lists it: "move events with guests"
    does: str
    space: str
    # A rule allows it in this space; `allowed_for`: for this recipient alone
    allowed: bool = True
    allowed_for: str | None = None
    reaches: tuple[str, ...] = ()
    facts: tuple[Fact, ...] = ()

    @property
    def text(self) -> str:
        asked = "\n".join(each or _NOT_SHOWN for each in self.wrote)
        allowed = f"To {self.does} in {self.space}" if self.allowed else "Nothing"
        if self.allowed and self.allowed_for is not None:
            allowed += f", for {_address(self.allowed_for)}"
        facts = [
            f"To {self.does}",
            f"Space: {self.space}",
            *(f"Reaches: {_address(each)}" for each in self.reaches),
            *([] if self.reaches else ["Reaches: people who can't be named"]),
            *(f"{each.label}: {each.value}" for each in self.facts),
        ]
        return "\n\n".join(
            (
                f"What the user wrote:\n{asked or 'Nothing: a routine or background work wants this'}",
                f"What they allowed before, by a rule:\n{allowed}",
                "What is about to be done:\n" + "\n".join(f"- {each}" for each in facts),
            )
        )


async def question_of(session: AsyncSession, wanted: Wanted, rule: TrustRule | None) -> Question:
    effect, declared = wanted.effect, wanted.declared
    query = select(Space.name).where(Space.id == declared.space_id)
    space = (await session.execute(query)).scalar_one_or_none() or "a space that was removed"
    shown = Shown(
        wrote=tuple(await your_words(session, wanted.asker.run_id)),
        does=effect.does,
        space=space,
        allowed=rule is not None,
        allowed_for=None if rule is None else rule.recipient,
        reaches=tuple(each.address for each in declared.recipients),
        facts=tuple(effect.for_checker(wanted.target)),
    )
    return Question(text=shown.text, space_id=declared.space_id, run_id=wanted.asker.run_id)


def _address(address: str) -> str:
    """One may hold a sentence, in quotes, that whoever chose it wrote."""
    return address if _ADDRESS.fullmatch(address) else "an address that isn't a usual one"


async def look(work: Work, client: SecretsClient, question: Question) -> Opinion:
    """Ask it, for the run whose `work` and `client` these are. Only the run's own stop goes through."""
    doubt = Doubt.NO_ANSWER
    try:
        async with asyncio.timeout(_SECONDS):
            agrees = await _ask(work, client, question)
        doubt = None if agrees else Doubt.UNSURE
    except RunStoppedError:
        raise
    except (CommandError, TimeoutError) as error:
        get_logger().warning("The safety checker gave no answer", error=type(error).__name__)
    except Exception as error:  # noqa: BLE001 - whatever stopped it, you are asked
        get_logger().error("The safety checker failed", exc_info=error)
    return Opinion(about=question.digest, doubt=doubt)


async def _ask(work: Work, client: SecretsClient, question: Question) -> bool:
    from jess.ai.client import ModelCalls  # noqa: PLC0415 - `jess.ai` uses the commands

    if work.user_id is None:
        msg = "An effect is someone's"
        raise RuntimeError(msg)
    async with work.transaction() as session:
        name = await assistant_name(session, get_settings().data.root)
    purpose = Purpose(Role.CLASSIFIER, space_id=question.space_id, run_id=question.run_id)
    model = await ModelCalls(work.database, client).model(work.user_id, purpose)
    return await agrees_with(model, name, question.text)


async def agrees_with(model: Model, assistant: str, text: str) -> bool:
    """Whether it is clearly what you asked for. `text`: that of a `Shown`."""
    from jess.agents.prompts import prompt  # noqa: PLC0415 - the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415

    answer = await structured(model, prompt("check", assistant), text, _Answer, settings=_SETTINGS)
    return answer.as_asked and answer.probability >= _SURE
