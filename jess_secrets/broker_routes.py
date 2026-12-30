"""
The broker's routes (tech §1.5): a request with a secret, answered whole or as it arrives, and what it is checked against.

The runs revoked, what you allowed, what of Drive Jess sees, and the Jess calendar.
"""

from fastapi import FastAPI, status

from jess_secrets.broker import Broker
from jess_secrets.streaming import StreamedAnswer
from shared.calendar_contract import UseCalendar
from shared.drive_contract import KeepDrive
from shared.effect_contract import Grant, TrustRules
from shared.forward_contract import ForwardRequest, ForwardResponse, RevokeRun
from shared.stream_contract import STREAM_PATH


def add_broker(app: FastAPI, broker: Broker) -> None:
    @app.post("/forward")
    async def forward(body: ForwardRequest) -> ForwardResponse:
        """The service's answer, whatever its status; a refusal has a code of its own."""
        return await broker.forward(body)

    @app.post(STREAM_PATH, response_model=None)
    async def stream(body: ForwardRequest) -> StreamedAnswer:
        """The same, as it arrives (`shared.stream_contract`). A refusal comes before anything is sent, as above."""
        return await broker.stream(body)

    @app.post("/runs/revoke", status_code=status.HTTP_204_NO_CONTENT)
    async def revoke(body: RevokeRun) -> None:
        """The run was stopped: whatever it still asks for with this token is refused."""
        await broker.revoke(body)

    @app.post("/grants", status_code=status.HTTP_204_NO_CONTENT)
    async def keep_grant(body: Grant) -> None:
        """You said yes to this exact action. The same grant again changes nothing, so one that was used stays used."""
        await broker.keep_grant(body)

    @app.put("/trust-rules", status_code=status.HTTP_204_NO_CONTENT)
    async def keep_rules(body: TrustRules) -> None:
        await broker.keep_rules(body)

    @app.put("/drive-choice", status_code=status.HTTP_204_NO_CONTENT)
    async def keep_drive(body: KeepDrive) -> None:
        await broker.keep_drive(body)

    @app.post("/jess-calendar", status_code=status.HTTP_204_NO_CONTENT)
    async def use_calendar(body: UseCalendar) -> None:
        """You said that this calendar is the Jess calendar. Refused when it isn't called so, nor marked, nor yours."""
        await broker.use_calendar(body)
