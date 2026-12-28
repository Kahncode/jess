"""
Which model each role uses (tech §4.3, D100): the main or the cheap one you picked, unless the role has its own.

Speech to text needs a model of another kind: the cheapest that transcribes, unless you set one (D107). Only the roles
this release uses are offered. The others already follow the main model, and are offered by the milestone that uses
them. Embeddings, the brain's search by meaning, and reading aloud follow none: without a model of their own they aren't
used (D135, D132). Reading aloud has a voice of its model too.
"""

import uuid
from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel
from sqlalchemy import delete, insert, select, union, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.models.embeddings import embedding_model
from jess.commands.models.prices import examples, price_of
from jess.commands.models.speech import cheapest_speech, speech_model
from jess.commands.models.voices import voice_model, voice_of
from jess.db.model_models import EmbeddingModel, ModelChoice, ModelPrice, SpeechModel, VoiceModel
from jess.db.user import require_user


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
OFFERED = (
    Role.CHAT,
    Role.PLANNING,
    Role.DRAFTING,
    Role.VISION,
    Role.CLASSIFIER,
    Role.SUMMARIES,
    Role.SPEECH_TO_TEXT,
    Role.EMBEDDINGS,
    Role.TEXT_TO_SPEECH,
)
WORDS = {
    Role.CHAT: "conversations",
    Role.PLANNING: "planning",
    Role.DRAFTING: "drafting",
    Role.VISION: "pictures",
    Role.CLASSIFIER: "sorting",
    Role.SUMMARIES: "summaries",
    Role.SPEECH_TO_TEXT: "speech to text",
    Role.EMBEDDINGS: "the brain's search",
    Role.TEXT_TO_SPEECH: "reading aloud",
}


# Not used without a model of their own
_OPTIONAL = frozenset({Role.EMBEDDINGS, Role.TEXT_TO_SPEECH})
_WITHOUT_ITS_OWN = {Role.SPEECH_TO_TEXT: "the cheapest model"} | dict.fromkeys(_OPTIONAL, "no model")


class RoleNotOfferedError(CommandError):
    status = 422
    code = "role_not_offered"

    def __init__(self, role: Role) -> None:
        super().__init__(f"Nothing uses a model for {role.value} yet")


class NoVoiceError(CommandError):
    status = 422
    code = "no_voice"

    def __init__(self) -> None:
        super().__init__("Only the model that reads aloud has a voice")


class RoleView(BaseModel):
    role: Role
    # The one it uses without its own. None: it is not used without
    follows: Slot | None
    # Its own; None: it uses the one it follows
    own: str | None
    # Of reading aloud, with its own: the voice picked
    voice: str | None = None


class ChoicesView(BaseModel):
    main: str | None
    cheap: str | None
    # The cheapest that transcribes, which speech to text uses without its own. None: there is none
    cheapest_speech: str | None
    roles: list[RoleView]
    # Chosen, but no longer in the provider's list: what uses them is refused until you pick another
    gone: list[str]


def follows(role: Role) -> Slot | None:
    if role in _OPTIONAL:
        return None
    if role is Role.SPEECH_TO_TEXT:
        return "cheapest_speech"
    return "cheap" if role in _CHEAP else "main"


async def chosen_models(session: AsyncSession) -> dict[str, str]:
    """The picks: the main and the cheap model, and a role's own."""
    return dict((await session.execute(select(ModelChoice.slot, ModelChoice.model))).all())


async def model_for(session: AsyncSession, role: Role) -> str | None:
    """The model the role uses, None while none was picked."""
    chosen = await chosen_models(session)
    if (own := chosen.get(role.value)) is not None:
        return own
    if role is Role.SPEECH_TO_TEXT:
        return await cheapest_speech(session)
    return chosen.get(slot) if (slot := follows(role)) is not None else None


