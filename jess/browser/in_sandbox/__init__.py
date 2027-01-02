"""What runs in the sandbox's browser, sent as it is: it imports nothing of Jess."""

from functools import cache
from importlib.resources import files

from jess.sandbox.client import Limits

# A session takes 250 to 500 MB (docs/research/sandbox-spikes.md), and its helper program doesn't start with 512
LIMITS = Limits(seconds=900, memory_mb=1024, processes=200, output_kb=256, files_mb=256)


@cache
def program() -> str:
    """Its code, for `python3 -c`."""
    return files(__name__).joinpath("browse.py").read_text(encoding="utf-8")
