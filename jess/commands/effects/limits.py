"""What no trust rule goes beyond, by what an effect does (D117)."""

from enum import StrEnum

from shared.effect_contract import Level


class Limit(StrEnum):
    """What no trust rule goes beyond (D117)."""

    NONE = "none"
    # Always asks
    MONEY = "money"
    # Always asks too: a file shared, or put in the trash
    EACH_TIME = "each_time"
    # Told at least
    DELETES = "deletes"
    # Told at least too: work Jess takes for itself, which only prepares
    WORK = "work"

    @property
    def ceiling(self) -> Level:
        return _CEILINGS[self]


_CEILINGS = {
    Limit.NONE: Level.SILENT,
    Limit.MONEY: Level.ASK,
    Limit.EACH_TIME: Level.ASK,
    Limit.DELETES: Level.TELL,
    Limit.WORK: Level.TELL,
}
