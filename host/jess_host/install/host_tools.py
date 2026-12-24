"""
The host tools, from the image: one folder per version, with the locked dependencies and the repository's Python.

`/opt/jess/<version>/` holds their sources and their environment; `/usr/local/bin/jess` points at the current one.
The previous version's folder stays, for the updater to go back to (tech §1.10).
"""

from pathlib import Path

from jess_host.install.actions import Action, Folder, Link, Run
from jess_host.install.machine import InstallError, Machine

HOST_TOOLS = Path("/opt/jess")
COMMAND = Path("/usr/local/bin/jess")
SOURCES = ("host", "pyproject.toml", "uv.lock", ".python-version")
# uv's own Pythons go here, not into root's home: the host tools' environments use them
PYTHONS = HOST_TOOLS / "python"


def executable(version: str) -> Path:
    return HOST_TOOLS / version / "venv" / "bin" / "jess"


def installed_version(prefix: Path) -> str | None:
    """The release whose environment `prefix` is, `/opt/jess/<version>/venv`; None anywhere else."""
    folder = prefix.parent
    return folder.name if prefix.name == "venv" and folder.parent == HOST_TOOLS else None


def install(machine: Machine, version: str, files: Path) -> list[Action]:
    """Install the version whose sources are in `files`, unless it already is."""
    if machine.path_info(executable(version)) is not None:
        return []
    uv = machine.environ("UV") or machine.which("uv")
    if uv is None:
        msg = "uv isn't on PATH: install it (https://docs.astral.sh/uv/), then run the installer again"
        raise InstallError(msg)
    folder = HOST_TOOLS / version
    environment = (
        ("UV_PROJECT_ENVIRONMENT", str(folder / "venv")),
        ("UV_PYTHON_INSTALL_DIR", str(PYTHONS)),
        ("UV_PYTHON_PREFERENCE", "only-managed"),
    )
    return [
        Folder(f"Create {HOST_TOOLS}", HOST_TOOLS, 0, 0, 0o755),
        Folder(f"Create {folder / 'source'}", folder / "source", 0, 0, 0o755),
        Run(
            f"Copy the host tools {version} out of the image",
            ("cp", "-R", *(str(files / name) for name in SOURCES), str(folder / "source")),
        ),
        Run(
            f"Install the host tools {version}, with their locked dependencies and Python {_python(machine, files)}",
            (uv, "sync", "--locked", "--no-dev", "--no-editable", "--package", "jess-host"),
            environment,
            cwd=folder / "source",
        ),
    ]


def link(machine: Machine, version: str) -> list[Action]:
    if machine.readlink(COMMAND) == executable(version):
        return []
    return [Link(f"Point {COMMAND} at the host tools {version}", COMMAND, executable(version))]


def _python(machine: Machine, files: Path) -> str:
    return (machine.read_text(files / ".python-version") or "").strip() or "of the repository"
