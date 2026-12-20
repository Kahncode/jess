"""
After a healthy update, delete what is no longer needed.

The current and previous images and host tools and the last 3 snapshots stay; the rest goes, failed releases included. Only images of Jess's own repository are ever listed, so no other image is touched.
"""

from collections.abc import Callable, Collection, Sequence
from functools import partial
from pathlib import Path

from jess_host.update.context import Context
from jess_host.update.ports import LocalImage, UpdateError
from jess_host.update.state import Kind

SNAPSHOTS_KEPT = 3


def images_to_remove(images: Sequence[LocalImage], keep: Collection[str]) -> list[str]:
    """The references of every image of the repository whose digest isn't kept: removing them all deletes it."""
    return [reference for image in images if image.digest not in keep for reference in image.references]


def oldest(names: Sequence[str], kept: int) -> list[str]:
    """Snapshot names sort by their time: all but the newest `kept`."""
    ordered = sorted(names)
    return ordered[: max(len(ordered) - kept, 0)]


def cleanup(context: Context) -> None:
    """Best effort: what can't be deleted is recorded and stays, and the update stands."""
    if context.state.current is None:
        return
    removed: list[str] = []
    failed: list[str] = []
    for what, action in _removals(context, failed):
        try:
            action()
        except (UpdateError, OSError) as error:
            failed.append(f"{what} ({error})")
        else:
            removed.append(what)
    for version in _names(context.updates / "releases"):
        context.instance.remove_staged(version)
    if removed:
        context.record(Kind.INFO, f"Cleaned up: {', '.join(removed)}")
    if failed:
        context.record(Kind.FAILURE, f"Cleanup left: {'; '.join(failed)}", error=True)


def _removals(context: Context, failed: list[str]) -> list[tuple[str, Callable[[], None]]]:
    state, instance = context.state, context.instance
    releases = [release for release in (state.current, state.previous) if release is not None]
    digests = {release.image.partition("@")[2] for release in releases}
    versions = {release.version for release in releases}
    try:
        images = instance.images(releases[0].repository)
    except UpdateError as error:
        images = []
        failed.append(f"the list of images ({error})")
    return [
        *((f"image {ref}", partial(instance.remove_image, ref)) for ref in images_to_remove(images, digests)),
        *(
            (f"host tools {version}", partial(instance.remove_tools, version))
            for version in instance.tool_versions()
            if version not in versions
        ),
        *(
            (f"snapshot {name}", partial(instance.remove_snapshot, name))
            for name in oldest(_names(context.snapshots), SNAPSHOTS_KEPT)
        ),
    ]


def _names(folder: Path) -> list[str]:
    return sorted(path.name for path in folder.iterdir()) if folder.is_dir() else []
