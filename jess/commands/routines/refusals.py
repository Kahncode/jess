"""Why a routine can't be written as it was given."""

from jess.commands.layer import CommandError, NotFoundError


class MadeRoutineNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such routine")


class PartNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("This routine has no such part")


class PartSettingsError(CommandError):
    status = 422
    code = "part_settings"

    def __init__(self, name: str) -> None:
        super().__init__(f'These settings aren\'t valid for the part "{name}"')


class NotInUseError(CommandError):
    """A script or a skill that isn't there, or isn't in use."""

    status = 422
    code = "not_in_use"

    def __init__(self, name: str) -> None:
        super().__init__(f"There is no script or skill in use named {name}")


class NoLengthError(CommandError):
    status = 422
    code = "no_length"

    def __init__(self) -> None:
        super().__init__("Only a review has time kept for it in your calendar")


class NoPlaceError(CommandError):
    """A template without a place for Jess: a copy of it could never be written in."""

    status = 422
    code = "no_place_marked"

    def __init__(self) -> None:
        super().__init__("This template has no part marked for me, so I couldn't write anything in its copies")
