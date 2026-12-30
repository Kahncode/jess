"""
The tools on the draft of the user's theme (features §23, tech §1.19): what it holds, and its CSS files written.

They reach `data/theme/draft/` alone. Only the user previews and keeps it, so nothing live ever changes here. Each write
is a commit, and so is what the draft held before it: a draft of the user's own is never lost.
"""

import asyncio
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from jess.data_repo import Area, DataRepo
from jess.db.database import data_root
from jess.db.fencing import check_fence
from jess.outside.sources import Whose, declare
from jess.theme import CHANGING, ENTRY, ThemeFolder
from jess.tools.asking import NoArguments
from jess.tools.registry import CHAT_ONLY, Call, Result, tool

_TEXT = (".css", ".json", ".svg")
_READ_AT_MOST = 100_000


class ThemeText(BaseModel):
    name: str
    text: str


class ThemeDraft(BaseModel):
    # Its CSS, `theme.json` and drawings
    texts: list[ThemeText]
    # Its fonts and images, by name, and what is too long to show
    others: list[str]


class WriteTheme(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # One plain name: theme.css, which every theme starts from, another .css, theme.json or an .svg
    name: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,94}\.(css|json|svg)$")] = ENTRY
    # The whole file from now on. Null: it goes
    text: Annotated[str, StringConstraints(max_length=200_000)] | None = Field(...)


class ThemeWritten(BaseModel):
    files: list[str]
    # What is left to do is the user's
    next: str = "Nothing live changed. The user previews it, then keeps it, in Settings, Theme"


# A theme may come from anyone: the user only uploaded it
declare(ThemeText, Whose.OUTSIDE, "name")
declare(ThemeDraft, Whose.OUTSIDE, "others")
declare(ThemeWritten, Whose.YOURS)


async def _folder(call: Call) -> ThemeFolder:
    async with call.transaction() as session:
        return ThemeFolder.under(data_root(session))


@tool(
    "theme_read",
    "Read the draft of the user's theme, their own look for you: its files, as they are now. Read the skill `theme` and"
    " this before you change it.",
    NoArguments,
    given_to=CHAT_ONLY,
    answers=ThemeDraft,
)
async def read(call: Call, _: NoArguments) -> Result:
    folder = await _folder(call)

    def held() -> ThemeDraft:
        texts, others = list[ThemeText](), list[str]()
        for file in folder.files("draft"):
            if file.name.endswith(_TEXT) and file.size <= _READ_AT_MOST:
                text = folder.path("draft", file.name).read_text(encoding="utf-8")
                texts.append(ThemeText(name=file.name, text=text))
            else:
                others.append(file.name)
        return ThemeDraft(texts=texts, others=others)

    async with CHANGING:
        draft = await asyncio.to_thread(held)
    return Result(f"Read {len(draft.texts) + len(draft.others)} files", draft)


@tool(
    "theme_write",
    "Write a file of the draft of the user's theme, whole, or remove it, only when they ask for another look, name or"
    " logo. It changes the draft alone: the user previews it and keeps it in Settings, Theme.",
    WriteTheme,
    given_to=CHAT_ONLY,
    answers=ThemeWritten,
)
async def write(call: Call, wanted: WriteTheme) -> Result:
    folder = await _folder(call)
    repo = DataRepo(folder.root.parent)

    def change() -> list[str]:
        if folder.files("draft"):
            repo.commit(Area.THEME, "save the draft", within=("draft",))
        if wanted.text is None:
            folder.remove(wanted.name)
        else:
            folder.add(wanted.name, wanted.text.encode())
        repo.commit(Area.THEME, f"change {wanted.name} in the draft", within=("draft",))
        return [each.name for each in folder.files("draft")]

    async with CHANGING, call.transaction() as session:
        # Nothing is written once the run was stopped
        await check_fence(session)
        files = await asyncio.to_thread(change)
    return Result(f"Changed {wanted.name} in the draft of your theme", ThemeWritten(files=files))
