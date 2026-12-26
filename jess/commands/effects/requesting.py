"""
A run wants an effect: it begins, with its line in the journal, or a card asks you, or your no stands.

One that would reach someone else unseen begins only with the safety checker's opinion: without it, the answer is the
question to put to the checker, and nothing began. In the same way, a text for someone else is first compared with the
core facts, whether or not a card will ask.

One command, which decides itself: whatever a tool's code does, a run can neither begin an effect nor ask for one without
the decision. It can't name a grant, a level or a reason.
"""

from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.raising import expire_due
from jess.commands.decisions.views import DecisionView
from jess.commands.effects.actions import Effect, EffectRef, TargetState
from jess.commands.effects.approving import ask, matter_of
from jess.commands.effects.checker import AGREED, Doubt, Opinion, Question, question_of
from jess.commands.effects.core_sharing import Compared, Comparison, comparison_of, warning_of
from jess.commands.effects.deciding import Wanted, asker_of, decide, is_declined, rules_of, warnings_of
from jess.commands.effects.journal import begin
from jess.commands.layer import Command, CommandError, Done
from jess.db.effect_models import EffectRow
from jess.db.user import require_user
from shared.effect_contract import Claim


class DeclinedError(CommandError):
    """You said no to this action on this target: a run may ask again only to answer what you write after it (D16)."""

    code = "declined"

    def __init__(self) -> None:
        # Without its title, which may quote someone else: the run knows what it asked for
        super().__init__("The user declined this. Go on without it, and don't propose it again")


class Requested(BaseModel):
    """
    One of five: it began, a card asks, it is made or under way already, or a model is to be asked first.

    That is `comparison`, of its text with the core facts, or `question`, for the safety checker.
    """

    effect_id: UUID | None = None
    claim: Claim | None = None
    card: DecisionView | None = None
    already: Literal["waiting", "running", "done", "uncertain"] | None = None
    comparison: Comparison | None = None
    question: Question | None = None


class RequestEffect(Command[Requested]):
    command = "effects.request"
    apart = True
    final = True
    effect: EffectRef
    # What it acts on, as code just read it
    target: TargetState | None = None
    # What its text gives away of the core facts, once it was compared
    compared: Compared | None = None
    # What the safety checker said, once it was asked
    opinion: Opinion | None = None

    async def apply(self, session: AsyncSession) -> Done[Requested]:
        wanted = Wanted.by(await asker_of(session), self.effect.build(), self.target)
        declared, claim, title = wanted.declared, wanted.claim, wanted.effect.title()
        # Two runs that want the same take turns
        key = f"effect:{await require_user(session)}:{declared.connection}:{claim.action}:{claim.target}"
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key})
        if already := await _already(session, wanted):
            return Done("Asked for already", Requested.model_validate({"already": already}))
        # One left unanswered is a no, also before its job marks it
        await expire_due(session, matter_of(wanted))
        rules = await rules_of(session)
        declined = await is_declined(session, wanted)
        verdict = decide(claim, declared.connection, list(rules.values()), declined=declined)
        if verdict.does == "refuse":
            raise DeclinedError
        comparison = await comparison_of(session, wanted)
        if comparison is not None and self.compared is None:
            return Done("To be compared first", Requested(comparison=comparison), space_id=declared.space_id)
        warnings, doubt, reasons = await warnings_of(session, wanted), None, ()
        if comparison is not None and (warning := warning_of(comparison, self.compared)) is not None:
            warnings = *warnings, warning
        # Last, and only for what would begin: whatever it says, a card stays a card
        if verdict.does == "act" and not warnings and claim.reaches_others:
            question = await question_of(session, wanted, verdict.rule)
            if self.opinion is None:
                return Done("To be checked first", Requested(question=question), space_id=declared.space_id)
            doubt = self.opinion.doubt if self.opinion.about == question.digest else Doubt.CHANGED
            reasons = (AGREED,)
        if verdict.does == "ask" or warnings or doubt is not None:
            raised = await ask(session, wanted, warnings=warnings, doubt=doubt and doubt.words)
            return Done(raised.summary, Requested(card=raised.value), space_id=declared.space_id)
        rule_id = next((key for key, rule in rules.items() if rule == verdict.rule), None)
        level = verdict.rule.level if verdict.rule else None
        effect_id = await begin(session, wanted, rule_id=rule_id, level=level, reasons=reasons)
        return Done(f"Started: {title}", Requested(effect_id=effect_id, claim=claim), declared.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.effects.examples import example_effect  # noqa: PLC0415 - examples use the commands

        return cls.of(await example_effect(session), None)

    @classmethod
    def of(
        cls,
        effect: Effect,
        target: TargetState | None,
        opinion: Opinion | None = None,
        compared: Compared | None = None,
    ) -> Self:
        return cls(effect=EffectRef.of(effect), target=target, opinion=opinion, compared=compared)


async def _already(session: AsyncSession, wanted: Wanted) -> str | None:
    """
    How the same effect stands, when it isn't to be made again, whatever its target's version, which it changes itself.

    It is under way, nobody knows whether it was made, or it is the last thing this run did to its target. Another run may make it again once it is done, as a
    routine does each week.
    """
    on_target = select(EffectRow).where(
        EffectRow.connection == wanted.declared.connection, EffectRow.target == wanted.claim.target
    )
    ref = EffectRef.of(wanted.effect)
    same = EffectRow.action == ref.action, EffectRow.arguments == ref.arguments
    going = on_target.where(*same, EffectRow.state.in_(("waiting", "running", "uncertain")))
    if (row := (await session.execute(going.limit(1))).scalar_one_or_none()) is not None:
        return row.state
    if wanted.asker.run_id is None:
        return None
    mine = on_target.where(EffectRow.run_id == wanted.asker.run_id, EffectRow.state == "done")
    done = (await session.execute(mine.order_by(EffectRow.id.desc()))).scalars().all()
    # With no version to tell them apart, the very same is never made twice in one run
    again = any(row.digest == wanted.claim.digest for row in done) or (
        bool(done) and (done[0].action, done[0].arguments) == (ref.action, ref.arguments)
    )
    return "done" if again else None
