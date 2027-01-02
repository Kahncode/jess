"""What runs in the sandbox's browser, sent as it is: it imports nothing of Jess."""

from functools import cache
from importlib.resources import files


@cache
def program() -> str:
    """Its code, for `python3 -c`."""
    return files(__name__).joinpath("browse.py").read_text(encoding="utf-8")
