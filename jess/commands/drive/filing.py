"""
Changes to files in Drive (features §18b, D184), as effects: one file at a time, never a folder.

Creating, changing and moving touch only you, and Drive keeps what was there before. What others see asks, whatever
your rules say, as sharing and deleting always do; `secrets` holds to the same (`jess_secrets.google.drive_writes`).
"""

from abc import abstractmethod
from typing import Annotated, ClassVar
from uuid import UUID

from pydantic import Field
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.templates import Fact, PlainText
from jess.commands.drive.opening import NoAnswerFromDriveError, open_files
from jess.commands.effects.actions import (
    Declared,
    Doing,
    Effect,
    EffectFailedError,
    Recipient,
    TargetState,
    register_effect,
)
from jess.commands.effects.limits import Limit
from jess.commands.own_events.saying import BRIEF, named, named_briefly, plain
from jess.commands.project_files.drive_versions import keep_version
from jess.commands.project_files.places import Made
from jess.providers.files import FileChangedError, FilesProvider, StoredFile
from jess.providers.problems import PermissionMissingError, ProviderError, UnreachableError
from jess.providers.writing import WriteError
from shared.drive_contract import (
    MOST_TEXT,
    DriveAction,
    FileChange,
    FileId,
    FileKind,
    ShareRole,
    digest_of_text,
)
from shared.effect_contract import Address
from shared.secrets_contract import Connection
from shared.sign_in_contract import Provider

_SHOWN = 200
_ROLES = {
    ShareRole.READER: "Can read it",
    ShareRole.COMMENTER: "Can read it and comment",
    ShareRole.WRITER: "Can read and change it",
}


class Filing(Effect):
    provider: ClassVar[Provider | None] = Provider.GOOGLE
    connection: Connection
    connection_id: UUID
    space_id: UUID
    account: PlainText
    # The file's, or the one a new file gets
    name: str
    # Of a project's file: who makes this version, which is recorded once it is there
    made: Made | None = None

    @abstractmethod
    def change(self) -> FileChange:
        """All that is written: `secrets` lets nothing else out."""

    def text_written(self) -> str | None:
        return None

    def others_see(self, target: TargetState | None) -> bool:
        return target is not None and target.others_see

    def recipients(self) -> tuple[Recipient, ...]:
        return ()

    def always_asks(self) -> bool:
        return False

    async def read_target(self, doing: Doing) -> TargetState | None:
        """The file as it is now. A new one has none."""
        if (file_id := self.change().file) is None:
            return None
        file = await self._file(doing, file_id)
        return TargetState(version=file.version, facts={"File": plain(file.name)[:_SHOWN]}, others_see=file.shared)

    async def _file(self, doing: Doing, file_id: str) -> StoredFile:
        files = await self._open(doing)
        try:
            found = await files.find(file_id)
        except ProviderError:
            words = "Drive isn't answering now"
            raise EffectFailedError(words) from None
        if found is None or found.is_folder:
            words = "The file isn't there any more, or isn't among what you let me see in Drive"
            raise EffectFailedError(words)
        return found

    async def _open(self, doing: Doing) -> FilesProvider:
        try:
            async with doing.work.outside_run().transaction() as session:
                return await open_files(session, doing.client, self.connection_id)
        except PermissionMissingError:
            words = "Drive isn't allowed for this account yet"
        except ProviderError:
            words = "I can't use this Drive now: look at the account in Connections"
        raise EffectFailedError(words)

    def declare(self, target: TargetState | None) -> Declared:
        change, seen, to = self.change(), self.others_see(target), self.recipients()
        reaches = seen or bool(to)
        return Declared(
            connection=self.connection,
            space_id=self.space_id,
            target=change.target,
            recipients=to,
            text=self.text_written() if reaches else None,
            reaches_others=reaches,
            undoable=not to,
            asks=self.no_label if reaches or self.always_asks() else None,
            file=change,
        )

    def lines(self) -> list[Fact]:
        return []

    def facts(self, target: TargetState | None) -> list[Fact]:
        said = [Fact(label="File", value=plain(self.name)[:_SHOWN] or "Untitled"), *self.lines()]
        if self.others_see(target):
            said.append(Fact(label="Seen by", value="Others too: it is shared"))
        return [*said, Fact(label="Drive", value=self.account)]

    def for_checker(self, target: TargetState | None) -> list[Fact]:
        """Not its name or its words, which may be someone else's."""
        seen = "Yes" if self.others_see(target) else "No"
        return [Fact(label="Change", value=self.does), Fact(label="Others see the file", value=seen)]

    async def page(self, session: AsyncSession) -> str | None:  # noqa: ARG002
        file_id = self.change().file
        return f"https://drive.google.com/open?id={file_id}" if file_id else "https://drive.google.com/drive/recent"

    def quoted(self, target: TargetState | None) -> str | None:  # noqa: ARG002
        return self.text_written()

    async def perform(self, doing: Doing) -> None:
        files = await self._open(doing)
        try:
            written = await files.change(self.change(), self.text_written())
        except UnreachableError:
            raise NoAnswerFromDriveError from None
        except FileChangedError:
            words = "The file was changed just now"
            raise EffectFailedError(words) from None
        except WriteError, ProviderError:
            words = "Google or my own rules don't let me do this in Drive. Look at what I see in Drive, in Connections"
            raise EffectFailedError(words) from None
        if self.made is not None and written is not None:
            async with doing.work.outside_run().transaction() as session:
                await keep_version(session, written, self.made, f"save {self.name}")


