"""
What you correct in Jess's drafts, offered as a line of the page once you did it in 3 of them (features §14, D145).

A model says what you changed in how a draft is written, and whether it is something you changed before: those are
given back to it with their numbers, every one offered included, so a line in other words is still the same one. Code
counts the drafts. The third raises one card, once: a no is final.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Annotated, Any, Self, override
from uuid import UUID, uuid7

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from pydantic_ai.models import Model
from sqlalchemy import Text, cast, exists, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.brain.known import one_line
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.beside import FoundIn
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ConfirmAnswer, ConfirmPayload, Template
from jess.commands.decisions.views import DecisionView, get_decision
from jess.commands.injection.checked import Verdict
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun
from jess.commands.writing.closing import LINE_KIND, lines_of
from jess.commands.writing.commands import checked, get_part
from jess.commands.writing.facts import names_in, private_in
from jess.commands.writing.kept import read_file, read_page, settle, write_page
from jess.commands.writing.page import EVERYWHERE, Part, read_content
from jess.commands.writing.proposing import names_known
from jess.db.models import Decision
from jess.db.user import require_user
from jess.db.writing_models import LINE_LENGTH, WritingCorrectedDraft, WritingCorrection
from jess.settings import get_settings

DRAFTS_BEFORE_ASKING = 3
# How many a model is given of those never offered, the newest
_NOTED = 50


def _shown(line: str) -> str:
    """On a card, whose words are Markdown without HTML."""
    return one_line(line.replace("<", "").replace(">", ""))


Line = Annotated[str, Field(max_length=LINE_LENGTH), AfterValidator(_shown), Field(min_length=1)]


@dataclass(frozen=True)
class Edit:
    """A draft as Jess wrote it, and as you left it."""

    # Its id: a draft you changed twice counts once
    draft: str
    # The part it was written by (`HowToWrite.part_id`)
    part_id: UUID
    wrote: str
    yours: str


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The number of the same change made before. Null: it is new
    known: int | None
    # What the page would say. For a known one, its own words stay
    line: Line


class Changes(BaseModel):
    model_config = ConfigDict(extra="forbid")
    changes: Annotated[list[Change], Field(max_length=10)]


@dataclass(frozen=True)
class _Before:
    part: Part
    noted: list[WritingCorrection]
    names: set[str]
    assistant: str


async def learn_from_edit(held: HeldRun, edit: Edit) -> None:
    """In a run at work, with no transaction open. Neither text is kept: only the lines, and which drafts they are of."""
    if not edit.wrote.strip() or " ".join(edit.wrote.split()) == " ".join(edit.yours.split()):
        return
    async with held.record.transaction() as session:
        if (part := (await read_page(session)).find(edit.part_id)) is None:
            return
        noted = await _noted(session, part.id)
        name = await assistant_name(session, get_settings().data.root)
        before = _Before(part, noted, await names_known(session), name)
    said = await _read(held, edit, before)
    names = before.names | names_in([edit.wrote, edit.yours])
    lines = [
        before.noted[each.known - 1].line if each.known else each.line
        for each in said.changes
        if each.known or not private_in(each.line, names)
    ]
    async with held.work(frozenset({RaiseDecision.command})).transaction() as session:
        for line in dict.fromkeys(lines):
            await _note(session, part, line, edit.draft)


async def _noted(session: AsyncSession, part_id: UUID) -> list[WritingCorrection]:
    """Every one offered, however old: a no holds only while the model can tell it is the same line."""
    offered = exists().where(Decision.matter_key == lines_of(part_id) + cast(WritingCorrection.id, Text))
    query = select(WritingCorrection).where(WritingCorrection.part_id == part_id).order_by(WritingCorrection.id.desc())
    asked = (await session.execute(query.where(offered))).scalars().all()
    others = (await session.execute(query.where(~offered).limit(_NOTED))).scalars().all()
    return [*asked, *others]


async def _read(held: HeldRun, edit: Edit, before: _Before) -> Changes:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - `jess.ai` and the agents use the commands
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.outside.gate import Gate  # noqa: PLC0415

    # A draft may repeat what someone else wrote, and so may what you left of it
    gate, found_in = Gate(held), FoundIn(place="email", name="A draft")
    verdict = (await gate.verdicts({found_in: [edit.wrote, edit.yours]}))[found_in]
    if verdict is not Verdict.CLEAR:
        return Changes(changes=[])
    wrote, yours = (gate.say(each, verdict) for each in (edit.wrote, edit.yours))
    user_id = held.record.user_id
    assert user_id is not None  # noqa: S101 - a run is someone's
    purpose = Purpose(Role.CLASSIFIER, item_id=held.item_id, routine=held.routine, run_id=held.id)
    model = await ModelCalls(held.record.database, held.client).model(user_id, purpose)
    noted = [each.line for each in before.noted]
    return await changes_in(model, prompt("draft-edits", before.assistant), noted, before.part.text, (wrote, yours))


async def changes_in(
    model: Model, instructions: str, noted: Sequence[str], page: str, texts: tuple[str, str]
) -> Changes:
    """`noted`: the changes made before. `page`: what the part says. `texts`: the draft, and as they left it, marked."""
    from jess.agents.structured import structured  # noqa: PLC0415 - the agents use the commands

    wrote, yours = texts
    known = "\n".join(f"{at}. {each}" for at, each in enumerate(noted, start=1)) or "None"
    told = f"Changes they made before:\n{known}\n\nThe page says:\n{page or 'Nothing yet'}"
    told += f"\n\nThe draft:\n{wrote}\n\nAs they left it:\n{yours}"

    def problem(said: Changes) -> str | None:
        wrong = [each.known for each in said.changes if each.known and not 1 <= each.known <= len(noted)]
        return f"There is no change {wrong[0]}" if wrong else None

    return await structured(model, instructions, told, Changes, problem)


async def _note(session: AsyncSession, part: Part, line: str, draft: str) -> None:
    """Count the draft, and offer the line at the third. The card's matter is the line's row, so it is asked once."""
    user_id = await require_user(session)
    row = WritingCorrection
    new = insert(row).values(id=uuid7(), user_id=user_id, part_id=part.id, line=line).on_conflict_do_nothing()
    await session.execute(new)
    same = select(row.id).where(row.part_id == part.id, row.line == line).with_for_update()
    correction_id = (await session.execute(same)).scalar_one()
    seen = insert(WritingCorrectedDraft).values(id=uuid7(), user_id=user_id, correction_id=correction_id, draft=draft)
    await session.execute(seen.on_conflict_do_nothing())
    counted = select(func.count()).where(WritingCorrectedDraft.correction_id == correction_id)
    if (await session.execute(counted)).scalar_one() < DRAFTS_BEFORE_ASKING or line in part.text.splitlines():
        return
    await execute(session, _offer(correction_id, part, line), actor=Actor.JESS)


class _About(BaseModel):
    """What the card keeps: the line, and its part."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    part_id: UUID
    line: Line


