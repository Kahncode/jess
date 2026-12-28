"""
The rules of notifications, tried (tech §1.18): what a tricked `jess` could ask for.

In a vault of its own, with an invented device: nothing leaves. `jess doctor --security` reads the result from the container.
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

import httpx2
from cryptography.hazmat.primitives.asymmetric import ec

from jess_secrets.crypto import new_key
from jess_secrets.errors import RefusedAddressError, WrongConnectionError
from jess_secrets.push.key import FORM, point
from jess_secrets.push.sending import Pushes
from jess_secrets.store import OWN_CONNECTION, all_rows, transaction
from jess_secrets.vault import Vault
from shared.push_contract import PushResult, SendPush, Subscription, to_text

_USER = UUID("00000000-0000-4000-8000-000000000001")
_SERVICE = "https://web.push.apple.com/device"
_REFUSED = {
    "an address of this server or its network": ("https://127.0.0.1/", "https://10.0.0.1/", "https://secrets:8082/"),
    "an address that only looks like a push service's": (
        "https://web.push.apple.com.example.org/",
        "https://example.org/web.push.apple.com",
        "https://web.push.apple.com@example.org/",
        "http://web.push.apple.com/",
        "https://web.push.apple.com:8443/",
    ),
}


async def probe() -> dict[str, bool]:
    """Whether each rule holds, by what it says."""
    asked: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        asked.append(request)
        return httpx2.Response(307, headers={"Location": "https://10.0.0.1/"})

    with TemporaryDirectory() as folder:
        vault = Vault.open(Path(folder) / "vault.db", new_key())
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(answer)) as client:
            pushes = Pushes(vault, client)
            public = (await pushes.key(_USER)).public
            rules = {
                f"nothing goes to {name}": all([await _refuses(pushes, public, each) for each in addresses])
                for name, addresses in _REFUSED.items()
            }
            rules["nothing left for those"] = not asked
            turned_away = await pushes.send(_push(public, _SERVICE)) is PushResult.REFUSED
            rules["a redirect isn't followed"] = turned_away and len(asked) == 1
            rules["a push service never gets the key"] = all(FORM not in str(each.headers) for each in asked)
        return rules | _kept(vault)


def _kept(vault: Vault) -> dict[str, bool]:
    with transaction(vault.path) as db:
        (row,) = all_rows(db)
    try:
        vault.use(row.id, user=_USER, connection=OWN_CONNECTION)
    except WrongConnectionError:
        used = False
    else:
        used = True
    return {
        "Jess can't use the key for another request": not used,
        "Jess isn't told that the vault holds it": vault.held(_USER) == [],
    }


async def _refuses(pushes: Pushes, key: str, address: str) -> bool:
    try:
        await pushes.send(_push(key, address))
    except RefusedAddressError:
        return True
    return False


def _push(key: str, address: str) -> SendPush:
    device = to_text(point(ec.generate_private_key(ec.SECP256R1())))
    subscription = Subscription(endpoint=address, p256dh=device, auth=to_text(bytes(16)), key=key)
    return SendPush(user=_USER, subscription=subscription, payload="{}", until=datetime.now(UTC) + timedelta(minutes=1))
