"""
The admin API's routes for updates that ask first (tech §1.10), behind the same updater token as the pause.

- `GET /admin/updates/mode`: `auto` (the default) or `ask`.
- `POST /admin/updates/offers`: a version whose image's signature the updater checked, by its exact image. It is
  recorded once and asked about on the update card.
- `GET /admin/updates/offers/{version}?image=…`: the answer to that offer: `install`, `skip`, or none yet.
- `POST /admin/updates/results`: what an update did, recorded once by its id: a line in Activity and the history.

- `POST /admin/going-back/results`: what going back to a time did (tech §2.8), recorded in the same way.
- `POST /admin/restore-tests/results`: what the monthly restore test found (tech §2.8), too.
- `POST /admin/self-check/results`: the security self-check's failures, none when it passes (tech §1.18), at each run.

They act for the instance's one user, as no sign-in session can here: the token is what gives it. Before that user
exists, the mode is the default and the others answer 409.
"""

from collections.abc import AsyncIterator
from http import HTTPStatus
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands import Actor, execute
from jess.commands.backups.going_back import ReportedGoBack, record_going_back
from jess.commands.backups.restore_test import ReportedRestoreTest, record_restore_test
from jess.commands.settings import UpdateMode, read_settings
from jess.commands.updates.offers import Image, OfferUpdate, OfferView, UpdateAnswer, Version, read_answer
from jess.commands.updates.results import ReportedResult, record_result
from jess.commands.updates.self_check import ReportedSelfCheck, record_self_check
from jess.db.database import Database
from jess.db.user import act_for_instance_user

router = APIRouter(prefix="/admin/updates", tags=["admin"])
going_back_router = APIRouter(prefix="/admin/going-back", tags=["admin"])
restore_tests_router = APIRouter(prefix="/admin/restore-tests", tags=["admin"])
self_check_router = APIRouter(prefix="/admin/self-check", tags=["admin"])
_NO_USER: dict[int | str, dict[str, Any]] = {HTTPStatus.CONFLICT: {"description": "Jess has no user yet"}}


async def _user_transaction(request: Request) -> AsyncIterator[AsyncSession]:
    database: Database = request.app.state.database
    # Under the pause like any other transaction: during an update, Jess's own state is all the updater changes
    async with database.transaction() as session:
        yield session


UserSession = Annotated[AsyncSession, Depends(_user_transaction, scope="function")]


async def _require_user(session: AsyncSession) -> None:
    if await act_for_instance_user(session) is None:
        raise HTTPException(HTTPStatus.CONFLICT, "Jess has no user yet")


class ModeView(BaseModel):
    mode: UpdateMode


class AnswerView(BaseModel):
    version: str
    image: str
    # None: no answer yet, the version waits
    answer: UpdateAnswer | None


class Recorded(BaseModel):
    # False when it was recorded already, or changes nothing
    recorded: bool


@router.get("/mode")
async def update_mode(session: UserSession) -> ModeView:
    await act_for_instance_user(session)
    return ModeView(mode=(await read_settings(session)).update_mode)


@router.post("/offers", responses=_NO_USER)
async def offer(session: UserSession, body: OfferUpdate) -> OfferView:
    await _require_user(session)
    return (await execute(session, body, actor=Actor.SYSTEM)).value


@router.get("/offers/{version}", responses={**_NO_USER, HTTPStatus.NOT_FOUND: {"description": "Never offered"}})
async def answer(session: UserSession, version: Version, image: Annotated[Image, Query()]) -> AnswerView:
    await _require_user(session)
    return AnswerView(version=version, image=image, answer=await read_answer(session, version, image))


@router.post("/results", responses=_NO_USER)
async def result(session: UserSession, body: ReportedResult) -> Recorded:
    await _require_user(session)
    return Recorded(recorded=await record_result(session, body))


@going_back_router.post("/results", responses=_NO_USER)
async def going_back_result(session: UserSession, body: ReportedGoBack) -> Recorded:
    await _require_user(session)
    return Recorded(recorded=await record_going_back(session, body))


@restore_tests_router.post("/results", responses=_NO_USER)
async def restore_test_result(session: UserSession, body: ReportedRestoreTest) -> Recorded:
    await _require_user(session)
    return Recorded(recorded=await record_restore_test(session, body))


@self_check_router.post("/results", responses=_NO_USER)
async def self_check_result(session: UserSession, body: ReportedSelfCheck) -> Recorded:
    await _require_user(session)
    return Recorded(recorded=await record_self_check(session, body))
