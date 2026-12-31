"""What a run of a routine Jess ships found, in one line, for its notification: "Two done, three slipped. One question."."""

from jess.commands.routines.kinds import PartKind, PartRow
from jess.commands.routines.words import counted, sentence


def result_line(shown: list[tuple[PartKind, list[PartRow]]], failed: int) -> str:
    """Counts alone, so that nobody else's words reach a notification. Empty: nothing in it is counted."""
    together, apart = [], []
    for kind, rows in shown:
        count = sum(each.link is not None for each in rows)
        if kind.counted is not None and count:
            (apart if kind.apart else together).append(counted(count, kind.counted))
    if failed:
        apart.append(f"{counted(failed, ('part', 'parts'))} could not be read")
    return " ".join(filter(None, [sentence(together), *(sentence([each]) for each in apart)]))
