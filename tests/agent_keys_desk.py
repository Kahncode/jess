"""An agent of yours with its key: a client of the API that has no session, and one that speaks MCP."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from mcp_types import CallToolResult

from tests.conftest import ADDRESS, write_headers


async def make_key(api: AsyncClient, *space_ids: UUID, **given: Any) -> dict[str, Any]:  # noqa: ANN401
    """The key as it is shown once: `key`, `secret` and the addresses."""
    body = {"name": "Claude Code", "space_ids": [str(each) for each in space_ids]} | given
    made = await api.post("/api/agents", json=body, headers=write_headers())
    assert made.status_code == 200, made.text
    return made.json()["value"]


def as_agent(app: FastAPI, secret: str) -> AsyncClient:
    transport = ASGITransport(app=app)
    return AsyncClient(transport=transport, base_url=ADDRESS, headers={"Authorization": f"Bearer {secret}"})


def once() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


@asynccontextmanager
async def by_mcp(app: FastAPI, secret: str) -> AsyncIterator[ClientSession]:
    async with (
        as_agent(app, secret) as http,
        streamable_http_client(f"{ADDRESS}/mcp", http_client=http) as (read, write, *_),
        ClientSession(read, write) as client,
    ):
        await client.initialize()
        yield client


def said(result: CallToolResult) -> str:
    """The text of an answer, or of a refusal."""
    return "".join(getattr(each, "text", "") for each in result.content)
