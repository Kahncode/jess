"""Format, lint and types, in the sandbox. Runs no code of the library. Exits 1 with what is wrong printed."""

import os
import shutil
import subprocess
import sys

# Jess's own, written for this run
_OURS = ("library/jess.py", "library/planning.py", "library/watching.py")
_NOT_OURS = tuple(each for path in _OURS for each in ("--extend-exclude", path))
_TYPES = ("-m", "pyright", "--project", "pyproject.toml", "--pythonpath", sys.executable)


def _ran(*command: str) -> int:
    sys.stdout.flush()
    # Each would size itself by the server's memory and processors: these are the run's
    ours = {"NODE_OPTIONS": "--max-old-space-size=700", "RAYON_NUM_THREADS": "4"}
    environment = os.environ | ours | {"PYRIGHT_PYTHON_IGNORE_WARNINGS": "1"}
    # What it says goes together, in order
    done = subprocess.run(
        [sys.executable, "-I", "-B", *command], env=environment, stderr=subprocess.STDOUT, check=False
    )
    return done.returncode


def main(to_tidy: list[str]) -> int:
    if to_tidy:
        # What it can't mend is said below
        _ran("-m", "ruff", "check", "--quiet", "--no-cache", "--fix", "--exit-zero", *to_tidy)
        _ran("-m", "ruff", "format", "--quiet", "--no-cache", *to_tidy)
    failed = [
        _ran("-m", "ruff", "format", "--quiet", "--no-cache", *_NOT_OURS, "--diff", "."),
        _ran("-m", "ruff", "check", "--quiet", "--no-cache", "--no-fix", "--output-format", "concise", *_NOT_OURS, "."),
        _ran(*_TYPES),
    ]
    # They are Jess's already: nothing to send back
    shutil.rmtree("packages", ignore_errors=True)
    return 1 if any(failed) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
