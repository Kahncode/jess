"""The notifications' key in the vault, the encryption against its standard, and the self-check's rules (tech §3.12)."""

import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import UUID

import httpx2
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import HttpUrl

from jess_secrets.crypto import new_key
from jess_secrets.elsewhere import mounts
from jess_secrets.errors import SecretNotFoundError, WrongConnectionError
from jess_secrets.key_file import read_key, write_key
from jess_secrets.push.encryption import encrypt
from jess_secrets.push.key import VapidKey, new_value
from jess_secrets.push.probe import probe
from jess_secrets.rotation import rotate
from jess_secrets.settings import PushSettings
from jess_secrets.store import OWN_CONNECTION, all_rows, transaction
from jess_secrets.vault import Vault
from shared.push_contract import MAX_PAYLOAD_BYTES, push_address, to_bytes
from tests.fake_push import Device

USER = UUID("01900000-0000-7000-8000-000000000001")


def test_the_device_reads_as_the_standard_says() -> None:
    """RFC 8291 §5, its own example: what the tests' device decrypts is what a browser does."""
    private = int.from_bytes(to_bytes("q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94"))
    device = Device(
        VapidKey(new_value()).public,
        private=ec.derive_private_key(private, ec.SECP256R1()),
        auth=to_bytes("BTBZMqHH6r4Tts7J_aSIgg"),
    )
    body = (
        "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27mlmlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_"
        "yl95bQpu6cVPTpK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
    )
    assert device.decrypt(to_bytes(body)) == b"When I grow up, I want to be a watermelon"

    longest = b"x" * MAX_PAYLOAD_BYTES
    sealed = encrypt(longest, device.subscription)
    assert (len(sealed), device.decrypt(sealed)) == (4096, longest)


def test_the_key_is_made_once_and_kept_from_jess_through_a_new_master_key(tmp_path: Path) -> None:
    folder = tmp_path / "vault é"
    folder.mkdir()
    file, key_file, key = folder / "vault.db", tmp_path / "master.key", new_key()
    write_key(key_file, key)
    vault = Vault.open(file, key)
    value = vault.push_key(USER, new_value)
    with transaction(file) as db:
        (row,) = all_rows(db)

    with pytest.raises(WrongConnectionError):
        vault.use(row.id, user=USER, connection=OWN_CONNECTION)
    for change in (vault.delete, vault.check_owner):
        with pytest.raises(SecretNotFoundError):
            change(row.id, user=USER)
    rotate(file, key_file)
    vault = Vault.open(file, read_key(key_file))
    assert vault.push_key(USER, new_value) == value

    # Damaged, it isn't yours to give again: a new one takes its place
    with closing(sqlite3.connect(file)) as db:
        db.execute("UPDATE secrets SET ciphertext = x'00'")
        db.commit()
    assert vault.push_key(USER, new_value) not in {value, ""}


async def test_every_rule_of_the_self_check_holds() -> None:
    rules = await probe()
    assert [name for name, holds in rules.items() if not holds] == []


@pytest.mark.parametrize("host", ["fcm.googleapis.com", "web.push.apple.com", "wns2-par02p.notify.windows.com"])
async def test_in_the_end_to_end_stack_every_push_service_is_the_fake_one(host: str) -> None:
    address = push_address(f"https://{host}/w/?token=a%2fb")
    assert address is not None
    nowhere = PushSettings(address=HttpUrl("http://127.0.0.1:1"))
    async with httpx2.AsyncClient(mounts=mounts(None, None, nowhere)) as client:
        assert client._transport_for_url(address) is not client._transport  # noqa: SLF001 - which one answers
