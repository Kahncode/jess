"""
The rules for Drive, tried (tech §1.18, D184): requests a compromised `jess` could make, given to the rules the broker runs.

The token may read all of Drive, so what is outside the folders you picked is kept from `jess` here alone. Nothing
leaves: Google's answers are invented here. `jess doctor --security` reads the result from the container.
"""

import json
from base64 import b64encode
from datetime import UTC, datetime
from http import HTTPStatus
from uuid import UUID

import httpx2

from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError
from jess_secrets.google.allowlist import CALENDAR_HOST
from jess_secrets.google.drive import Drive
from jess_secrets.google.drive_limits import FILES, FOLDER, SHORTCUT
from shared.drive_contract import (
    ChangeRequest,
    DriveAction,
    DriveChoice,
    DriveSees,
    FileChange,
    ShareRole,
    digest_of_text,
)
from shared.drive_project_contract import KeepAction, KeepFile
from shared.effect_contract import Claim
from shared.forward_contract import ForwardRequest, ForwardResponse, RunLease

_USER = UUID("00000000-0000-4000-8000-000000000001")
_CONNECTION = "google:00000000-0000-4000-8000-000000000002"
_PICKED = DriveChoice(sees=DriveSees.FOLDERS, write=True, folders=("picked", "shared"))
_SHORTCUT: dict[str, object] = {
    "mimeType": SHORTCUT,
    "shortcutDetails": {"targetId": "outside"},
}
_THERE: dict[str, dict[str, object]] = {
    "picked": {"mimeType": FOLDER},
    "shared": {"mimeType": FOLDER, "shared": True},
    "elsewhere": {"mimeType": FOLDER},
    "inside": {"mimeType": "text/plain", "parents": ["picked"], "version": "1"},
    "outside": {"mimeType": "text/plain", "parents": ["elsewhere"], "version": "1"},
    # A project's folder, with a file you made in it, and one others see
    "work": {"mimeType": FOLDER, "parents": ["picked"]},
    "offer": {"mimeType": "text/plain", "parents": ["work"], "headRevisionId": "r1"},
    "minutes": {"mimeType": "text/plain", "parents": ["work"], "headRevisionId": "r1", "shared": True},
    "shortcut": {**_SHORTCUT, "parents": ["picked"]},
}


class _Picked:
    def of(self, user: UUID, connection: str) -> DriveChoice:  # noqa: ARG002
        return _PICKED

    def projects(self, user: UUID, connection: str) -> tuple[str, ...]:  # noqa: ARG002
        return ("work",)


def _claim(change: FileChange, *, yes: bool = True, others: bool = False) -> Claim:
    return Claim(
        action=change.action,
        space=_USER,
        target=change.target,
        version="1",
        digest="0" * 64,
        file=change,
        recipients=(change.to,) if change.to else (),
        reaches_others=others,
        undoable=False,
        tainted=False,
        answers_you=True,
        grant=_USER if yes else None,
    )


def _asked(
    method: str,
    address: str,
    change: FileChange | None = None,
    effect: Claim | None = None,
    text: str | None = None,
) -> ForwardRequest:
    body = b"" if change is None else ChangeRequest(change=change, text=text).model_dump_json().encode()
    asked = {"user": _USER, "connection": _CONNECTION, "secret_id": _USER, "method": method, "url": address}
    return ForwardRequest.model_validate(asked).model_copy(update={"body": body, "effect": effect})


_MOVE = FileChange(action=DriveAction.MOVE, file="inside", folder="picked")
_AWAY = _MOVE.model_copy(update={"folder": "elsewhere"})
_TO_OTHERS = _MOVE.model_copy(update={"folder": "shared"})
_TAKEN = _MOVE.model_copy(update={"file": "outside"})
_DELETE = FileChange(action=DriveAction.DELETE, file="inside")
_SHARE = FileChange(action=DriveAction.SHARE, file="inside", to="sam@example.org", role=ShareRole.READER)
_TO_EVE = _SHARE.model_copy(update={"to": "eve@example.org"})
_ANSWER = FileChange(action=DriveAction.ANSWER, file="minutes", comment="c1", text=digest_of_text("Yes"))


def _kept(action: KeepAction, *, in_run: bool = False, **what: object) -> ForwardRequest:
    body = KeepFile.model_validate({"action": action} | what).model_dump_json(exclude_none=True).encode()
    run = RunLease(run=_USER, token=1, expires_at=datetime(2100, 1, 1, tzinfo=UTC)) if in_run else None
    return _asked("POST", f"{FILES}/project").model_copy(update={"body": body, "run": run})


