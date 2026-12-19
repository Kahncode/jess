"""`python -m jess migrate <alembic command>`: Alembic, configured for Jess, without an alembic.ini."""

from argparse import Namespace
from collections.abc import Sequence

from alembic.config import CommandLine, Config

SCRIPT_LOCATION = "jess:migrations"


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


def main(argv: Sequence[str]) -> None:
    cli = CommandLine(prog="python -m jess migrate")
    options = cli.parser.parse_args(argv)
    if not hasattr(options, "cmd"):
        cli.parser.error("give an Alembic command, such as `upgrade head`")
    cli.run_cmd(migration_config(options), options)
