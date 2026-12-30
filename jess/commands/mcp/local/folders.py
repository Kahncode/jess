"""The folder a local server keeps from one run to the next: beside the workspaces, and no task's."""

from uuid import UUID

from jess.commands.workspaces.folder import Folder


def folder_of(server_id: UUID) -> Folder:
    return Folder(server_id, within="server-folders")
