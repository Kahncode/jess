"""What runs in the sandbox, sent as it is: each file is a program of its own, and imports nothing of Jess."""

from functools import cache
from importlib.resources import files


@cache
def program(name: str) -> str:
    """The program's code, for `python3 -c`."""
    return files(__name__).joinpath(f"{name}.py").read_text(encoding="utf-8")
