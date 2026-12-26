"""
What the `brain` container may ask of `jess`, and nothing else (tech §6.2, D137): its model's name, and its calls.

`secrets` sends them with the key, and the ledger records them. It is its own app on its own port (`brain.relay_port`),
served beside the API on the `brain` network's address alone. Every request needs the token Jess and `brain` share. A request holds the text of your pages: its body is never logged.

- `GET /model`: the model, None for a search by words alone, and whether a call would be made now.
- `POST /v1/embeddings`: OpenAI's own form, which GBrain speaks. Refused at a limit: the search goes on by words.
"""

import contextlib
from collections.abc import AsyncIterator
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, Request
from pydantic import BaseModel, Field

from jess.ai.embeddings import BrainModel, Embedded, EmbeddingCalls, NoEmbeddingModelError, brain_model
from jess.api.beside import require_token, serve_beside, token_digest
from jess.api.errors import command_refused
from jess.commands import CommandError
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database
from jess.db.user import act_for_instance_user
from jess.settings import JessSettings
from shared.core.catch_exception_middleware import CatchExceptionMiddleware
from shared.core.logging import RequestIDLoggerMiddleware
from shared.core.request_context import RequestContextMiddleware

router = APIRouter()
_Text = Annotated[str, Field(max_length=200_000)]


class EmbeddingsRequest(BaseModel):
    model: str
    input: _Text | Annotated[list[_Text], Field(min_length=1, max_length=512)]


class EmbeddingsAnswer(BaseModel):
    object: Literal["list"] = "list"
    model: str
    data: list[Embedded]


@router.get("/model")
async def model(request: Request) -> BrainModel:
    async with request.app.state.database.transaction() as session:
        if await act_for_instance_user(session) is None:
            return BrainModel(model=None, ready=False)
        return await brain_model(session)


@router.post("/v1/embeddings")
async def embeddings(request: Request, body: EmbeddingsRequest) -> EmbeddingsAnswer:
    async with request.app.state.database.transaction() as session:
        user_id = await act_for_instance_user(session)
    if user_id is None:
        raise NoEmbeddingModelError
    texts = [body.input] if isinstance(body.input, str) else body.input
    return EmbeddingsAnswer(model=body.model, data=await request.app.state.calls.embed(user_id, body.model, texts))


def create_relay_app(settings: JessSettings, database: Database, secrets: SecretsClient) -> FastAPI:
    digest = token_digest(settings.brain.token_file, of="The brain's")
    app = FastAPI(
        title=f"{settings.app_name} for the brain",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        dependencies=[Depends(require_token(digest))],
    )
    app.state.database, app.state.calls = database, EmbeddingCalls(database, secrets)
    app.add_middleware(CatchExceptionMiddleware, show_errors=settings.is_dev_environment())
    app.add_middleware(RequestIDLoggerMiddleware, log_full=False)
    app.add_middleware(RequestContextMiddleware)
    app.add_exception_handler(CommandError, command_refused)
    app.include_router(router)
    return app


@contextlib.asynccontextmanager
async def serve_brain_relay(
    settings: JessSettings, database: Database, secrets: SecretsClient
) -> AsyncIterator[tuple[str, int] | None]:
    """Serve it until the block ends. Without a `brain` container, as in development, there is nothing to serve."""
    if settings.brain.token_file is None:
        yield None
        return
    app, brain = create_relay_app(settings, database, secrets), settings.brain
    async with serve_beside(app, brain.relay_host, brain.relay_port, name="The brain's relay") as address:
        yield address
