"""
The routes of the way out of the sandbox (tech §1.4): `jess`'s, and the proxy's under `/egress-proxy/`.

The proxy's answer with the keys' values, so they take the proxy's own credential and never `jess`'s, and the others never
the proxy's (`jess_secrets.callers`).
"""

from typing import Annotated

from fastapi import FastAPI, Header, Query, Request, Response, status
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from jess_secrets.callers import PROXY_PATH
from jess_secrets.egress.leases import EgressRuns
from jess_secrets.egress.reports import EgressReports
from jess_secrets.errors import EgressNotAllowedError, InvalidValueError, RunRevokedError
from shared.egress_contract import Egress, Reached, StartEgress, WidenEgress
from shared.forward_contract import RunLease

_MAX_REPORT_BYTES = 8 * 1024 * 1024


def add_egress(app: FastAPI, runs: EgressRuns, reports: EgressReports) -> None:
    @app.post("/egress", status_code=status.HTTP_201_CREATED)
    def start(body: StartEgress) -> Egress:
        """A run's way out, with a placeholder for each key. Its end is `/runs/revoke`, or its lease's."""
        return runs.start(body)

    @app.post("/egress/renew", status_code=status.HTTP_204_NO_CONTENT)
    def renew(body: RunLease) -> None:
        runs.renew(body)

    @app.post("/egress/widen", status_code=status.HTTP_204_NO_CONTENT)
    def widen(body: WidenEgress) -> None:
        runs.widen(body)

    @app.get("/egress/reached")
    def reached(after: Annotated[int, Query(ge=0)] = 0) -> list[Reached]:
        """What the runs reached since that one, in order, a page at most."""
        return reports.reached(after)

    @app.delete("/egress/reached", status_code=status.HTTP_204_NO_CONTENT)
    def forget(up_to: Annotated[int, Query(ge=1)]) -> None:
        """`jess` recorded them up to this one."""
        reports.forget(up_to)

    _add_proxy_routes(app, runs, reports)


def _add_proxy_routes(app: FastAPI, runs: EgressRuns, reports: EgressReports) -> None:
    @app.post(f"{PROXY_PATH}policy")
    def policy(x_iron_tenant_token: Annotated[str, Header()]) -> JSONResponse:
        """
        What this run may reach now. 403 is the only answer after which the proxy forgets what it was told before.

        Any other failure, a vault that can't be opened included, leaves it nothing to go on after a second.
        """
        try:
            return JSONResponse(runs.config(x_iron_tenant_token))
        except RunRevokedError, EgressNotAllowedError:
            return JSONResponse({"error": "refused"}, status_code=status.HTTP_403_FORBIDDEN)

    @app.post(f"{PROXY_PATH}reports")
    async def report(request: Request) -> Response:
        """What the runs reached, as OpenTelemetry's protocol sends it."""
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > _MAX_REPORT_BYTES:
                raise InvalidValueError
        await run_in_threadpool(reports.take, bytes(body))
        return Response(media_type="application/x-protobuf")
