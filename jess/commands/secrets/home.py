"""Jess's calls to `secrets` about going out from home (tech §5.5): the key of `home-exit`, and what it says."""

from ipaddress import IPv4Address
from uuid import UUID

from jess.commands.secrets.calling import SecretsCalls
from shared.home_contract import ChooseComputer, HomeExit, OpenHomeKey
from shared.secrets_contract import OpenedField

# `secrets` reads it from a folder, so it takes no time: a page that waits for it goes out from the server instead
_READ_SECONDS = 2


class HomeCalls(SecretsCalls):
    async def open_home_key_field(self, user: UUID) -> OpenedField:
        """A field for the key of your tailnet, which is handed over and kept nowhere."""
        body = OpenHomeKey(user=user).model_dump_json()
        return OpenedField.model_validate_json(await self._call("POST", "/home-exit/fields", body=body))

    async def home_exit(self) -> HomeExit:
        return HomeExit.model_validate_json(await self._call("GET", "/home-exit", wait=_READ_SECONDS))

    async def choose_home_computer(self, address: IPv4Address) -> None:
        """InvalidValueError: it isn't one of those that offer it."""
        await self._call("PUT", "/home-exit/computer", body=ChooseComputer(address=address).model_dump_json())

    async def remove_home_exit(self) -> None:
        """Have the host stop it, and what it keeps deleted."""
        await self._call("DELETE", "/home-exit")
