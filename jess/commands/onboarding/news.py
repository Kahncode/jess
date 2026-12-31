"""
New after you finished (features §4b): a step or a feature a release adds arrives as one Inbox card.

The app sends the release's lists, fixed in its code (web/src/routes/setup/steps.ts): each step not done yet, and
each feature worth trying, with its card's words. Once you finished, each one you never met gets one card, "Set it up"
or "Skip for now", raised once: answered or dismissed, it never comes back. Skipped, it stays in Settings. Cards wait in
the Inbox only, with no time to decide by, and never notify.
"""

from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Markdown, Option, Template, Title
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.onboarding.progress import FinishOnboarding, MeetStep, SkipStep, StepKey, read_onboarding
from jess.db.models import Decision

MATTER = "onboarding:"
SET_UP, SKIP = "set-up", "skip"


class NewSetup(DecisionKind):
    """A step or a feature new since you finished: "Set it up" opens it, "Skip for now" leaves it in Settings."""

    name = "onboarding.new"
    template = Template.CHOOSE
    words = CardWords.OURS
    undated = "A suggestion: nothing waits for it"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if not isinstance(answer, ChooseAnswer) or not card.matter_key.startswith(MATTER):
            return None
        key = card.matter_key.removeprefix(MATTER)
        return MeetStep(key=key) if answer.option == SET_UP else SkipStep(key=key)


register_kind(NewSetup())


class News(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    key: StepKey
    # The card's question and its line: "Bring your things from another assistant?"
    title: Title
    line: Markdown | None = None


class RaiseNews(Command[int]):
    """Raise the card of each step and feature you never met, once you finished: how many were raised."""

    command = "onboarding.raise_news"
    news: Annotated[list[News], Field(max_length=200)]

    async def apply(self, session: AsyncSession) -> Done[int]:
        progress = await read_onboarding(session)
        if progress.finished_at is None:
            return Done("Nothing new before you finished setting up", 0)
        # Raised once: a card there is, open or closed, is never raised again
        asked = select(Decision.matter_key).where(Decision.matter_key.in_([MATTER + n.key for n in self.news]))
        raised = set((await session.execute(asked)).scalars())
        options = [Option(key=SET_UP, label="Set it up"), Option(key=SKIP, label="Skip for now")]
        new = [n for n in self.news if n.key not in progress.marks and MATTER + n.key not in raised]
        for news in new:
            payload = ChoosePayload(title=news.title, line=news.line, options=options)
            await RaiseDecision(kind=NewSetup.name, matter_key=MATTER + news.key, payload=payload).apply(session)
        summary = f"Asked: {new[0].title}" if len(new) == 1 else f"Asked {len(new)} questions about what's new"
        return Done(summary, len(new))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(session, FinishOnboarding(keys=["you"]), actor=Actor.YOU)
        return cls(news=[News(key="you", title="What should I call you?"), News(key="backups", title="Back it up?")])