def _offer(correction_id: UUID, part: Part, line: str) -> RaiseDecision:
    where = "everywhere" if part.id == EVERYWHERE else f'in "{_shown(part.name)}"'
    payload = ConfirmPayload(
        title="Add a line to how you write?",
        line=f"You changed this in {DRAFTS_BEFORE_ASKING} drafts. I would write it so {where}: {line}",
        yes_label="Add it",
        no_label="No, leave it",
    )
    about = _About(part_id=part.id, line=line).model_dump(mode="json")
    return RaiseDecision(kind=LINE_KIND, matter_key=f"{lines_of(part.id)}{correction_id}", payload=payload, about=about)


class AddOfferedLine(Command[None]):
    """Your yes: the line on the card, at the end of its part."""

    command = "writing.add_line"
    only_yours = True
    decision_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        about = _About.model_validate((await get_decision(session, self.decision_id)).about)
        was = await read_file(session)
        page = read_content(was)
        part = get_part(page, about.part_id)
        text = f"{part.text}\n{about.line}".strip()
        page = await checked(session, page, part.model_copy(update={"text": text}))
        summary = f'Added a line to how you write: "{part.name}"'
        await write_page(session, was, page, summary)
        return Done(summary, None)

    async def prepare(self, session: AsyncSession) -> None:
        await settle(session)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        offer = _offer(uuid7(), (await read_page(session)).everywhere, "Sign off with the first name alone.")
        await execute(session, offer, actor=Actor.JESS)
        query = select(Decision.id).where(Decision.matter_key == offer.matter_key)
        return cls(decision_id=(await session.execute(query)).scalar_one())


class LineOffer(DecisionKind):
    name = LINE_KIND
    template = Template.CONFIRM
    undated = "A suggestion: nothing waits for it"

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        yes = isinstance(answer, ConfirmAnswer) and answer.confirmed
        return AddOfferedLine(decision_id=card.id) if yes else None

    @override
    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:
        no = isinstance(answer, ConfirmAnswer) and not answer.confirmed
        return "Left out. I won't ask about it again." if no else None


register_kind(LineOffer())
