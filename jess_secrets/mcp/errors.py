"""Why a server refused, or was refused: never its own words, which could hold anything."""

from collections.abc import Iterable

from jess_secrets.errors import VaultError
from shared.mcp_contract import McpRefusal, Way


class McpRefusedError(VaultError):
    """`ways`: how to sign in that are left. `connection`: whose, once it is known."""

    def __init__(self, refusal: McpRefusal, connection: str | None = None, ways: Iterable[Way] = ()) -> None:
        super().__init__(refusal.value)
        self.refusal = refusal
        self.connection = connection
        self.ways = tuple(ways)

    def about(self, connection: str) -> McpRefusedError:
        return McpRefusedError(self.refusal, connection, self.ways)
