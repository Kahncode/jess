"""
The card once three fixes of a skill in a row didn't help (D198): matter `skills.not_mended:<skill>`.

**Leave it as it is** changes nothing, **Go back** has the version before the fixes again, **Stop using it** takes it
away. Each is a full answer: no other fix is written, and a routine that uses it no longer asks, until the skill
changes. When it changes before you answer, the card closes.
"""

from typing import Any, Self, override
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionState, DecisionView, get_decision
from jess.commands.followers import follow_tables
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.library.editing import ChangedMeanwhileError
from jess.commands.skills.recorded import content_of, read_rows, write
from jess.commands.skills.tries import NOT_MENDED, InARow
from jess.commands.skills.uses import rows_named
from jess.commands.skills.writing import SkillCommand, WriteSkill
from jess.db.models import Decision
from jess.db.skill_models import SkillRow
from jess.library.naming import title_of
from jess.skills.written import Content

_LEAVE, _GO_BACK, _STOP = "leave", "go_back", "stop"


class TakeBackFixes(SkillCommand[None]):
    """The skill as it was before the fixes a card is about, with the example it has. Only you do."""

    command = "skills.take_back_fixes"
    only_yours = True
    decision_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        about = (await get_decision(session, self.decision_id)).about or {}
        name = str(about["skill"])
        now = content_of((await read_rows(session)).get(name))
        if now.digest != about["now"]:
            raise ChangedMeanwhileError
        summary = f"Went back to the skill {name} as it was before I changed it"
        await write(session, name, Content(about["was"], now.example), summary)
        return Done(summary, None, (await read_rows(session))[name].space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(session, wrote := await WriteSkill.example(session), actor=Actor.JESS)
        row, was = (await read_rows(session))[wrote.name], f"{wrote.text}Then who was there.\n"
        tried = InARow(3, Content(was, wrote.recorded).digest, was)
        card = (await execute(session, asks(row, tried), actor=Actor.JESS)).value
        assert card is not None  # noqa: S101 - it was never asked before
        return cls(decision_id=card.id)


class NotMended(DecisionKind):
    name = NOT_MENDED
    template = Template.CHOOSE
    undated = "It goes on as it is, and a routine that uses it asks first"
    # Code's, and the skill's own name
    words = CardWords.OURS

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        match answer.option if isinstance(answer, ChooseAnswer) else None:
            case "go_back":
                return TakeBackFixes(decision_id=card.id)
            case "stop":
                return WriteSkill(name=_skill_of(card), text=None, why="it kept going wrong")
            case _:
                return None

    @override
    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:
        name = title_of(_skill_of(card))
        match answer.option if isinstance(answer, ChooseAnswer) else None:
            case "go_back":
                return f"{name} is as it was before I changed it"
            case "stop":
                return f"I no longer use {name}"
            case _:
                return f"{name} stays as it is"


register_kind(NotMended())


def _skill_of(card: DecisionView) -> str:
    return card.matter_key.partition(":")[2]


def asks(row: SkillRow, tried: InARow) -> RaiseDecision:
    now, title = content_of(row).digest, title_of(row.name)
    payload = ChoosePayload(
        title=f"“{title}” still goes wrong. What now?",
        line=f"I changed how I do it {tried.fixes} times in a row, and it didn't help.",
        options=[
            Option(key=_LEAVE, label="Leave it as it is"),
            Option(key=_GO_BACK, label="Go back to how it was before"),
            Option(key=_STOP, label="Stop using it"),
        ],
    )
    about = {"skill": row.name, "now": now, "before": tried.before, "was": tried.was}
    return RaiseDecision(
        kind=NOT_MENDED, matter_key=f"{NOT_MENDED}:{row.name}", material=now, payload=payload, about=about
    )


async def _close_over(session: AsyncSession) -> None:
    """The skill isn't the one you were asked about any more."""
    query = select(Decision).where(Decision.kind == NOT_MENDED, Decision.state == DecisionState.OPEN)
    cards = list((await session.execute(query.with_for_update())).scalars())
    rows = await rows_named(session, {str((each.about or {})["skill"]) for each in cards}) if cards else {}
    for card in cards:
        about = card.about or {}
        if content_of(rows.get(about["skill"])).digest != about["now"]:
            await close(session, card, DecisionState.DISMISSED, None)


follow_tables({SkillRow.__tablename__}, _close_over)
