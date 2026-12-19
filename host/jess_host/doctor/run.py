"""`jess doctor --security`: run the security checks, print them, and say through the exit code whether one failed."""

from pathlib import Path
from typing import TextIO

from jess_host.doctor import checks  # noqa: F401 - registers the checks
from jess_host.doctor.core import exit_code, run_checks
from jess_host.doctor.facts import Context, Host
from jess_host.doctor.report import render_json, render_text

SECURITY = "security"


def doctor(*, root: Path, project: str, host: Host, as_json: bool, out: TextIO) -> int:
    results = run_checks(Context(root=root, project=project, host=host), SECURITY)
    out.write((render_json(results, SECURITY) if as_json else render_text(results)) + "\n")
    return exit_code(results)
