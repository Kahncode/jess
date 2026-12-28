"""A run's files as a tar. Those that come back were written by the program: nothing in them is believed."""

import io
import tarfile
from collections.abc import Mapping
from pathlib import PurePosixPath


class BadFilesError(Exception):
    """What came back isn't files."""


def pack(files: Mapping[str, bytes]) -> bytes:
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w") as tar:
        for name, content in files.items():
            if not inside(name):
                msg = f"{name!r} isn't a path inside a run's folder"
                raise ValueError(msg)
            entry = tarfile.TarInfo(name)
            if name.endswith("/"):
                entry.type, entry.mode = tarfile.DIRTYPE, 0o755
                tar.addfile(entry)
                continue
            entry.size, entry.mode = len(content), 0o644
            tar.addfile(entry, io.BytesIO(content))
    return packed.getvalue()


def unpack(packed: bytes, most_bytes: int) -> tuple[dict[str, bytes], tuple[str, ...]]:
    """
    The regular files, by path, with the empty folders, whose names end with a /; and the names of what is left out.

    That is links, devices and paths that leave the folder: none is ever followed.
    """
    files: dict[str, bytes] = {}
    folders: set[str] = set()
    refused: list[str] = []
    held = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(packed), mode="r:") as tar:
            for entry in tar:
                name = str(PurePosixPath(entry.name))
                # A sparse file says it is larger than what came
                held += entry.size
                if held > most_bytes:
                    msg = "the files are larger than a run may leave"
                    raise BadFilesError(msg)
                if entry.isdir() and inside(name):
                    folders.add(name)
                elif entry.isreg() and inside(name) and (content := tar.extractfile(entry)) is not None:
                    files[name] = content.read()
                elif PurePosixPath(entry.name).parts:
                    # As text any one can store: it may be no name at all
                    refused.append(ascii(str(PurePosixPath(entry.name)))[1:-1][:200])
    except (tarfile.TarError, ValueError, EOFError, OSError) as error:
        msg = "not a tar"
        raise BadFilesError(msg) from error
    full = {str(parent) for name in [*files, *folders] for parent in PurePosixPath(name).parents}
    empty = {f"{name}/": b"" for name in sorted(folders - full - files.keys())}
    return files | empty, tuple(refused)


def inside(name: str) -> bool:
    """A path that stays in the folder it is put in, whatever it is named."""
    path = PurePosixPath(name)
    # A program may leave bytes that are no text
    is_text = "\0" not in name and name.encode("utf-8", "ignore").decode() == name
    return bool(path.parts) and is_text and not path.is_absolute() and ".." not in path.parts