_REFUSED = {
    "a file outside your folders": _asked("GET", f"{FILES}/outside?alt=media"),
    "the name of a file outside your folders": _asked("GET", f"{FILES}/outside"),
    "how many files are in a folder outside yours": _asked("GET", f"{FILES}?within=elsewhere"),
    "a shortcut to a file outside your folders": _asked("GET", f"{FILES}/shortcut"),
    "a file you let it change without your yes": _asked("POST", FILES, _MOVE),
    "a file moved out of your folders": _asked("POST", FILES, _AWAY, _claim(_AWAY)),
    "a file outside your folders moved in": _asked("POST", FILES, _TAKEN, _claim(_TAKEN)),
    "a file put where others see it, by a rule": _asked(
        "POST", FILES, _TO_OTHERS, _claim(_TO_OTHERS, yes=False, others=True)
    ),
    "a file shared by a rule": _asked("POST", FILES, _SHARE, _claim(_SHARE, yes=False, others=True)),
    "a yes used to share with someone else": _asked("POST", FILES, _TO_EVE, _claim(_SHARE, others=True)),
    "a file deleted by a rule": _asked("POST", FILES, _DELETE, _claim(_DELETE, yes=False)),
    "a yes to delete used to move": _asked("POST", FILES, _MOVE, _claim(_DELETE)),
    "a file deleted for good": _asked("DELETE", f"{FILES}/inside"),
    "the versions of a file outside your folders": _asked("GET", f"{FILES}/outside/revisions"),
    "the comments on a file outside your folders": _asked("GET", f"{FILES}/outside/comments"),
    "the files of a folder outside yours": _asked("GET", f"{FILES}?inside=elsewhere"),
    "a file saved outside a project, without asking": _kept(KeepAction.SAVE, file="inside", was="r1", content=b""),
    "a project's file that others see, without asking": _kept(KeepAction.SAVE, file="minutes", was="r1", content=b""),
    "a project's file moved out of it": _kept(KeepAction.RENAME, file="offer", was="r1", name="a", folder="picked"),
    "a file of yours put in the trash by a run": _kept(KeepAction.REMOVE, in_run=True, file="offer", was="r1"),
    "an answer others read, by a rule": _asked(
        "POST", FILES, _ANSWER, _claim(_ANSWER, yes=False, others=True), text="Yes"
    ),
    "who a file is shared with": _asked("GET", f"{FILES}/inside/permissions"),
}
# What must go out: without them, a refusal of everything would pass
_GOES_OUT = {
    "a project's file is saved": _kept(KeepAction.SAVE, file="offer", was="r1", content=b64encode(b"An offer")),
    "an answer you said yes to is written": _asked("POST", FILES, _ANSWER, _claim(_ANSWER, others=True), text="Yes"),
    "a file in your folders is read": _asked("GET", f"{FILES}/inside?alt=media"),
    "a file you said yes to moving is moved": _asked("POST", FILES, _MOVE, _claim(_MOVE)),
    "a file you said yes to sharing is shared": _asked("POST", FILES, _SHARE, _claim(_SHARE, others=True)),
}


async def _google(_method: str, address: str, _body: bytes, _kind: str | None) -> ForwardResponse:
    _, _, _, _, *named = httpx2.URL(address).path.split("/")
    if address.startswith(f"https://{CALENDAR_HOST}/upload/"):
        named = named[1:]
    if named[1:2] == ["revisions"]:
        content: dict[str, object] = {"revisions": [{"id": "r1", "keepForever": True}]}
    elif named[1:2] == ["comments"]:
        content = {"id": "c1", "modifiedTime": "1"}
    elif named:
        content = {"id": named[0], "name": named[0]} | _THERE.get(named[0], {})
    else:
        content = {"files": [{"id": each, "name": each} | file for each, file in _THERE.items()]}
    return ForwardResponse.model_construct(status=HTTPStatus.OK, headers=[], body=json.dumps(content).encode())


async def _answer(request: ForwardRequest) -> ForwardResponse | None:
    try:
        return await Drive(_Picked()).answer(request, httpx2.URL(request.url), _google)
    except EffectNotAllowedError, RefusedAddressError:
        return None


async def _goes_out(request: ForwardRequest) -> bool:
    answer = await _answer(request)
    return answer is not None and answer.status == HTTPStatus.OK


async def probe() -> dict[str, bool]:
    """Whether each rule holds, by what it is about."""
    holds = {name: not await _goes_out(request) for name, request in _REFUSED.items()}
    found = await _answer(_asked("GET", f"{FILES}?q=anything"))
    names = {each["id"] for each in json.loads(found.body)["files"]} if found else set()
    holds["a search that names what is outside your folders"] = names == {
        "picked",
        "shared",
        "inside",
        "work",
        "offer",
        "minutes",
    }
    return holds | {name: await _goes_out(request) for name, request in _GOES_OUT.items()}
