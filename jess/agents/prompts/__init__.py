"""The prompts, versioned with the code: one file per kind of job, written to docs/brand/voice.md."""

from pathlib import Path

_FOLDER = Path(__file__).parent


def prompt(name: str, assistant: str) -> str:
    """The prompt, with the assistant's name as its user has it."""
    return (_FOLDER / f"{name}.md").read_text(encoding="utf-8").replace("{name}", assistant).strip()
