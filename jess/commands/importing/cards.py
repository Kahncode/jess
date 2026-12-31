"""The card of a part of an import (features §4b): Keep makes all that is still proposed, Skip nothing of it."""

from typing import Any, override
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import ImportPartBeside
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.templates import ConfirmAnswer, Template
from jess.commands.decisions.views import DecisionView
from jess.commands.importing.answering import KeepPart, SkipPart
from jess.commands.importing.becoming import GONE_THROUGH, Outcome
from jess.commands.importing.moving import CARD, MATTER, parts_of
from jess.commands.importing.proposing import get_part, questions_of, things_of
from jess.commands.imports.views import get_import
from jess.commands.layer import Command


class PartCard(DecisionKind):
    name = CARD
    template = Template.CONFIRM
    # Later leaves it in the Inbox: the parts can be answered on any day
    stays = True

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        part_id = UUID(card.matter_key.removeprefix(MATTER))
        if isinstance(answer, ConfirmAnswer) and answer.confirmed:
            return KeepPart(part_id=part_id, skipped_ids=answer.left_out or ())
        return SkipPart(part_id=part_id)

    @override
    async def beside(self, session: AsyncSession, card: DecisionView) -> ImportPartBeside:
        part = await get_part(session, UUID(card.matter_key.removeprefix(MATTER)))
        ours = [each.id for each in await parts_of(session, part.import_id) if each.kind in GONE_THROUGH]
        outcomes = [each.outcome for each in await things_of(session, part.id)]
        return ImportPartBeside(
            import_id=part.import_id,
            part_id=part.id,
            source=(await get_import(session, part.import_id)).source,
            part_kind=part.kind,
            title=part.title,
            proposed=outcomes.count(Outcome.PROPOSED),
            skipped=outcomes.count(Outcome.SKIPPED),
            left_out=outcomes.count(Outcome.LEFT_OUT),
            questions=sum(each.answer is None for each in await questions_of(session, part.id)),
            number=ours.index(part.id) + 1,
            of=len(ours),
        )


register_kind(PartCard())
