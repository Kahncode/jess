"""
A turn you typed (D99): its calls run at a spending limit too, where those of a background run are refused.

A recording you made counts as one. Whoever can make a `TypedTurn` can pass your limits, so import-linter lets only
`jess.ai.client` and `jess.ai.speech`, which read it, the path of a chat turn and the transcription of your recordings
import this module (`[tool.importlinter]` in pyproject.toml). Never add another.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class TypedTurn:
    """Proof, given with a call, that a message you typed asked for it."""
