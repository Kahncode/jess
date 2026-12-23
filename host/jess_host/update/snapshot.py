"""
The snapshot of everything an update can change, taken while Jess is read-only (tech §1.10, D40).

A dump of the database checked to be readable, config/, the vault (still encrypted, never its master key), and the
release that ran (its image by digest, and its host tools).

The data repository's commit joins it in M3. A snapshot is complete only once its manifest is written, last.
"""

import json
from pathlib import Path

from jess_host.update.context import Context
from jess_host.update.ports import Disk, UpdateError
from jess_host.update.state import timestamp

DATABASE = "database.dump"
CONFIG = "config"
VAULT = "vault"
MANIFEST = "manifest.json"
# Room for the release's image, its host tools and what PostgreSQL writes meanwhile
MARGIN_BYTES = 2 * 1024**3


def check_disk(disk: Disk) -> None:
    """Room for the image and the host tools, and for a dump as large as the database's files."""
    if disk.docker_free < MARGIN_BYTES:
        msg = f"Too little free disk space for Docker: {_gb(disk.docker_free)}, {_gb(MARGIN_BYTES)} needed"
        raise UpdateError(msg)
    needed = disk.database_size + MARGIN_BYTES
    if disk.snapshot_free < needed:
        msg = f"Too little free disk space for the snapshot: {_gb(disk.snapshot_free)}, {_gb(needed)} needed"
        raise UpdateError(msg)


def take(context: Context) -> Path:
    attempt, instance = context.attempt, context.instance
    compact = timestamp(instance.now()).replace("-", "").replace(":", "")
    # Named before it exists, so an interruption knows which folder to delete
    attempt.snapshot = f"{compact}-{attempt.previous.version}-to-{attempt.target.version}"
    context.store.save(context.state)
    folder = context.snapshots / attempt.snapshot
    try:
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        instance.dump_database(folder / DATABASE)
        instance.check_dump(folder / DATABASE)
        instance.copy_config(folder / CONFIG)
        instance.copy_vault(folder / VAULT)
        _write_manifest(context, folder)
    except OSError as error:
        msg = f"The snapshot can't be written in {folder}: {error.strerror or error}"
        raise UpdateError(msg) from error
    return folder


def _write_manifest(context: Context, folder: Path) -> None:
    attempt, instance = context.attempt, context.instance
    manifest = {
        "created_at": timestamp(instance.now()),
        "release": {"version": attempt.previous.version, "image": attempt.previous.image},
        "host_tools": attempt.previous.version,
        "updating_to": attempt.target.version,
        "parts": [DATABASE, CONFIG, VAULT],
    }
    (folder / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


def complete(folder: Path | None) -> Path:
    """The snapshot folder, if its manifest says it is complete: a rollback restores nothing less."""
    if folder is None or not (folder / MANIFEST).is_file():
        msg = "there is no complete snapshot to restore"
        raise UpdateError(msg)
    return folder


def _gb(size: int) -> str:
    return f"{size / 1024**3:.1f} GB"
