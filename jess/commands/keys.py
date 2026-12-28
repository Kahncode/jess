"""What a text of yours with a key in it is refused with (features §18b, D96). `jess.parsing.keys` finds them."""

from typing import Any

from jess.commands.layer import CommandError


class MightBeKeyError(CommandError):
    """Nothing was stored or sent: the same text goes with `send_anyway`."""

    code = "might_be_a_key"

    def __init__(self, places: list[tuple[int, int]]) -> None:
        super().__init__("This looks random. I have not sent it yet")
        self.places = places

    def details(self) -> dict[str, Any]:
        return {"places": [{"start": start, "end": end} for start, end in self.places]}


class KeyInAnswerError(CommandError):
    status = 422
    code = "key_in_answer"

    def __init__(self) -> None:
        super().__init__("That looks like a key. Keys go in their own field, never in an answer")
