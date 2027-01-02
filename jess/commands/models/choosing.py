"""
Changing your picks (tech §4.3, D212): the first of a list, or the whole list, one model at a time. Each has its Undo.

Speech, reading aloud and the brain's search take a model of another kind, and keep one: the brain's index is built with
it, and a voice is one model's.
"""

from typing import Literal, Self

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.commands.models.embeddings import embedding_model
from jess.commands.models.picks import Pick, chosen_models, clear, order, put, remove
from jess.commands.models.prices import ModelNotListedError, examples, price_of
from jess.commands.models.roles import OF_ANOTHER_KIND, WORDS, ChoicesView, Role, follows, read_choices
from jess.commands.models.speech import speech_model
from jess.commands.models.voices import voice_model, voice_of
from shared.models_contract import Place

type ListOf = Literal["main", "cheap"] | Role
# Where a role that needs a model of another kind finds it
_LISTED = {
    Role.SPEECH_TO_TEXT.value: speech_model,
    Role.EMBEDDINGS.value: embedding_model,
    Role.TEXT_TO_SPEECH.value: voice_model,
}
_WITHOUT_ITS_OWN = dict.fromkeys(OF_ANOTHER_KIND, "no model") | {Role.SPEECH_TO_TEXT: "the cheapest model"}


class NoVoiceError(CommandError):
    status = 422
    code = "no_voice"

    def __init__(self) -> None:
        super().__init__("Only the model that reads aloud has a voice")


class OneModelError(CommandError):
    status = 422
    code = "one_model"

    def __init__(self) -> None:
        super().__init__("This one keeps a single model: pick another in its place")


class NotInListError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("This model isn't in that list")


class WrongOrderError(CommandError):
    code = "list_changed"

    def __init__(self) -> None:
        super().__init__("The list changed meanwhile: look at it again")


def words_of(slot: str) -> str:
    """After "for": the main model, drafting."""
    return f"the {slot} model" if slot in {"main", "cheap"} else WORDS[Role(slot)]


async def name_of(session: AsyncSession, slot: str, pick: Pick) -> str:
    """The model's name. A `NotFoundError`: it can't be picked there, as its price isn't known."""
    if (kept_in := _LISTED.get(slot)) is None:
        return (await price_of(session, pick)).name
    if pick.place is not Place.OPENROUTER:
        raise ModelNotListedError(pick)
    return (await kept_in(session, pick.model)).name


async def replace_in(session: AsyncSession, slot: str, pick: Pick, instead_of: Pick | None, voice: str | None) -> str:
    """Put it in the place of that one, and give its name."""
    name = await name_of(session, slot, pick)
    await put(session, slot, pick, instead_of, voice)
    return name


async def _first(session: AsyncSession, slot: str) -> Pick | None:
    return next(iter((await chosen_models(session)).get(slot, [])), None)


class PickModels(Command[ChoicesView]):
    """Pick the first main model, the first cheap one, or both. Roles with their own keep it, and so does the rest of the list."""

    command = "models.pick"
    main: Pick | None = None
    cheap: Pick | None = None

    async def apply(self, session: AsyncSession) -> Done[ChoicesView]:
        said = [
            f"{await replace_in(session, slot, pick, await _first(session, slot), None)} as the {slot} model"
            for slot, pick in (("main", self.main), ("cheap", self.cheap))
            if pick is not None
        ]
        return Done(f"Picked {' and '.join(said) or 'no model'}", await read_choices(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        main, cheap = await examples(session)
        await execute(session, cls(main=cheap), actor=Actor.YOU)
        return cls(main=main, cheap=cheap)


class SetRoleModel(Command[ChoicesView]):
    """Give a role a first model of its own, with a voice to read aloud, or with None, those it follows again."""

    command = "models.set_role"
    role: Role
    model: Pick | None
    # To read aloud: one of the model's, its first when none is said
    voice: str | None = None

    async def apply(self, session: AsyncSession) -> Done[ChoicesView]:
        reads = self.role is Role.TEXT_TO_SPEECH
        if self.voice is not None and (not reads or self.model is None):
            raise NoVoiceError
        slot = self.role.value
        if self.model is None:
            await clear(session, slot)
            said = _WITHOUT_ITS_OWN.get(self.role, f"the {follows(self.role)} model")
        else:
            voice = await voice_of(session, self.model.model, self.voice) if reads else None
            said = await replace_in(session, slot, self.model, await _first(session, slot), voice)
            said = said if voice is None else f"{said}, {voice}"
        return Done(f"Use {said} for {WORDS[self.role]}", await read_choices(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        main, _ = await examples(session)
        return cls(role=Role.CHAT, model=main)


def _takes_several(slot: ListOf) -> None:
    if slot in OF_ANOTHER_KIND:
        raise OneModelError


class AddModel(Command[ChoicesView]):
    """Add a model at the end of a list: it is used when those before it can't answer. One already there moves."""

    command = "models.add"
    slot: ListOf
    model: Pick

    async def apply(self, session: AsyncSession) -> Done[ChoicesView]:
        _takes_several(self.slot)
        name = await name_of(session, self.slot, self.model)
        await put(session, self.slot, self.model, None)
        return Done(f"Added {name} for {words_of(self.slot)}", await read_choices(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        main, cheap = await examples(session)
        await execute(session, PickModels(main=main), actor=Actor.YOU)
        return cls(slot="main", model=cheap)


class RemoveModel(Command[ChoicesView]):
    """Take a model out of a list. A role left without one follows the main or the cheap list again."""

    command = "models.remove"
    slot: ListOf
    model: Pick

    async def apply(self, session: AsyncSession) -> Done[ChoicesView]:
        _takes_several(self.slot)
        if not await remove(session, self.slot, self.model):
            raise NotInListError
        return Done(f"Took {self.model.model} out for {words_of(self.slot)}", await read_choices(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        added = await AddModel.example(session)
        await execute(session, added, actor=Actor.YOU)
        return cls(slot=added.slot, model=added.model)


class OrderModels(Command[ChoicesView]):
    """Put the models of a list in this order: all of them, each once."""

    command = "models.order"
    slot: ListOf
    models: tuple[Pick, ...]

    async def apply(self, session: AsyncSession) -> Done[ChoicesView]:
        _takes_several(self.slot)
        there = (await chosen_models(session)).get(self.slot, [])
        if len(self.models) != len(there) or set(self.models) != set(there):
            raise WrongOrderError
        await order(session, self.slot, self.models)
        return Done(f"Changed the order of the models for {words_of(self.slot)}", await read_choices(session))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        added = await AddModel.example(session)
        await execute(session, added, actor=Actor.YOU)
        return cls(slot="main", models=tuple(reversed((await chosen_models(session))["main"])))
