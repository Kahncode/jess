"""`/api/models`: the places models come from and their keys, the models with their prices, and your picks (tech §4.3)."""

from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.secrets import SecureField
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.backups.first import try_first
from jess.commands.models.choosing import AddModel, ListOf, OrderModels, PickModels, RemoveModel, SetRoleModel
from jess.commands.models.daily import ROUTINE
from jess.commands.models.embeddings import EmbeddingModelView, list_embedding_models
from jess.commands.models.key import open_key_field, try_key
from jess.commands.models.picks import Pick
from jess.commands.models.places import ModelPlaceView, read_places
from jess.commands.models.prices import ModelView, list_models, read_prices
from jess.commands.models.roles import ChoicesView, Role, read_choices
from jess.commands.models.speech import SpeechModelView, list_speech_models
from jess.commands.models.voices import VoiceModelView, list_voice_models
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.inventory import SecretView
from shared.models_contract import Place

router = APIRouter(prefix="/models", tags=["models"])
_VAULT: dict[int | str, dict[str, Any]] = {
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "The vault doesn't answer, or can't be opened"},
}
_KEY: dict[int | str, dict[str, Any]] = _VAULT | {
    HTTPStatus.NOT_FOUND: {"description": "No key yet"},
    HTTPStatus.UNPROCESSABLE_CONTENT: {
        "description": "`key_refused`: the place refused it; `no_credit`: OpenRouter's account has none left; "
        "`key_limit_reached`: the key used all of its own limit"
    },
    HTTPStatus.BAD_GATEWAY: {"description": "`no_answer` or `prices_unread`: the place didn't answer"},
}
_UNLISTED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "The place lists no such model with a price"},
    HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "`no_voice`: only reading aloud has one"},
}


_LIST: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "The place lists no such model with a price, or it isn't in the list"},
    HTTPStatus.CONFLICT: {"description": "`list_changed`: these aren't all the models of the list"},
    HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "`one_model`: this role keeps a single model"},
}


class RoleModel(BaseModel):
    # None: those the role follows again; for the brain's search and reading aloud, no model
    model: Pick | None
    # To read aloud: one of the model's, its first when none is said
    voice: str | None = None


class ListModels(BaseModel):
    # All those of the list, each once
    models: tuple[Pick, ...]


def _client(request: Request) -> SecretsClient:
    return request.app.state.secrets


@router.get("")
async def get_models(session: Session) -> list[ModelView]:
    """The models to pick from, by name, with their prices. Empty until the key was tested."""
    return await list_models(session)


@router.get("/speech")
async def get_speech_models(session: Session) -> list[SpeechModelView]:
    """The models that turn a recording into text and keep nothing of it, the cheapest first."""
    return await list_speech_models(session)


@router.get("/embeddings")
async def get_embedding_models(session: Session) -> list[EmbeddingModelView]:
    """The models that find pages of the brain by their meaning and keep nothing of it, the cheapest first."""
    return await list_embedding_models(session)


@router.get("/voices")
async def get_voice_models(session: Session) -> list[VoiceModelView]:
    """The models that read aloud and keep nothing of it, with their voices, the cheapest first."""
    return await list_voice_models(session)


@router.get("/places")
async def get_places(session: Session) -> list[ModelPlaceView]:
    """Where models can come from, and what each keeps of what it is sent."""
    return await read_places(session)


@router.post("/places/{place}/fields", responses=_VAULT)
async def open_models_key_field(request: Request, session: Session, place: Place) -> SecureField:
    """Open a secure field for the place's key, in place of the one there was. Test it once saved."""
    return SecureField.of(await open_key_field(session, _client(request), place))


@router.post("/places/{place}/test", responses=_KEY)
async def test_models_key(request: Request, session: Session, place: Place) -> Written[SecretView]:
    """Try the key, which costs nothing, then read the place's models: from then on, they are read daily."""
    client = _client(request)
    secret = await try_key(session, client, place)
    await read_prices(session, client, [place])
    await try_first(session, ROUTINE, datetime.now(UTC))
    return Written(change_set_id=None, value=secret)


@router.get("/roles")
async def get_roles(session: Session) -> ChoicesView:
    """The main and the cheap models, and the roles this release uses, each with its own models if it has some."""
    return await read_choices(session)


@router.patch("/roles", responses=_UNLISTED)
async def pick_models(session: Session, body: PickModels) -> Written[ChoicesView]:
    """The first of the main list, the first of the cheap one, or both. The rest of each list stays."""
    return Written.of(await execute(session, body, actor=Actor.YOU))


@router.post("/lists/{slot}", responses=_LIST)
async def add_model(session: Session, slot: ListOf, body: Pick) -> Written[ChoicesView]:
    """At the end of the main list, the cheap one, or a role's own. One that is there already moves."""
    return Written.of(await execute(session, AddModel(slot=slot, model=body), actor=Actor.YOU))


@router.post("/lists/{slot}/remove", responses=_LIST)
async def remove_model(session: Session, slot: ListOf, body: Pick) -> Written[ChoicesView]:
    return Written.of(await execute(session, RemoveModel(slot=slot, model=body), actor=Actor.YOU))


@router.put("/lists/{slot}", responses=_LIST)
async def order_models(session: Session, slot: ListOf, body: ListModels) -> Written[ChoicesView]:
    """The first is tried first."""
    return Written.of(await execute(session, OrderModels(slot=slot, models=body.models), actor=Actor.YOU))


@router.put("/roles/{role}", responses=_UNLISTED)
async def set_role_model(session: Session, role: Role, body: RoleModel) -> Written[ChoicesView]:
    return Written.of(
        await execute(session, SetRoleModel(role=role, model=body.model, voice=body.voice), actor=Actor.YOU)
    )
