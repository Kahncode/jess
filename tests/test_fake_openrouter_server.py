"""`secrets` reaches the served fake OpenRouter in the end-to-end tests' stack, and it says only what a test gave it."""

import asyncio
from pathlib import Path
from uuid import UUID

import httpx2
from pydantic import HttpUrl, SecretStr

from jess_secrets.api import create_app
from jess_secrets.crypto import new_key
from jess_secrets.settings import OpenRouterSettings
from jess_secrets.vault import Vault
from shared.forward_contract import ForwardRequest
from tests.fake_openrouter import KEY, LARGE
from tests.fake_openrouter_server import create_app as create_fake
from tests.model_desk import served_app
from tests.secrets_service import TOKEN, details
from tests.serving import served

USER = UUID("01900000-0000-7000-8000-000000000001")


async def test_a_held_reply_streams_through_secrets_and_a_call_nothing_was_said_for_is_refused(tmp_path: Path) -> None:
    vault = Vault.open(tmp_path / "vault é.db", new_key())
    secret_id = vault.store(user=USER, details=details(), value=KEY)
    url = "https://openrouter.ai/api/v1/chat/completions"
    lease = {"run": USER, "token": 1, "expires_at": "2999-01-01T00:00:00Z"}
    asked = {
        "user": USER,
        "connection": "openrouter",
        "secret_id": secret_id,
        "run": lease,
        "method": "POST",
        "url": url,
    }
    request = ForwardRequest.model_validate(asked)
    with served(create_fake()) as address:
        openrouter = OpenRouterSettings(address=HttpUrl(address))
        app = create_app(vault, SecretStr(TOKEN), tmp_path, openrouter=openrouter)
        async with (
            asyncio.timeout(10),
            served_app(app, tmp_path) as secrets,
            httpx2.AsyncClient(base_url=address) as control,
        ):
            replies = [{"says": "Good morning", "held": True}]
            (await control.post("/control/replies", json=replies)).raise_for_status()
            held = await secrets.stream(request)
            chunks = held.chunks()
            first = await anext(chunks)
            (await control.post("/control/release")).raise_for_status()
            rest = b"".join([each async for each in chunks])
            await held.aclose()
            unsaid = await secrets.stream(request)
            await unsaid.aclose()
            read = {"method": "GET", "url": "https://openrouter.ai/api/v1/models"}
            models = await secrets.forward(request.model_copy(update=read))

    assert (models.status, LARGE in str(models)) == (200, True)
    assert (b"Good m" in first, b"orning" in rest, held.head.status, unsaid.head.status) == (True, True, 200, 501)
