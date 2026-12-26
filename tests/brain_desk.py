"""The brain's tests: a data folder with a page in it, and what they read and write there."""

import subprocess
from pathlib import Path
from typing import Any

from httpx2 import AsyncClient

from jess.commands.brain.files import BrainFiles
from jess.data_repo import Area, DataRepo
from tests.conftest import write_headers

CONTOSO = "companies/Contoso.md"
TEXT = """---
type: company
---
A client.

## Facts
- Pays late (worked out, 4 invoices, 2026-12-01)
- Moves in March (claimed by an email, 2026-12-10)
"""


def data_folder(tmp_path: Path) -> Path:
    folder = tmp_path / "srv jess é" / "data"
    folder.mkdir(parents=True)
    DataRepo(folder).create()
    return folder


def contoso_page(data: Path, content: bytes = TEXT.encode()) -> Path:
    """A page Jess wrote, committed."""
    path = data / "brain" / CONTOSO
    path.parent.mkdir()
    path.write_bytes(content)
    DataRepo(data).commit(Area.BRAIN, "as it was")
    return path


def text_of(path: Path) -> str:
    return path.read_bytes().decode()


def edit(path: Path, text: str) -> None:
    path.write_bytes(text.encode())


def log(data: Path) -> list[str]:
    command = ["git", "-C", str(data), "log", "--format=%s"]
    return subprocess.run(command, check=True, capture_output=True, encoding="utf-8").stdout.splitlines()  # noqa: S603


def files(data: Path) -> dict[str, bytes]:
    return BrainFiles(DataRepo(data)).pages()


def ok(answer: Any) -> Any:  # noqa: ANN401
    assert answer.status_code == 200, answer.text
    return answer.json()


async def write(api: AsyncClient, method: str, route: str, **body: Any) -> Any:  # noqa: ANN401
    return await api.request(method, f"/api/brain{route}", json=body, headers=write_headers())
