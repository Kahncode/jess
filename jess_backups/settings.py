"""
The settings of `backups`, from the YAML file `CONFIG_YAML_PATH` names (shared.core.config).

wal-g's own settings and PostgreSQL's address are environment variables, in deploy/compose.yaml: PostgreSQL's
`archive_command` needs the same ones.
"""

from pathlib import Path

from pydantic import Field

from shared.core.config import Section, Settings


class WalGSettings(Section):
    # wal-g in the image, and the copy PostgreSQL's container runs, on a volume both mount
    program: Path
    shared_program: Path


class NightlySettings(Section):
    # The database's backups, in backups/ (tech §1.13): where WALG_FILE_PREFIX points too
    folder: Path
    # PostgreSQL's data folder, at the path PostgreSQL has it
    postgres_data: Path
    # UTC: an hour before Jess's own nightly backups, which check this one (jess.commands.backups)
    hour: int = Field(default=2, ge=0, le=23)


class BackupsSettings(Settings):
    wal_g: WalGSettings
    nightly: NightlySettings