async def voice_picked(session: AsyncSession) -> str | None:
    """The voice that reads aloud, None while no model does."""
    picked = select(ModelChoice.voice).where(ModelChoice.slot == Role.TEXT_TO_SPEECH.value)
    return (await session.execute(picked)).scalar_one_or_none()


def _role_view(role: Role, chosen: dict[str, str], voice: str | None) -> RoleView:
    said = voice if role is Role.TEXT_TO_SPEECH else None
    return RoleView(role=role, follows=follows(role), own=chosen.get(role.value), voice=said)


async def read_choices(session: AsyncSession) -> ChoicesView:
    chosen = await chosen_models(session)
    known = union(*(select(table.model) for table in (ModelPrice, SpeechModel, EmbeddingModel, VoiceModel))).subquery()
    listed = set((await session.execute(select(known.c.model).where(known.c.model.in_(chosen.values())))).scalars())
    voice = await voice_picked(session)
    return ChoicesView(
        main=chosen.get("main"),
        cheap=chosen.get("cheap"),
        cheapest_speech=await cheapest_speech(session),
        roles=[_role_view(role, chosen, voice) for role in OFFERED],
        gone=sorted(set(chosen.values()) - listed),
    )


# Where a role that needs a model of another kind finds it
_LISTED = {
    Role.SPEECH_TO_TEXT.value: speech_model,
    Role.EMBEDDINGS.value: embedding_model,
    Role.TEXT_TO_SPEECH.value: voice_model,
}


async def _choose(session: AsyncSession, slot: str, model: str, voice: str | None = None) -> str:
    """Set it, and give the model's name."""
    name = (await _LISTED.get(slot, price_of)(session, model)).name
    changed = (
        update(ModelChoice).where(ModelChoice.slot == slot).values(model=model, voice=voice).returning(ModelChoice.id)
    )
    if (await session.execute(changed)).first() is None:
        values = {
            "id": uuid.uuid7(),
            "user_id": await require_user(session),
            "slot": slot,
            "model": model,
            "voice": voice,
        }
        await session.execute(insert(ModelChoice).values(**values))
    return name


class PickModels(Command[ChoicesView]):
    """Pick the main model, the cheap one, or both. Roles with their own keep it."""

    command = "models.pick"
    main: str | None = None
    cheap: str | None = None

    async def apply(self, session: AsyncSession) -> Done[ChoicesView]:
        said = [
            f"{await _choose(session, slot, model)} as the {slot} model"
            for slot, model in (("main", self.main), ("cheap", self.cheap))
            if model is not None
        ]
        return Done(f"Picked {' and '.join(said) or 'no model'}", await read_choices(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        main, cheap = await examples(session)
        await execute(session, cls(main=cheap), actor=Actor.YOU)
        return cls(main=main, cheap=cheap)


class SetRoleModel(Command[ChoicesView]):
    """Give a role a model of its own, with a voice to read aloud, or with None, the one it follows again."""

    command = "models.set_role"
    role: Role
    model: str | None
    # To read aloud: one of the model's, its first when none is said
    voice: str | None = None

    async def apply(self, session: AsyncSession) -> Done[ChoicesView]:
        if self.role not in OFFERED:
            raise RoleNotOfferedError(self.role)
        if self.voice is not None and (self.role is not Role.TEXT_TO_SPEECH or self.model is None):
            raise NoVoiceError
        if self.model is None:
            await session.execute(delete(ModelChoice).where(ModelChoice.slot == self.role.value))
            said = _WITHOUT_ITS_OWN.get(self.role, f"the {follows(self.role)} model")
        else:
            reads = self.role is Role.TEXT_TO_SPEECH
            voice = await voice_of(session, self.model, self.voice) if reads else None
            said = await _choose(session, self.role.value, self.model, voice)
            said = said if voice is None else f"{said}, {voice}"
        return Done(f"Use {said} for {WORDS[self.role]}", await read_choices(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        main, _ = await examples(session)
        return cls(role=Role.CHAT, model=main)
