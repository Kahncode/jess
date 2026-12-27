"""The model that writes an email in your name, by the `drafting` role: one typed answer, with no tools (tech §4.2)."""

from collections.abc import Sequence
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints
from pydantic_ai.models import Model

from jess.commands.costs.ledger import Purpose
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun
from jess.commands.writing.languages import language_of

# Too few words say no language for sure
_SURE = 8
_TEXT = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20_000, pattern=r"^[^\x00]*$")]


class Written(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200, pattern=r"^[^\x00-\x1f\x7f]*$")]
    text: _TEXT
    to_everyone: bool


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: _TEXT


def expected_language(email: str) -> str | None:
    """Of the email it answers. None: it can't be told, so nothing is held to it."""
    return language_of(email) or None if len(email.split()) >= _SURE else None


def in_another(text: str, language: str | None) -> str | None:
    """What is wrong with one written in another language than it should be."""
    said = language_of(text) if len(text.split()) >= _SURE else ""
    if language is None or not said or said == language:
        return None
    return f"Write it in the language `{language}`, not `{said}`"


async def drafter(held: HeldRun, space_id: UUID | None) -> Model:
    from jess.ai.client import ModelCalls  # noqa: PLC0415 - `jess.ai` uses the commands

    user_id = held.record.user_id
    assert user_id is not None  # noqa: S101 - a run is someone's
    purpose = Purpose(Role.DRAFTING, space_id=space_id, routine=held.routine, run_id=held.id)
    return await ModelCalls(held.record.database, held.client).model(user_id, purpose)


async def written(model: Model, instructions: str, told: Sequence[str], language: str | None) -> Written:
    """`told`: what it is about, in parts, with someone else's words marked."""
    from jess.agents.structured import structured  # noqa: PLC0415 - the agents use the commands

    said = "\n\n".join(each for each in told if each)
    return await structured(model, instructions, said, Written, lambda one: in_another(one.text, language))
