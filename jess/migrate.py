"""`python -m jess migrate <alembic command>`: Alembic, configured for Jess, without an alembic.ini."""

from argparse import Namespace
from collections.abc import Sequence
from pathlib import Path

from alembic import command
from alembic.config import CommandLine, Config
from alembic.script import ScriptDirectory

SCRIPT_LOCATION = "jess:migrations"
# Names the newest migration, so two branches that each add one conflict in git: the second can't be merged before it is
# brought up to date, whatever its checks said before the first was merged
LATEST = Path(__file__).parent / "migrations" / "latest.txt"


def include_object(_object: object, name: str | None, type_: str, reflected: bool, compare_to: object) -> bool:  # noqa: FBT001
    """Compare only the tables of `jess.db.models` with the database: procrastinate's come from its own SQL."""
    unmodelled = type_ == "table" and reflected and compare_to is None
    return not (unmodelled and name is not None and name.startswith("procrastinate_"))


def migration_config(options: Namespace | None = None) -> Config:
    config = Config(cmd_opts=options)
    config.set_main_option("script_location", SCRIPT_LOCATION)
    # `revision --rev-id 0002 -m "add items"` writes versions/0002_add_items.py
    config.set_main_option("file_template", "%%(rev)s_%%(slug)s")
    # A new revision is fixed and formatted by ruff, so it passes the checks as written
    hooks = {"ruff_check": "check --fix --quiet", "ruff_format": "format --quiet"}
    config.set_section_option("post_write_hooks", "hooks", ", ".join(hooks))
    for name, arguments in hooks.items():
        config.set_section_option("post_write_hooks", f"{name}.type", "module")
        config.set_section_option("post_write_hooks", f"{name}.module", "ruff")
        config.set_section_option("post_write_hooks", f"{name}.options", f"{arguments} REVISION_SCRIPT_FILENAME")
    return config


def newest_migration(config: Config) -> str:
    """The name of its file, without `.py`; fails when two migrations follow the same one."""
    scripts = ScriptDirectory.from_config(config)
    return Path(scripts.get_revision("head").path).stem


def main(argv: Sequence[str]) -> None:
    cli = CommandLine(prog="python -m jess migrate")
    options = cli.parser.parse_args(argv)
    if not hasattr(options, "cmd"):
        cli.parser.error("give an Alembic command, such as `upgrade head`")
    config = migration_config(options)
    cli.run_cmd(config, options)
    if options.cmd[0] is command.revision:
        LATEST.write_text(f"{newest_migration(config)}\n", encoding="utf-8")
