"""
Which model each role uses (tech §4.3, D100): the main or the cheap one you picked, unless the role has its own.

Speech to text needs a model of another kind: the cheapest that transcribes, unless you set one (D107). Only the roles
this release uses are offered. The others already follow the main model, and are offered by the milestone that uses
them; embeddings come with theirs.
"""

import uuid
from enum import StrEnum
from typing import Literal, Self

from pydantic import BaseModel
from sqlalchemy import delete, insert, select, union, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.models.prices import examples, price_of
from jess.commands.models.speech import cheapest_speech, speech_model
from jess.db.model_models import ModelChoice, ModelPrice, SpeechModel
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
)
_WORDS = {
    Role.CHAT: "conversations",
    Role.PLANNING: "planning",
    Role.DRAFTING: "drafting",
    Role.VISION: "pictures",
    Role.CLASSIFIER: "sorting",
    Role.SUMMARIES: "summaries",
    Role.SPEECH_TO_TEXT: "speech to text",
}


class RoleNotOfferedError(CommandError):
    status = 422
    code = "role_not_offered"

    def __init__(self, role: Role) -> None:
        super().__init__(f"Nothing uses a model for {role.value} yet")


class RoleView(BaseModel):
    role: Role
    # The one it uses without its own
    follows: Slot
    # Its own; None: it uses the one it follows
    own: str | None


class ChoicesView(BaseModel):
    main: str | None
    cheap: str | None
    # The cheapest that transcribes, which speech to text uses without its own. None: there is none
    cheapest_speech: str | None
    roles: list[RoleView]
    # Chosen, but no longer in the provider's list: what uses them is refused until you pick another
    gone: list[str]


def follows(role: Role) -> Slot:
    if role is Role.SPEECH_TO_TEXT:
        return "cheapest_speech"
    return "cheap" if role in _CHEAP else "main"


async def _chosen(session: AsyncSession) -> dict[str, str]:
    return dict((await session.execute(select(ModelChoice.slot, ModelChoice.model))).all())


async def model_for(session: AsyncSession, role: Role) -> str | None:
    """The model the role uses, None while none was picked."""
    chosen = await _chosen(session)
    if (own := chosen.get(role.value)) is not None:
        return own
    return await cheapest_speech(session) if role is Role.SPEECH_TO_TEXT else chosen.get(follows(role))


async def read_choices(session: AsyncSession) -> ChoicesView:
    chosen = await _chosen(session)
    known = union(select(ModelPrice.model), select(SpeechModel.model)).subquery()
    listed = set((await session.execute(select(known.c.model).where(known.c.model.in_(chosen.values())))).scalars())
    return ChoicesView(
        main=chosen.get("main"),
        cheap=chosen.get("cheap"),
        cheapest_speech=await cheapest_speech(session),
        roles=[RoleView(role=role, follows=follows(role), own=chosen.get(role.value)) for role in OFFERED],
        gone=sorted(set(chosen.values()) - listed),
    )


async def _choose(session: AsyncSession, slot: str, model: str) -> str:
    """Set it, and give the model's name."""
    speech = slot == Role.SPEECH_TO_TEXT
    name = (await speech_model(session, model) if speech else await price_of(session, model)).name
    changed = update(ModelChoice).where(ModelChoice.slot == slot).values(model=model).returning(ModelChoice.id)
    if (await session.execute(changed)).first() is None:
        values = {"id": uuid.uuid7(), "user_id": await require_user(session), "slot": slot, "model": model}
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
    """Give a role a model of its own, or with None, the one it follows again."""

    command = "models.set_role"
    role: Role
    model: str | None

    async def apply(self, session: AsyncSession) -> Done[ChoicesView]:
        if self.role not in OFFERED:
            raise RoleNotOfferedError(self.role)
        if self.model is None:
            await session.execute(delete(ModelChoice).where(ModelChoice.slot == self.role.value))
            said = "the cheapest model" if self.role is Role.SPEECH_TO_TEXT else f"the {follows(self.role)} model"
        else:
            said = await _choose(session, self.role.value, self.model)
        return Done(f"Use {said} for {_WORDS[self.role]}", await read_choices(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        main, _ = await examples(session)
        return cls(role=Role.CHAT, model=main)
