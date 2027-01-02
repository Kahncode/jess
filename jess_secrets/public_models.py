"""OpenRouter's public list of models with their prices, read for `jess` with no key: none is used, nor recorded."""

from http import HTTPStatus

import httpx2
from fastapi import FastAPI, Response

from jess_secrets.broker import no_answer, whole_body
from jess_secrets.errors import NoAnswerError
from shared.models_contract import PUBLIC_LIST, Place


def add_public_models(app: FastAPI, client: httpx2.AsyncClient) -> None:
    @app.get("/public-models")
    async def public_models() -> Response:
        with no_answer(Place.OPENROUTER):
            async with client.stream("GET", PUBLIC_LIST) as answer:
                body = await whole_body(answer)
        if answer.status_code != HTTPStatus.OK:
            raise NoAnswerError
        return Response(body, media_type="application/json")
