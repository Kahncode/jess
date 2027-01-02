"""
The one card that proposes going out from home (features §18b): raised once ever, by code, with no model's word in it.

A researcher's run raises it at its end, when the server was refused. Whatever you answer, even by dismissing it, it never
comes again: the route stays in Settings.
"""

from dataclasses import dataclass
from typing import Any

from sqlalchemy import func, or_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import Beside
from jess.commands.decisions.home_route import HomeRouteBeside
from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Actor, Command, execute
from jess.commands.onboarding.progress import read_onboarding
from jess.commands.runs.on_the_web import OnTheWeb
from jess.db.home_models import HomeRoute
from jess.db.user import require_user

MATTER = "home_route.suggest"
# "Set it up" opens Settings, Browse from home (web/src/routes/inbox/card.tsx)
SET_UP, STAY = "set_up", "stay"
_OFFER = "A computer at home can pass my searches and pages on. I get no access to your home network."


class SuggestHomeRoute(DecisionKind):
    name = MATTER
    template = Template.CHOOSE
    words = CardWords.OURS
    undated = "A suggestion: until you answer, everything goes out from the server as before"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:  # noqa: ARG002
        if isinstance(answer, ChooseAnswer) and answer.option == STAY:
            return "I won't ask again. It stays in Tools and models."
        return "It takes about 5 minutes."

    async def beside(self, session: AsyncSession, card: DecisionView) -> Beside | None:  # noqa: ARG002
        return HomeRouteBeside()


register_kind(SuggestHomeRoute())


@dataclass(frozen=True)
class Refused:
    """What a run met, going out from the server."""

    # The sites that answered it, and those of them that refused it
    asked: int
    sites: int
    # No search engine answered
    engines: bool

    @classmethod
    def of(cls, web: OnTheWeb) -> Refused:
        return cls(len(web.answered_direct), len(web.refused_direct), web.engines_refused_direct)

    def __bool__(self) -> bool:
        return self.engines or self.sites > 0

    def line(self) -> str:
        if self.sites == 0:
            who = "Every search engine"
        else:
            who = "A site" if self.asked == 1 else f"{self.sites} of {self.asked} sites"
        return f"{who} refused me today, because I come from a server. {_OFFER}"


async def suggest_home_route(session: AsyncSession, refused: Refused) -> bool:
    """Whether it was raised now. Runs that end together raise one: the row is written with the card."""
    if not refused or (await read_onboarding(session)).finished_at is None:
        # Before you finished, the onboarding proposes it by itself
        return False
    write = insert(HomeRoute).values(user_id=await require_user(session), suggested_at=func.now())
    never_yet = write.on_conflict_do_update(
        index_elements=["user_id"],
        set_={"suggested_at": func.now()},
        where=~or_(HomeRoute.suggested_at.is_not(None), HomeRoute.turned_on_at.is_not(None)),
    )
    if (await session.execute(never_yet.returning(HomeRoute.user_id))).scalar_one_or_none() is None:
        return False
    options = [Option(key=SET_UP, label="Set it up"), Option(key=STAY, label="No, stay on the server")]
    payload = ChoosePayload(title="Let me browse from your home?", line=refused.line(), options=options)
    await execute(session, RaiseDecision(kind=MATTER, matter_key=MATTER, payload=payload), actor=Actor.JESS)
    return True
