"""What a turn couldn't read or search, said by code at the end of its reply: the model may not."""

from jess.commands.runs.leases import HeldRun

_UNREAD = "I couldn't check some text from outside for orders to me, so I didn't read it. I'll try again next time."
_UNSEARCHED = "I couldn't search what I know in the Brain, so something may be missing here."
_UNSEARCHED_WEB = "I couldn't search the web just now, so something may be missing here."


def missing(held: HeldRun) -> list[str]:
    each = ((held.unchecked, _UNREAD), (held.unsearched, _UNSEARCHED), (held.unsearched_web, _UNSEARCHED_WEB))
    return [words for missed, words in each if missed]
