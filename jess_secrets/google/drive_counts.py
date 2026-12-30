"""How many files are in a folder you picked, for its line in Settings: a number, and never which files."""

from http import HTTPStatus

import httpx2
from pydantic import BaseModel, Field, ValidationError

from jess_secrets.errors import NoAnswerError
from jess_secrets.google.drive_limits import FILES, FOLDER, SHORTCUT, Ask
from shared.drive_contract import FolderCount
from shared.forward_contract import ForwardResponse

# Google's most for a page, and how many folders one request names
_PAGE, _FOLDERS = 1000, 40
# Requests for one folder: past them, there are more files than were counted
_MOST_ASKS = 5


class _Child(BaseModel):
    id: str
    kind: str = Field(default="", alias="mimeType")


class _Page(BaseModel):
    files: list[_Child] = []
    following: str | None = Field(default=None, alias="nextPageToken")


async def counted(folder: str, ask: Ask) -> ForwardResponse:
    """Every file under it, however deep. A shortcut isn't one: it may lead outside. Google's own answer if it fails."""
    here, left = [folder], list[str]()
    seen, files = {folder}, set[str]()
    page: str | None = None
    for _ in range(_MOST_ASKS):
        answer = await ask(_children_of(here, page))
        if answer.status != HTTPStatus.OK:
            return answer
        found = _page_in(answer)
        files |= {each.id for each in found.files if each.kind not in {FOLDER, SHORTCUT}}
        below = dict.fromkeys(each.id for each in found.files if each.kind == FOLDER and each.id not in seen)
        seen.update(below)
        left.extend(below)
        page = found.following
        if page is None:
            here, left = left[:_FOLDERS], left[_FOLDERS:]
        if not here:
            break
    count = FolderCount(files=len(files), more=bool(here))
    return ForwardResponse.model_construct(status=HTTPStatus.OK, headers=[], body=count.model_dump_json().encode())


def _page_in(answer: ForwardResponse) -> _Page:
    try:
        return _Page.model_validate_json(answer.body)
    except ValidationError:
        # Without its cause, which quotes ids
        raise NoAnswerError from None


def _children_of(folders: list[str], page: str | None) -> str:
    inside = " or ".join(f"'{each}' in parents" for each in folders)
    asked = {
        "q": f"trashed = false and ({inside})",
        "fields": "nextPageToken,files(id,mimeType)",
        "pageSize": str(_PAGE),
        "supportsAllDrives": "true",
        "includeItemsFromAllDrives": "true",
    }
    return str(httpx2.URL(FILES, params=asked | ({"pageToken": page} if page else {})))
