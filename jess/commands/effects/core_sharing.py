"""
What a text for someone else gives away of the core facts (D139, features §16b, tech §1.5).

Every run reads them, so having read them is no cause for a warning: the text itself is compared with them, by one typed
answer that names facts by their numbers. Code writes the warning, from the page as it is. An answer can only add one:
`warning_of` is all that reads it, and one that is missing, late, or names nothing on the page is a warning too.
"""

import hashlib
import json
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from pydantic_ai.models import Model
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.core import core_lines
from jess.commands.effects.checker import NOT_SHOWN
from jess.commands.effects.deciding import Wanted
from jess.commands.effects.judging import SETTINGS, classifier, in_time
from jess.commands.effects.saying import bold, listed
from jess.commands.effects.your_words import your_words
from jess.commands.secrets.client import SecretsClient
from jess.jobs import Work
from jess.outside.markers import marked, new_mark

_SECONDS = 20
# Of each fact shown
_LENGTH = 160

UNCHECKED = "I couldn't check whether this gives away something about you that you didn't ask to share."


class _Data(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Comparison(_Data):
    """A text, and all it is compared with."""

    text: str
    # Of each message it answers, the oldest first; an empty one is an answer to a question of Jess's
    wrote: tuple[str, ...]
    # None: the page can't be read now
    facts: tuple[str, ...] | None
    space_id: UUID
    run_id: UUID

    @property
    def digest(self) -> str:
        return hashlib.sha256(json.dumps([self.text, self.wrote, self.facts]).encode()).hexdigest()

    @property
    def shown(self) -> str:
        """The text may repeat someone else: it is marked as theirs."""
        asked = "\n".join(each or NOT_SHOWN for each in self.wrote)
        facts = "\n".join(f"{number}. {each}" for number, each in enumerate(self.facts or (), start=1))
        return "\n\n".join(
            (
                f"What the user wrote:\n{asked or 'Nothing: a routine or background work wrote this'}",
                f"The private facts:\n{facts}",
                f"The text for someone else:\n{marked(self.text, new_mark())}",
            )
        )


class Compared(_Data):
    """`about`: the digest of the comparison it answers. `gives_away`: the facts' numbers, from 1; None: no answer."""

    about: str
    gives_away: tuple[int, ...] | None


class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    # The numbers of the facts it gives away that the user didn't ask to share
    gives_away: list[int]


async def comparison_of(session: AsyncSession, wanted: Wanted) -> Comparison | None:
    """None: there is nothing to compare."""
    declared, run_id = wanted.declared, wanted.asker.run_id
    if declared.text is None or not declared.reaches_others or run_id is None:
        return None
    if (facts := await core_lines(session)) == ():
        return None
    wrote = tuple(await your_words(session, run_id))
    return Comparison(text=declared.text, wrote=wrote, facts=facts, space_id=declared.space_id, run_id=run_id)


def warning_of(comparison: Comparison, compared: Compared | None) -> str | None:
    if compared is None or compared.about != comparison.digest or compared.gives_away is None:
        return UNCHECKED
    if not compared.gives_away:
        return None
    facts = dict(enumerate(comparison.facts or (), start=1))
    # A number that is no fact's is never shown, and says that the answer can't be relied on
    if not (given := [facts[each] for each in sorted(set(compared.gives_away)) if each in facts]):
        return UNCHECKED
    return f"This says {listed(bold(each, _LENGTH) for each in given)}. You didn't ask to share that."


async def compare(work: Work, client: SecretsClient, comparison: Comparison) -> Compared:
    """Ask, outside any transaction. Only the run's own stop goes through."""
    found = None
    if comparison.facts is not None:
        found = await in_time(_ask(work, client, comparison), _SECONDS, "The comparison with the core facts")
    return Compared(about=comparison.digest, gives_away=found)


async def _ask(work: Work, client: SecretsClient, comparison: Comparison) -> tuple[int, ...]:
    model, name = await classifier(work, client, comparison.space_id, comparison.run_id)
    return await given_away(model, name, comparison.shown)


async def given_away(model: Model, assistant: str, text: str) -> tuple[int, ...]:
    """`text`: what a `Comparison` shows."""
    from jess.agents.prompts import prompt  # noqa: PLC0415 - the agents use the commands
    from jess.agents.structured import structured  # noqa: PLC0415

    answer = await structured(model, prompt("give-away", assistant), text, _Answer, settings=SETTINGS)
    return tuple(answer.gives_away)
