"""
One use of a tool of a connected server (tech §5.2): its name and all its arguments, as your yes and the request have it.

`jess` puts it in the claim of an effect, and `secrets` compares it with the call it is about to send.
"""

import hashlib
import json
from typing import Annotated, Any, Self

from pydantic import StringConstraints

from shared.secrets_contract import Data

# As a server names a tool: whatever it is, it is only ever compared
ToolName = Annotated[str, StringConstraints(min_length=1, max_length=200, pattern=r"^[^\x00-\x1f\x7f]+$")]


class ToolUse(Data):
    name: ToolName
    # Of all the arguments, whatever the order of their names
    arguments: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]

    @classmethod
    def of(cls, name: str, arguments: dict[str, Any]) -> Self:
        written = json.dumps(arguments, sort_keys=True, separators=(",", ":"))
        return cls(name=name, arguments=hashlib.sha256(written.encode()).hexdigest())


def tool_action(name: str) -> str:
    """The action a tool is, in the trust rules and the grants: they name an action more narrowly than a server a tool."""
    return f"mcp.tool_{hashlib.sha256(name.encode()).hexdigest()[:32]}"
