"""
Everything the checks say of an effect (tech §1.5), in two steps, as some of them ask outside the database.

`questions_of` says what to ask first, inside the command; `answers_to` asks, outside any transaction; `said_of` then
says it all, on the effect as it stands. An answer that is missing, or to another question, never counts as good news.
"""

import asyncio
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.effects.actions import FrozenData
from jess.commands.effects.core_sharing import Compared, Comparison, compare, comparison_of, warning_of
from jess.commands.effects.deciding import Wanted, warnings_of
from jess.commands.effects.recipients.asking import (
    AddressAnswer,
    AddressQuestion,
    ask_about,
    checked_with,
    question_about,
)
from jess.commands.effects.recipients.findings import CheckedAddress, first_large
from jess.commands.effects.recipients.known import met
from jess.commands.secrets.client import SecretsClient
from jess.jobs import Work


class Questions(FrozenData):
    # Its text, with the core facts
    comparison: Comparison | None = None
    # The addresses you never confirmed
    addresses: AddressQuestion | None = None

    def __bool__(self) -> bool:
        return self.comparison is not None or self.addresses is not None


class Answers(FrozenData):
    compared: Compared | None = None
    addresses: AddressAnswer | None = None


@dataclass(frozen=True)
class Said:
    # Each a card's, in words
    warnings: tuple[str, ...]
    # The recipients there is something to say of
    checked: tuple[CheckedAddress, ...]

    @property
    def asks(self) -> bool:
        return bool(self.warnings) or first_large(self.checked) is not None


async def questions_of(session: AsyncSession, wanted: Wanted) -> Questions:
    recipients = await met(session, wanted.declared)
    return Questions(
        comparison=await comparison_of(session, wanted),
        addresses=question_about(recipients, wanted.declared.space_id, wanted.asker.run_id),
    )


async def answers_to(work: Work, client: SecretsClient, questions: Questions) -> Answers:
    async def compared() -> Compared | None:
        return None if questions.comparison is None else await compare(work, client, questions.comparison)

    async def addresses() -> AddressAnswer | None:
        return None if questions.addresses is None else await ask_about(work, client, questions.addresses)

    said = await asyncio.gather(compared(), addresses())
    return Answers(compared=said[0], addresses=said[1])


async def said_of(session: AsyncSession, wanted: Wanted, answers: Answers | None) -> Said:
    """In the order of tech §1.5: confidentiality, then the recipients."""
    answers = answers or Answers()
    warnings, comparison = await warnings_of(session, wanted), await comparison_of(session, wanted)
    if comparison is not None and (warning := warning_of(comparison, answers.compared)) is not None:
        warnings = *warnings, warning
    recipients = await met(session, wanted.declared)
    question = question_about(recipients, wanted.declared.space_id, wanted.asker.run_id)
    today = (await database_now(session)).date()
    return Said(warnings, checked_with(recipients, question, answers.addresses, today))
