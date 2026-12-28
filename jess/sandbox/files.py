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
            if not _inside(name):
                msg = f"{name!r} isn't a path inside a run's folder"
                raise ValueError(msg)
            entry = tarfile.TarInfo(name)
            entry.size, entry.mode = len(content), 0o644
            tar.addfile(entry, io.BytesIO(content))
    return packed.getvalue()


def unpack(packed: bytes, most_bytes: int) -> dict[str, bytes]:
    """The regular files, by path. Links, devices and paths that leave the folder are left out, never followed."""
    files: dict[str, bytes] = {}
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
                if entry.isreg() and _inside(name) and (content := tar.extractfile(entry)) is not None:
                    files[name] = content.read()
    except (tarfile.TarError, ValueError, EOFError, OSError) as error:
        msg = "not a tar"
        raise BadFilesError(msg) from error
    return files


def _inside(name: str) -> bool:
    path = PurePosixPath(name)
    return bool(path.parts) and not path.is_absolute() and ".." not in path.parts and "\0" not in name
