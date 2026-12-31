"""The command that keeps the fix of a script that broke (D171): whatever the run that wrote it says, it widens nothing."""

from collections.abc import Sequence
from typing import Any, Self, override

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Done
from jess.commands.library.changing import KeepFiles
from jess.commands.library.recorded import settle
from jess.commands.refused import CommandError
from jess.library.mended import widened


class WidensError(CommandError):
    """It would give a script a tool, a host or a key that it didn't have."""

    status = 403
    code = "widens"

    def __init__(self, more: Sequence[str]) -> None:
        super().__init__(f"A fix gives a script nothing more to reach: {', '.join(more)}")
        self.more = list(more)

    @override
    def details(self) -> dict[str, Any]:
        return {"more": self.more}


class MendFiles(KeepFiles):
    command = "library.mend"

    @override
    async def apply(self, session: AsyncSession) -> Done[list[str]]:
        library = await settle(session)
        files = {path: None if text is None else text.encode() for path, text in self.files.items()}
        if more := widened(library.in_use, library.with_files(files)):
            raise WidensError(more)
        return await super().apply(session)

    @classmethod
    @override
    async def example(cls, session: AsyncSession) -> Self:
        return await super().example(session)
