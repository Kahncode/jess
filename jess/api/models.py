"""`/api/models`: OpenRouter's key, its models with their prices, and which one each role uses (tech §4.3, D100)."""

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
from jess.commands.models.daily import ROUTINE
from jess.commands.models.embeddings import EmbeddingModelView, list_embedding_models
from jess.commands.models.key import check_credit, open_key_field, try_key
from jess.commands.models.prices import ModelView, list_models, read_prices
from jess.commands.models.roles import ChoicesView, PickModels, Role, SetRoleModel, read_choices
from jess.commands.models.speech import SpeechModelView, list_speech_models
from jess.commands.models.voices import VoiceModelView, list_voice_models
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.inventory import SecretView

router = APIRouter(prefix="/models", tags=["models"])
_VAULT: dict[int | str, dict[str, Any]] = {
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "The vault doesn't answer, or can't be opened"},
}
_KEY: dict[int | str, dict[str, Any]] = _VAULT | {
    HTTPStatus.NOT_FOUND: {"description": "No key yet"},
    HTTPStatus.UNPROCESSABLE_CONTENT: {
        "description": "`key_refused`: OpenRouter refused it; `no_credit`: its account has none left; "
        "`key_limit_reached`: the key used all of its own limit"
    },
    HTTPStatus.BAD_GATEWAY: {"description": "`no_answer` or `prices_unread`: OpenRouter didn't answer"},
}
_UNLISTED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "OpenRouter lists no such model with a price"},
    HTTPStatus.UNPROCESSABLE_CONTENT: {
        "description": "`role_not_offered`: nothing uses this role yet; `no_voice`: only reading aloud has one"
    },
}


class RoleModel(BaseModel):
    # None: the one the role follows again; for the brain's search and reading aloud, no model
    model: str | None
    # To read aloud: one of the model's, its first when none is said
    voice: str | None = None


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


@router.post("/key/fields", responses=_VAULT)
async def open_models_key_field(request: Request, session: Session) -> SecureField:
    """Open a secure field for OpenRouter's key, in place of the one there was. Test it once saved."""
    return SecureField.of(await open_key_field(session, _client(request)))


@router.post("/key/test", responses=_KEY)
async def test_models_key(request: Request, session: Session) -> Written[SecretView]:
    """Try the key and its credit, which costs nothing, then read the models: from then on, they are read daily."""
    client = _client(request)
    secret = await try_key(session, client)
    await check_credit(session, client, secret)
    await read_prices(session, client)
    await try_first(session, ROUTINE, datetime.now(UTC))
    return Written(change_set_id=None, value=secret)


@router.get("/roles")
async def get_roles(session: Session) -> ChoicesView:
    """The main and the cheap model, and the roles this release uses, each with its own model if it has one."""
    return await read_choices(session)


@router.patch("/roles", responses=_UNLISTED)
async def pick_models(session: Session, body: PickModels) -> Written[ChoicesView]:
    return Written.of(await execute(session, body, actor=Actor.YOU))


@router.put("/roles/{role}", responses=_UNLISTED)
async def set_role_model(session: Session, role: Role, body: RoleModel) -> Written[ChoicesView]:
    return Written.of(
        await execute(session, SetRoleModel(role=role, model=body.model, voice=body.voice), actor=Actor.YOU)
    )
