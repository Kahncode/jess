"""
Updates that ask first (tech §1.10): the update mode, and the card's answer, read from Jess through the admin API.

Only `jess update --scheduled`, as the timer runs it, and `--check` follow the mode; `jess update` by hand installs at
once. When the mode or the answer can't be read, nothing is installed, and the reason is recorded: Jess being down is
never a yes.
"""

import re

from jess_host.update.context import Context
from jess_host.update.ports import Answer, Mode, Release, UpdateError
from jess_host.update.state import Kind

NOTES_LIMIT = 20000
_HEADING = re.compile(r"^#+\s*")
_BULLET = re.compile(r"^[*+]\s+")


def plain_notes(markdown: str) -> str:
    """Release notes as plain text, for Jess to show as text: headings and emphasis marks dropped, one blank line."""
    lines: list[str] = []
    for line in markdown.splitlines():
        text = _BULLET.sub("- ", _HEADING.sub("", line.strip()))
        text = text.replace("**", "").replace("__", "").replace("`", "")
        if text or (lines and lines[-1]):
            lines.append(text)
    return "\n".join(lines).strip()[:NOTES_LIMIT]


def mode(context: Context) -> Mode | None:
    """The update mode Jess's settings hold; None when it can't be read, recorded as why nothing installs."""
    try:
        return context.instance.update_mode()
    except UpdateError as error:
        context.record(Kind.FAILURE, f"Nothing is installed: Jess's update mode can't be read ({error})", error=True)
        return None


def ask(context: Context, current: Release, target: Release, notes: str) -> int | None:
    """
    Offer the verified release and read the answer. None: a yes for this exact image, so install it now.

    Otherwise the run's exit code: 0 while it waits for an answer, or once it is skipped; 1 when Jess can't be asked.
    """
    instance, state, version = context.instance, context.state, target.version
    try:
        instance.offer(target, current.version, notes)
        answer = instance.answer(target)
    except UpdateError as error:
        context.record(Kind.FAILURE, f"{version} isn't installed: Jess can't be asked about it ({error})", error=True)
        return 1
    if answer is Answer.INSTALL:
        return None
    if answer is Answer.SKIP:
        state.skipped = [*state.skipped, version]
        context.record(Kind.INFO, f"{version} was skipped: the next release will be offered")
        return 0
    context.store.save(state)
    instance.journal(f"{version} waits for your answer, in Jess's Inbox")
    return 0
