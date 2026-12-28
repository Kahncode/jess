"""The images of a repository on this server, and those of its parts (the brain, the sandbox) that no kept release names."""

import json
from collections.abc import Callable, Sequence

from jess_host.install import part_images, release
from jess_host.install.machine import InstallError, Machine
from jess_host.update.ports import LocalImage, Release


def parse_images(listed: str, repository: str) -> list[LocalImage]:
    """`docker image ls --format '{{json .}}'`: one line per tag. Grouped by digest; images with no digest skipped."""
    references: dict[str, list[str]] = {}
    for line in listed.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        digest, tag = row.get("Digest", ""), row.get("Tag", "")
        if not digest.startswith("sha256:") or row.get("Repository") != repository:
            continue
        refs = references.setdefault(digest, [f"{repository}@{digest}"])
        if tag and tag != "<none>":
            refs.insert(0, f"{repository}:{tag}")
    return [LocalImage(digest, tuple(refs)) for digest, refs in references.items()]


def images_to_remove(images: Sequence[LocalImage], keep: set[str]) -> list[str]:
    """The references of every image of the repository whose digest isn't kept: removing them all deletes it."""
    return [reference for image in images if image.digest not in keep for reference in image.references]


def unused_parts(machine: Machine, kept: Sequence[Release], images: Callable[[str], list[LocalImage]]) -> list[str]:
    """The images of the brain and the sandbox that none of these releases names, each read from its own Compose file, in its image."""
    named: dict[str, set[str]] = {}
    for each in kept:
        with release.image_files(machine, each.image, ("deploy",)) as files:
            compose = machine.read_text(files / "deploy" / "compose.yaml")
        if compose is None:
            msg = f"{each.version}'s image has no Compose file"
            raise InstallError(msg)
        for image in part_images.named_in(compose):
            repository, _, digest = image.partition("@")
            named.setdefault(repository, set()).add(digest)
    return [ref for repository, digests in named.items() for ref in images_to_remove(images(repository), digests)]
