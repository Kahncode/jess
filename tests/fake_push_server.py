"""
The fake push service over HTTP, for the end-to-end tests' stack (tests/e2e/compose.yaml).

`python -m tests.fake_push_server [--host HOST] [--port PORT]`. It answers for the browsers' push services, as `secrets`
reaches them (`jess_secrets.elsewhere`). Under any other host is `/control`, where a test makes a device to subscribe
with, and reads what reached it, decrypted (docs/guides/frontend.md, End-to-end journeys).
"""

import argparse
from http import HTTPStatus
from typing import Any

import httpx2
import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel

from shared.push_contract import Subscription, push_address
from tests.fake_push import Device, FakePush


class NewDevice(BaseModel):
    # What it subscribes with, from `GET /api/push`
    key: str


class MadeDevice(BaseModel):
    id: str
    subscription: Subscription


def create_app() -> FastAPI:
    app = FastAPI(title="A fake push service", docs_url=None, redoc_url=None, openapi_url=None)
    fake = FakePush()

    def found(device_id: str) -> Device:
        if (device := fake.devices.get(f"/wpush/v2/{device_id}")) is None:
            raise HTTPException(HTTPStatus.NOT_FOUND)
        return device

    @app.middleware("http")
    async def _by_host(request: Request, call_next) -> Response:  # noqa: ANN001 - Starlette's own
        address = f"https://{request.url.hostname}{request.url.path}"
        if push_address(address) is None:
            return await call_next(request)
        asked = httpx2.Request(request.method, address, headers=request.headers.raw, content=await request.body())
        return Response(status_code=fake(asked).status_code)

    @app.get("/health")
    def health() -> str:
        return "ok"

    @app.post("/control/devices")
    async def subscribe(new: NewDevice) -> MadeDevice:
        device = fake.subscribe(new.key)
        return MadeDevice(id=device.path.rpartition("/")[2], subscription=device.subscription)

    @app.get("/control/devices/{device_id}/messages")
    async def messages(device_id: str) -> list[dict[str, Any]]:
        return found(device_id).messages

    @app.delete("/control/devices/{device_id}", status_code=HTTPStatus.NO_CONTENT)
    async def forget(device_id: str) -> None:
        """The browser unsubscribed: the service answers that it is gone."""
        fake.forget(found(device_id))

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Serve a fake push service, for the end-to-end tests.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8090)
    args = parser.parse_args()
    uvicorn.run(create_app(), host=args.host, port=args.port, log_level="warning")
