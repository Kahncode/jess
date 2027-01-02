"""
What the run that acted on a website answers, and what becomes of its effect (tech §5.5).

Its answer is a model's, which read a page: code holds it to what the browser did and to the page as it is at the end.
When these don't say that it was done, nor that nothing was sent, you are asked.
"""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from jess.commands.effects.actions import EffectFailedError
from jess.commands.refused import CommandError
from jess.commands.runs.on_a_website import OnAWebsite


class Why(StrEnum):
    """Why it wasn't done. The page's own words for it stay with the run: they are someone else's."""

    NEEDS_MORE = "needs_more"
    SIGN_IN = "sign_in"
    HUMAN_CHECK = "human_check"
    OTHER_SITE = "other_site"
    NOT_THERE = "not_there"
    REFUSED = "refused"
    OTHER = "other"


_WORDS = {
    Why.NEEDS_MORE: "The site asks for something I wasn't given",
    Why.SIGN_IN: "The site wants a sign-in first",
    Why.HUMAN_CHECK: "The site wants to check that a person is there, which is yours to do",
    Why.OTHER_SITE: "It goes on on another site, which wasn't part of what you approved",
    Why.NOT_THERE: "I didn't find where to do it on the site",
    Why.REFUSED: "The site refused it",
    Why.OTHER: "I couldn't do it on this site",
}


class Ending(BaseModel):
    """
    How it ended.

    `done`: the site says so, and `words` are the page's own that say it, copied. `not_done`: nothing was sent, or the site refused it: `why`, and `words` for what it asks or says. `unsure`: you can't tell.
    """

    outcome: Literal["done", "not_done", "unsure"]
    words: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] = ""
    why: Why | None = Field(default=None, description="Only with not_done")


class CantTellError(CommandError):
    """It may have been done: the effect is then `uncertain`, and is never tried again."""

    code = "cant_tell"

    def __init__(self) -> None:
        super().__init__("The site didn't say clearly whether it went through")


_NOTHING_CLICKED = "You clicked nothing, so nothing was sent. Go on, or answer not_done"
_NOT_SAID = (
    "The page as it is now doesn't say these words, or it said them before you clicked. Copy the words that say it was"
    " done, or answer unsure"
)


def problem(ending: Ending, site: OnAWebsite) -> str | None:
    """What doesn't hold in the answer, in words for the model. None: it holds."""
    if ending.outcome != "done":
        return None
    if not site.clicked:
        return _NOTHING_CLICKED
    return None if site.says(ending.words) else _NOT_SAID


def settle(ending: Ending, site: OnAWebsite) -> None:
    """Returns when it was done. `EffectFailedError`: it wasn't. `CantTellError`: nobody knows."""
    if ending.outcome == "done":
        return
    if (ending.outcome == "unsure" and site.begun) or site.may_have_sent:
        raise CantTellError
    raise EffectFailedError(_WORDS[ending.why or Why.OTHER])
