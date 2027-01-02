"""What runs in the sandbox's browser, sent as it is: it imports nothing of Jess."""

from functools import cache
from importlib.resources import files

from jess.sandbox.client import Limits

# A session takes 250 to 500 MB (docs/research/sandbox-spikes.md), and its helper program doesn't start with 512
LIMITS = Limits(seconds=900, memory_mb=1024, processes=200, output_kb=256, files_mb=256)


@cache
def command() -> tuple[str, ...]:
    """Its code, for Python, and what it asks of each control, for the page."""
    here = files(__name__)
    browse, described = (here.joinpath(name).read_text(encoding="utf-8") for name in ("browse.py", "described.js"))
    return "python3", "-c", browse, described
