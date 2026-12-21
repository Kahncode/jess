"""
The release to install: its image, checked before anything runs from it, and the files that ship inside it.

The Compose file and the host tools are in the image (tech §1.10), so they come from the same verified digest as the
app: `docker create` makes a container that never starts, `docker cp` copies them out, and the container is removed.
"""

import json
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from importlib.metadata import PackageNotFoundError, distribution
from pathlib import Path

from jess_host.image_signature import UntrustedImageError
from jess_host.install.machine import InstallError, Machine

# SemVer without build metadata, as the release workflow tags it
VERSION = re.compile(r"^\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?$")
# Where the image keeps what the server needs: the Compose file, the host tools' sources and lock, the Python version
IMAGE_FILES = ("deploy", "host", "pyproject.toml", "uv.lock", ".python-version")
# The release's notes, as the Release workflow wrote them into the image (jess/Dockerfile)
NOTES_FILE = "release-notes.md"

Verify = Callable[[str, str], None]  # (repository, digest): returns, or raises UntrustedImageError


def release_from_package() -> str | None:
    """The release `uvx --from git+…@vX.Y.Z` installed these host tools from, as uv recorded it."""
    try:
        recorded = distribution("jess-host").read_text("direct_url.json")
    except PackageNotFoundError:
        return None
    try:
        revision = json.loads(recorded or "{}").get("vcs_info", {}).get("requested_revision", "")
    except ValueError:
        return None
    version = revision.removeprefix("v")
    return version if VERSION.fullmatch(version) else None


def check_version(version: str) -> str:
    if not VERSION.fullmatch(version):
        msg = f"Not a release version: {version!r}. Name one, such as 0.2.0."
        raise InstallError(msg)
    return version


def local_digest(machine: Machine, repository: str, version: str) -> str | None:
    """The digest under which the registry serves `repository:version`, if the image is already here."""
    inspected = machine.run(
        ["docker", "image", "inspect", "--format", "{{json .RepoDigests}}", f"{repository}:{version}"]
    )
    if inspected.code != 0:
        return None
    try:
        digests = json.loads(inspected.stdout) or []
    except ValueError:
        return None
    for reference in digests:
        name, _, digest = reference.partition("@")
        if name == repository:
            return digest
    return None


def pull(machine: Machine, repository: str, version: str) -> str:
    reference = f"{repository}:{version}"
    if (digest := local_digest(machine, repository, version)) is not None:
        return digest
    pulled = machine.run(["docker", "pull", reference])
    if pulled.code != 0:
        msg = f"Can't pull {reference}: {(pulled.stderr.strip().splitlines() or ['no answer'])[-1]}"
        raise InstallError(msg)
    digest = local_digest(machine, repository, version)
    if digest is None:
        msg = f"Pulled {reference}, but Docker gives no digest for it"
        raise InstallError(msg)
    return digest


def verified(repository: str, digest: str, verify: Verify) -> str:
    """`repository@digest`, once its signature is the release workflow's. Nothing runs from the image before."""
    try:
        verify(repository, digest)
    except UntrustedImageError as error:
        msg = f"The image {repository}@{digest} failed verification, so it isn't installed: {error}"
        raise InstallError(msg) from error
    return f"{repository}@{digest}"


@contextmanager
def image_files(machine: Machine, image: str, names: tuple[str, ...] = IMAGE_FILES) -> Iterator[Path]:
    """A private folder with these files copied out of the verified image, from a container that never starts."""
    with machine.private_folder() as folder:
        created = machine.run(["docker", "create", "--network", "none", image])
        if created.code != 0:
            msg = f"Can't read the files of {image}: {created.stderr.strip()}"
            raise InstallError(msg)
        container = created.stdout.strip()
        try:
            for name in names:
                copied = machine.run(["docker", "cp", f"{container}:/app/{name}", str(folder / name)])
                if copied.code != 0:
                    msg = f"The image {image} has no /app/{name}: it isn't a Jess release"
                    raise InstallError(msg)
        finally:
            machine.run(["docker", "rm", "--force", container])
        yield folder
