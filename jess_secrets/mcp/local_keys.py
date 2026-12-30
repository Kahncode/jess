"""
The keys of a server that runs in the sandbox go to the hosts you accepted for it, and to no other (tech §1.4, §5.2).

A run that has one of these keys reaches only what the key's own list names (D174), so the lists follow the card.
"""

from jess_secrets.errors import RefusedAddressError
from jess_secrets.vault import Vault
from shared.domains import is_public
from shared.mcp_contract import McpServer
from shared.secrets_contract import Access


def follow_hosts(vault: Vault, server: McpServer) -> None:
    """Raises for a host that isn't on the web, and for a key of another connection."""
    if not all(is_public(host) for host in server.hosts):
        raise RefusedAddressError
    for key in server.keys:
        secret = vault.use(key.secret_id, user=server.user, connection=server.connection)
        if secret.allowed_hosts == frozenset(server.hosts):
            continue
        access = Access(scopes=[key.variable], allowed_hosts=sorted(server.hosts), purpose=key.purpose)
        vault.replace(key.secret_id, secret.value, user=server.user, expires_at=key.expires_at, access=access)
