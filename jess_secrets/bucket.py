"""
The backup bucket as a secret (tech §2.8, §6.1): one at most, tested before it is saved, read by the off-site copy.

Its value is the bucket whole (`shared.secrets_contract.Bucket`), and its host is the only place its key may go.
"""

from dataclasses import dataclass, field
from uuid import UUID

import httpx2
from starlette.concurrency import run_in_threadpool

from jess_secrets import kit
from jess_secrets.bucket_test import check_bucket
from jess_secrets.errors import SecretNotFoundError, VaultError, WrongConnectionError
from jess_secrets.s3 import S3
from jess_secrets.vault import Vault
from shared.secrets_contract import Bucket, BucketTest, Kind, SecretDetails

CONNECTION = "backups"


class BucketRefusedError(VaultError):
    """The bucket failed the setup's test: nothing was saved."""

    def __init__(self, test: BucketTest) -> None:
        super().__init__("the bucket failed its test")
        self.test = test


@dataclass(frozen=True)
class SavedBucket:
    secret_id: UUID
    bucket: Bucket = field(repr=False)


def read_bucket(vault: Vault, user: UUID) -> SavedBucket:
    ids = vault.ids(user, Kind.BUCKET_KEY)
    if not ids:
        raise SecretNotFoundError
    secret = vault.use(ids[-1], user=user, connection=CONNECTION)
    bucket = kit.bucket_of(secret.value)
    if bucket.address not in secret.allowed_hosts:
        raise WrongConnectionError
    return SavedBucket(ids[-1], bucket)


async def save_bucket(
    vault: Vault, client: httpx2.AsyncClient, user: UUID, value: str, lost_id: UUID | None = None
) -> UUID:
    """
    Test the bucket typed into a secure field, then save it in place of the one there was. Return its secret's id.

    `lost_id`: the one it had in a vault that was lost, used again when this vault holds no bucket.
    """
    bucket = kit.bucket_of(value)
    test = await check_bucket(S3(bucket, client))
    if not test.passed:
        raise BucketRefusedError(test)
    return await run_in_threadpool(_save, vault, user, bucket, lost_id)


def _save(vault: Vault, user: UUID, bucket: Bucket, lost_id: UUID | None) -> UUID:
    value = bucket.model_dump_json()
    try:
        old = read_bucket(vault, user)
    except SecretNotFoundError:
        return vault.store(user=user, details=_details(bucket), value=value, secret_id=lost_id)
    if (old.bucket.address, old.bucket.name) == (bucket.address, bucket.name):
        vault.replace(old.secret_id, value, user=user)
        return old.secret_id
    # Another bucket: its key may go to its own host only, and a secret's hosts never change
    return vault.store(user=user, details=_details(bucket), value=value, instead_of=old.secret_id)


def _details(bucket: Bucket) -> SecretDetails:
    return SecretDetails(
        name="Backup bucket key",
        purpose="For your backups",
        kind=Kind.BUCKET_KEY,
        connection=CONNECTION,
        standalone=True,
        allowed_hosts=[bucket.address],
        get_again=f"Your storage provider, a key for {bucket.name} only"[:500],
    )
