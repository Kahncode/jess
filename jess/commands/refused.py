"""Why a command, or an undo, is refused: nothing was written. `jess.api.errors` answers each with its code."""

from typing import Any, ClassVar
from uuid import UUID


class CommandError(Exception):
    """A command, or an undo, refused: nothing was written. `code` and `details` are what the API answers."""

    status: ClassVar[int] = 409
    code: ClassVar[str] = "refused"

    def details(self) -> dict[str, Any]:
        return {}


class AskedYouError(CommandError):
    """Refused until you say yes to the card it raised. None: you said no to this very thing already."""

    def __init__(self, message: str, decision_id: UUID | None) -> None:
        super().__init__(message)
        self.decision_id = decision_id


class OnlyYoursError(CommandError):
    """Jess may note what someone claims; that it is so is your word."""

    code = "only_yours"

    def __init__(self) -> None:
        super().__init__("Only you can say this is so")


class NotFoundError(CommandError):
    status = 404
    code = "not_found"


class RuleBrokenError(CommandError):
    """
    The database refused what the command, or the undo, would leave: a rule it keeps across rows, named in `rule`.

    Such as an item inside itself (`parent_loop`), or an item outside its parent's space (`parent_space`).
    """

    code = "rule_broken"

    def __init__(self, rule: str, message: str) -> None:
        super().__init__(message)
        self.rule = rule

    def details(self) -> dict[str, Any]:
        return {"rule": self.rule}


class NotForRunsError(CommandError):
    """A run asked for a command that isn't among its own: it changes something only you may."""

    status = 403
    code = "not_for_runs"

    def __init__(self, command: str | None) -> None:
        super().__init__(f"A run can't do this by itself: {command or 'a write with no command'}")


class NotForAgentsError(CommandError):
    """Another agent asked, with its key, for a command that its rights don't open."""

    status = 403
    code = "not_for_agents"

    def __init__(self, command: str | None) -> None:
        super().__init__(f"This key can't do this: {command or 'a write with no command'}")


class ReadAgainError(CommandError):
    """What a command read outside the database changed before it wrote: `execute` reads it again and starts over."""

    code = "changed_meanwhile"

    def __init__(self) -> None:
        super().__init__("This kept changing while I was writing: nothing was saved. Try again")


# The database's own keys that hold a rule, by name: the rule the API names
RULE_KEYS = {
    "fk_items_parent_id_items": ("parent_space", "An item is always in its parent's space"),
    "fk_items_place_id_places": ("known_place", "An item's place stays while an item happens there"),
}
