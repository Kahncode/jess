"""Jess's calls to `secrets` to connect MCP servers (tech §5.2). What runs send goes by `SecretsClient.stream_mcp`."""

from uuid import UUID

from jess.commands.layer import NotForRunsError
from jess.commands.secrets.calling import SecretsCalls
from shared.mcp_contract import (
    FinishMcpSignIn,
    LookAt,
    McpLook,
    McpServer,
    OpenApp,
    SignedInServer,
    StartedMcpSignIn,
    StartMcpSignIn,
)
from shared.secrets_contract import OpenedField

# Longer than `secrets` waits for the few pages that say how a server signs in
_SECONDS = 90
# What a run asked for, as its refusal says it
_YOURS = "what you allowed"


class McpCalls(SecretsCalls):
    @property
    def in_run(self) -> bool:
        raise NotImplementedError

    def not_for_runs(self) -> None:
        if self.in_run:
            raise NotForRunsError(_YOURS)

    async def look_at_server(self, address: str) -> McpLook:
        """What a server asks for. ServerRefusedError: it is none. AddressNotAllowedError: it isn't on the web."""
        body = LookAt(address=address).model_dump_json()
        return McpLook.model_validate_json(await self._call("POST", "/mcp/look", body=body, wait=_SECONDS))

    async def keep_server(self, server: McpServer) -> None:
        """Pass on where a connection goes and the tools you picked, all of them. Never for a run."""
        self.not_for_runs()
        await self._call("PUT", "/mcp/servers", body=server.model_dump_json())

    async def forget_server(self, user: UUID, connection: str) -> None:
        """Delete all the vault holds of a connection, and end any sign-in under way."""
        self.not_for_runs()
        await self._call("DELETE", f"/mcp/servers?user={user}&connection={connection}")

    async def open_app_field(self, asked: OpenApp) -> OpenedField:
        """A field for the client ID and secret of the app you made at the service."""
        body = asked.model_dump_json()
        return OpenedField.model_validate_json(await self._call("POST", "/mcp/apps/fields", body=body, wait=_SECONDS))

    async def start_server_sign_in(self, asked: StartMcpSignIn) -> StartedMcpSignIn:
        """The service's address to open. ServerRefusedError: it refuses Jess, and says the ways left."""
        body = asked.model_dump_json()
        return StartedMcpSignIn.model_validate_json(await self._call("POST", "/mcp/sign-ins", body=body, wait=_SECONDS))

    async def finish_server_sign_in(self, brought: FinishMcpSignIn) -> SignedInServer:
        """Pass on what the redirect brought. Whose it was, once `secrets` holds its tokens."""
        body = brought.model_dump_json()
        return SignedInServer.model_validate_json(
            await self._call("POST", "/mcp/sign-ins/finish", body=body, wait=_SECONDS)
        )
