"""The `jess` command on the server. Its subcommands (install, update, status, doctor) come in later milestones."""

import argparse
from collections.abc import Sequence
from importlib.metadata import version


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jess", description="Install, update and check Jess on this server.")
    parser.add_argument("--version", action="version", version=f"%(prog)s {version('jess-host')}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    parser.parse_args(argv)
    parser.print_help()
    return 0
