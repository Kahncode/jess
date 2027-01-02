"""
Which models each role uses (tech §4.3, D100): the list of the main or the cheap pick, unless the role has its own.

Speech to text needs a model of another kind: the cheapest that transcribes, unless you set one (D107). Embeddings, the
brain's search by meaning, and reading aloud follow none: without a model of their own they aren't used (D135, D132).
Reading aloud has a voice of its model too.
"""

from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.models.picks import Pick, chosen_models
from jess.commands.models.rests import read_rests
from jess.commands.models.speech import cheapest_speech
from jess.db.model_models import EmbeddingModel, ModelChoice, ModelPrice, SpeechModel, VoiceModel
from shared.models_contract import Place


class Role(StrEnum):
    CHAT = "chat"
    PLANNING = "planning"
    DRAFTING = "drafting"
    RESEARCH = "research"
    VISION = "vision"
    CLASSIFIER = "classifier"
    SUMMARIES = "summaries"
    SPEECH_TO_TEXT = "speech_to_text"
    EMBEDDINGS = "embeddings"
    TEXT_TO_SPEECH = "text_to_speech"


type Slot = Literal["main", "cheap", "cheapest_speech"]
_CHEAP = frozenset({Role.CLASSIFIER, Role.SUMMARIES})
WORDS = {
    Role.CHAT: "conversations",
    Role.PLANNING: "planning",
    Role.DRAFTING: "drafting",
    Role.RESEARCH: "reading the web",
    Role.VISION: "pictures",
    Role.CLASSIFIER: "sorting",
    Role.SUMMARIES: "summaries",
    Role.SPEECH_TO_TEXT: "speech to text",
    Role.EMBEDDINGS: "the brain's search",
    Role.TEXT_TO_SPEECH: "reading aloud",
}


# Not used without a model of their own
_OPTIONAL = frozenset({Role.EMBEDDINGS, Role.TEXT_TO_SPEECH})
# A model of another kind, which OpenRouter alone gives: these keep one each
OF_ANOTHER_KIND = frozenset({Role.SPEECH_TO_TEXT, *_OPTIONAL})


class PickView(Pick, frozen=True):
    """A model of a list, in its order."""

    # It is no longer in its place's list: it is passed over until you pick another
    gone: bool
    # Until when it can't answer: it is at its limit, or down. None: it can
    rests_until: datetime | None


class RoleView(BaseModel):
    role: Role
    # The one it uses without its own. None: it is not used without
    follows: Slot | None
    # Its own, the first tried first; empty: it uses those it follows
    own: list[PickView]
    # Of reading aloud, with its own: the voice picked
    voice: str | None = None


class ChoicesView(BaseModel):
    # The first tried first; empty until one is picked
    main: list[PickView]
    cheap: list[PickView]
    # The cheapest that transcribes, which speech to text uses without its own. None: there is none
    cheapest_speech: str | None
    roles: list[RoleView]


def follows(role: Role) -> Slot | None:
    if role in _OPTIONAL:
        return None
    if role is Role.SPEECH_TO_TEXT:
        return "cheapest_speech"
    return "cheap" if role in _CHEAP else "main"


async def models_for(session: AsyncSession, role: Role, *, first: Pick | None = None) -> list[Pick]:
    """
    The models the role uses, the first tried first. Empty while none was picked.

    `first`: tried before them, as a chat's own model is.
    """
    picks = await _of_role(session, role)
    return picks if first is None else [first, *(each for each in picks if each != first)]


async def _of_role(session: AsyncSession, role: Role) -> list[Pick]:
    chosen = await chosen_models(session)
    if own := chosen.get(role.value):
        return own
    if role is Role.SPEECH_TO_TEXT:
        cheapest = await cheapest_speech(session)
        return [] if cheapest is None else [Pick(place=Place.OPENROUTER, model=cheapest)]
    return chosen.get(slot, []) if (slot := follows(role)) is not None else []


async def model_for(session: AsyncSession, role: Role) -> Pick | None:
    """The first model the role uses, None while none was picked."""
    return next(iter(await models_for(session, role)), None)


async def price_for(session: AsyncSession, role: Role) -> ModelPrice | None:
    """The price of the first model the role uses, with what it can do."""
    return None if (pick := await model_for(session, role)) is None else await known_price(session, pick)


async def known_price(session: AsyncSession, pick: Pick) -> ModelPrice | None:
    query = select(ModelPrice).where(ModelPrice.place == pick.place.value, ModelPrice.model == pick.model)
    return (await session.execute(query)).scalar_one_or_none()


async def voice_picked(session: AsyncSession) -> str | None:
    """The voice that reads aloud, None while no model does."""
    picked = select(ModelChoice.voice).where(ModelChoice.slot == Role.TEXT_TO_SPEECH.value)
    return (await session.execute(picked)).scalar_one_or_none()


async def _listed(session: AsyncSession) -> set[Pick]:
    """All there is to pick from, whatever its kind."""
    text = await session.execute(select(ModelPrice.place, ModelPrice.model))
    found = {Pick(place=Place(place), model=model) for place, model in text}
    for table in (SpeechModel, EmbeddingModel, VoiceModel):
        found |= {Pick(place=Place.OPENROUTER, model=each) for each in await session.scalars(select(table.model))}
    return found


async def read_choices(session: AsyncSession) -> ChoicesView:
    chosen, listed, rests = await chosen_models(session), await _listed(session), await read_rests(session)
    voice = await voice_picked(session)

    def shown(slot: str) -> list[PickView]:
        return [
            PickView(**pick.model_dump(), gone=pick not in listed, rests_until=rest.until if rest else None)
            for pick in chosen.get(slot, [])
            for rest in [rests.of(pick)]
        ]

    roles = [
        RoleView(
            role=role,
            follows=follows(role),
            own=shown(role.value),
            voice=voice if role is Role.TEXT_TO_SPEECH else None,
        )
        for role in Role
    ]
    return ChoicesView(
        main=shown("main"), cheap=shown("cheap"), cheapest_speech=await cheapest_speech(session), roles=roles
    )
