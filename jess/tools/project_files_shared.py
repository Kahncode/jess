"""
A project's files where others are (features §15): the comments on them, and a save that others would see.

An answer to a comment and such a save are effects, asked with a card where the trust ladder says so.

The comments come with the file, in `project_files_read` and `project_files_take`.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.drive_card import ask_for_permission
from jess.commands.drive.answering import MOST_ANSWER, AnswerComment
from jess.commands.drive.filing import ChangeFile, CreateFile
from jess.commands.drive.finding import find_file
from jess.commands.drive.views import FileRef
from jess.commands.effects.requesting import RequestEffect
from jess.commands.layer import CommandError, NotFoundError
from jess.commands.project_files.at_work import AtWork, file_at_work, look_again
from jess.commands.project_files.places import AsksFirstError, Made, NotAllowedInDriveError, OldVersionError
from jess.commands.project_files.rows import rows_of
from jess.commands.workspaces.kept import is_tainted
from jess.outside.sources import Whose, declare
from jess.providers.project_files import FileComment
from jess.tools.drive_changes import in_account, in_folder, of_file
from jess.tools.effects import EffectResult, run_effect
from jess.tools.files import NotTextError
from jess.tools.registry import NOT_SUB_RUNS, Call, Result, tool
from shared.drive_contract import FileKind

_MOST_THREADS = 30


class CommentAnswered(BaseModel):
    by: str
    # By the user's account, which you write with too
    by_user: bool
    at: datetime
    text: str
    untrusted: bool = True


class CommentOnFile(BaseModel):
    """A thread, still open. Whoever sees the file may have written in it."""

    comment_id: str
    by: str
    by_user: bool
    at: datetime
    text: str
    # The passage it is about
    about: str | None
    answers: list[CommentAnswered]
    untrusted: bool = True

    @classmethod
    def of(cls, each: FileComment) -> Self:
        answers = [CommentAnswered(by=said.by, by_user=said.yours, at=said.at, text=said.text) for said in each.answers]
        said = {"by": each.by, "at": each.at, "text": each.text, "about": each.about, "answers": answers}
        return cls.model_validate({"comment_id": each.external_id, "by_user": each.yours, **said})


class WithFile(BaseModel):
    """What stands beside a file of a project, when it is in Drive."""

    # The file itself there
    drive_file: FileRef | None
    # Those not settled. To answer one: project_files_answer
    comments: list[CommentOnFile]
    # How many more there are
    more_comments: int
    # What the user changed since your last version, as a diff. Null: nothing
    changes: str | None


class AnswerWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file_id: UUID
    # As the file was read with
    comment_id: str
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MOST_ANSWER)]


declare(CommentAnswered, Whose.ROW)
declare(CommentOnFile, Whose.ROW, "comment_id")


class TakesAYesError(CommandError):
    code = AsksFirstError.code

    def __init__(self, error: AsksFirstError) -> None:
        by_effect = error.file_id is not None or error.folder_id is not None
        then = "Use project_files_save_asking" if by_effect else "Give the user what to change there"
        super().__init__(f"Others see this in Drive, or it is a Google document. {then}")


class NotReadError(CommandError):
    """As `OldVersionError`, without the version the file has now: the run would save over what it never read."""

    code = OldVersionError.code

    def __init__(self) -> None:
        super().__init__(str(OldVersionError(None)))


class NoSuchCommentError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such comment on this file: read the file again")


def beside(work: AtWork) -> WithFile:
    if work.outside is None:
        return WithFile(drive_file=None, comments=[], more_comments=0, changes=None)
    there = [CommentOnFile.of(each) for each in work.outside.comments if not each.resolved]
    return WithFile(
        drive_file=FileRef(connection_id=work.outside.connection_id, file_id=work.outside.file_id),
        comments=there[:_MOST_THREADS],
        more_comments=max(len(there) - _MOST_THREADS, 0),
        changes=work.changes,
    )


@asynccontextmanager
async def asking_for_permission(call: Call) -> AsyncIterator[None]:
    """A permission that is missing is refused, and asked for with a card."""
    try:
        yield
    except NotAllowedInDriveError as error:
        async with call.held.record.transaction() as session:
            await ask_for_permission(session, error.connection_id, error.account, error.permission, error.needs)
        raise


async def made_by_run(session: AsyncSession, call: Call, *, outside: bool) -> Made:
    """A version that the run makes. `outside`: someone else's words are in it."""
    return Made("jess", untrusted=outside or await is_tainted(session, call.held))


async def save_asking(  # noqa: PLR0913, PLR0917 - what a save is made of
    call: Call, error: AsksFirstError, project_id: UUID, path: str, was: str | None, content: bytes, made: Made
) -> Result:
    """As an effect, what `SaveProjectFile` can't save by itself."""
    try:
        text = content.decode()
    except UnicodeDecodeError:
        raise NotTextError from None
    if error.file_id is not None:
        ref = FileRef(connection_id=error.connection_id, file_id=error.file_id)
        about, (_, file) = await of_file(call, ref), await find_file(call.held, ref)
        # Compared once Drive's own version is known, so an edit from here on is one the effect sees
        async with call.held.record.transaction() as session:
            await look_again(session, project_id)
            if was not in {each.version for each in await rows_of(session, project_id) if each.path == path}:
                raise NotReadError
        return await run_effect(call, ChangeFile(**about, text=text, from_version=file.version, made=made))
    if error.folder_id is None:
        raise error
    ref = FileRef(connection_id=error.connection_id, file_id=error.folder_id)
    where = await in_account(call, ref.connection_id) | await in_folder(call, ref)
    return await run_effect(
        call, CreateFile(**where, name=path.rpartition("/")[2], text=text, kind=FileKind.TEXT, made=made)
    )


@tool(
    "project_files_answer",
    "Answer a comment on a file of the project, in its thread in Drive, where everyone who sees the file reads it. Say"
    " what you changed, or ask what you need to know. Done at once, or asked with a card when others see it.",
    AnswerWanted,
    answers=EffectResult,
    given_to=NOT_SUB_RUNS,
    commands=(RequestEffect,),
)
async def answer(call: Call, wanted: AnswerWanted) -> Result:
    async with asking_for_permission(call), call.held.record.transaction() as session:
        work = await file_at_work(session, call.held, wanted.file_id)
    outside = work.outside
    if outside is None or wanted.comment_id not in {each.external_id for each in outside.comments}:
        raise NoSuchCommentError
    about = await in_account(call, outside.connection_id)
    name = work.row.path.rpartition("/")[2]
    new = AnswerComment(**about, file_id=outside.file_id, name=name, comment_id=wanted.comment_id, text=wanted.text)
    return await run_effect(call, new)
