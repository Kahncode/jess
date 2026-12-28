"""The library's files in `skills/` of the data repository, read and written as the brain's are, never through a link."""

from collections.abc import Callable

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.files import FILES_FAILED, BrainFiles, BrainUnavailableError
from jess.commands.refused import CommandError
from jess.data_repo import Area, DataRepo
from jess.db.database import data_root, in_thread_to_its_end
from jess.library.tree import is_library_file


class LibraryUnavailableError(CommandError):
    """The library can't be read or written as it is: nothing changed."""

    status = 503
    code = "library_unavailable"


class LibraryFiles(BrainFiles):
    def checked(self, path: str) -> str:
        if not is_library_file(path):
            msg = f"{path} is no file of the library"
            raise LibraryUnavailableError(msg)
        return path

    def is_one(self, path: str) -> bool:
        return is_library_file(path)


def library_files(session: AsyncSession) -> LibraryFiles:
    if (root := data_root(session)) is None:
        msg = "There is no data folder to keep the library in"
        raise LibraryUnavailableError(msg)
    return LibraryFiles(DataRepo(root), Area.SCRIPT)


async def in_files[T](work: Callable[[], T]) -> T:
    """Read or write the files, in a thread, to its end. What stops it is said, and refuses the command."""
    try:
        return await in_thread_to_its_end(work)
    except (*FILES_FAILED, BrainUnavailableError) as error:
        msg = f"The library's files can't be read or written: {error}"
        raise LibraryUnavailableError(msg) from error