@register_effect
class CreateFile(Filing):
    action = DriveAction.CREATE.value
    does = "create files in Drive"
    happened, did_not = "It is there", "It isn't"
    yes_label, no_label = "Create it", "Don't"
    name: Annotated[str, Field(min_length=1, max_length=200)]
    kind: FileKind
    text: Annotated[str, Field(max_length=MOST_TEXT)]
    # None: the top of your Drive
    folder: FileId | None = None
    folder_name: str | None = None
    # As it was when it was asked for: `secrets` refuses it if that is no longer so
    folder_shared: bool = False

    def change(self) -> FileChange:
        text = digest_of_text(self.text)
        return FileChange(action=DriveAction.CREATE, name=self.name, kind=self.kind, folder=self.folder, text=text)

    def text_written(self) -> str | None:
        return self.text

    def others_see(self, target: TargetState | None) -> bool:  # noqa: ARG002 - it is new
        return self.folder_shared

    def title(self) -> str:
        return f"Create {named(self.name)} in Drive"

    def lines(self) -> list[Fact]:
        return [Fact(label="Folder", value=plain(self.folder_name or "The top of your Drive")[:_SHOWN] or "Untitled")]


class OfFile(Filing):
    file_id: FileId


@register_effect
class ChangeFile(OfFile):
    action = DriveAction.CHANGE.value
    does = "change files in Drive"
    happened, did_not = "It changed", "It didn't"
    yes_label, no_label = "Change it", "Leave it"
    text: Annotated[str, Field(max_length=MOST_TEXT)]
    # Drive's version of what the text was written from. With one, an edit since ends it: it is never asked again
    from_version: str | None = None

    async def read_target(self, doing: Doing) -> TargetState | None:
        target = await super().read_target(doing)
        if target is not None and self.from_version not in {None, target.version}:
            words = "The file was changed since I read it"
            raise EffectFailedError(words)
        return target

    def change(self) -> FileChange:
        return FileChange(action=DriveAction.CHANGE, file=self.file_id, text=digest_of_text(self.text))

    def text_written(self) -> str | None:
        return self.text

    def title(self) -> str:
        return f"Write {named(self.name)} again in Drive"


@register_effect
class MoveFile(OfFile):
    action = DriveAction.MOVE.value
    does = "move files in Drive"
    happened, did_not = "It moved", "It didn't"
    yes_label, no_label = "Move it", "Leave it"
    folder: FileId
    folder_name: str
    folder_shared: bool = False

    def change(self) -> FileChange:
        return FileChange(action=DriveAction.MOVE, file=self.file_id, folder=self.folder)

    def others_see(self, target: TargetState | None) -> bool:
        return self.folder_shared or super().others_see(target)

    def title(self) -> str:
        return f"Move {named_briefly(self.name)} to {named_briefly(self.folder_name)}"

    def lines(self) -> list[Fact]:
        return [Fact(label="To", value=plain(self.folder_name)[:_SHOWN] or "Untitled")]


@register_effect
class ShareFile(OfFile):
    action = DriveAction.SHARE.value
    limit = Limit.EACH_TIME
    does = "share files in Drive"
    goes_to = "This file goes to"
    happened, did_not = "It is shared", "It isn't"
    yes_label, no_label = "Share it", "Don't share"
    to: Address
    to_name: PlainText | None = None
    role: ShareRole

    def change(self) -> FileChange:
        return FileChange(action=DriveAction.SHARE, file=self.file_id, to=self.to, role=self.role)

    def recipients(self) -> tuple[Recipient, ...]:
        return (Recipient(address=self.to, name=self.to_name),)

    def always_asks(self) -> bool:
        return True

    def title(self) -> str:
        return (
            f"Share {named_briefly(self.name)} with {self.to if len(self.to) <= BRIEF else self.to[: BRIEF - 1] + '…'}"
        )

    def lines(self) -> list[Fact]:
        whom = str(self.recipients()[0])
        shown = whom if len(whom) <= _SHOWN else self.to
        return [Fact(label="With", value=shown), Fact(label="They", value=_ROLES[self.role])]


@register_effect
class DeleteFile(OfFile):
    action = DriveAction.DELETE.value
    limit = Limit.EACH_TIME
    does = "delete files in Drive"
    happened, did_not = "It is in the trash", "It isn't"
    yes_label, no_label = "Delete it", "Keep it"

    def change(self) -> FileChange:
        return FileChange(action=DriveAction.DELETE, file=self.file_id)

    def always_asks(self) -> bool:
        return True

    def title(self) -> str:
        return f"Delete {named(self.name)} from Drive"

    def lines(self) -> list[Fact]:
        return [Fact(label="Goes to", value="The trash of Drive, for 30 days")]
