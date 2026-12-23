"""The backup bucket (tech §2.8, D65): only one that passes every check is saved, and only S3 calls ever reach it."""

import re
import tomllib
from pathlib import Path
from uuid import UUID

import httpx2
import pytest

from jess_secrets.bucket import BucketRefusedError, read_bucket, save_bucket
from jess_secrets.crypto import new_key
from jess_secrets.errors import SecretNotFoundError
from jess_secrets.s3 import Signer
from jess_secrets.vault import Vault
from shared.secrets_contract import BucketProblem, BucketTest, Used
from tests.fake_bucket import BUCKET, EXPIRY_RULE, KEPT_UPLOADS_RULE, FakeBucket, refusal

ROOT = Path(__file__).parents[1]
USER = UUID("01900000-0000-7000-8000-000000000001")
P = BucketProblem


@pytest.fixture
def vault(tmp_path: Path) -> Vault:
    return Vault.open(tmp_path / "vault é.db", new_key())


def _client(bucket: FakeBucket) -> httpx2.AsyncClient:
    return httpx2.AsyncClient(transport=httpx2.MockTransport(bucket))


def test_requests_are_signed_as_aws_documents_it() -> None:
    # The GET Object example of "Signature Calculations for the Authorization Header", in AWS's S3 API reference
    headers = {
        "host": "examplebucket.s3.amazonaws.com",
        "range": "bytes=0-9",
        "x-amz-content-sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        "x-amz-date": "20130524T000000Z",
    }
    signer = Signer("AKIAIOSFODNN7EXAMPLE", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "us-east-1")

    signature = signer.authorization("GET", "/test.txt", "", headers).rpartition("Signature=")[2]

    assert signature == "f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41"


@pytest.mark.parametrize(
    "bucket",
    [FakeBucket(), FakeBucket(versions=True), FakeBucket(rules=KEPT_UPLOADS_RULE)],
    ids=["no-rules", "keeps-versions", "drops-unfinished-uploads"],
)
async def test_a_locked_bucket_with_no_expiry_rule_is_saved(vault: Vault, bucket: FakeBucket) -> None:
    secret_id = await save_bucket(vault, _client(bucket), USER, BUCKET.model_dump_json())

    saved = read_bucket(vault, USER)
    assert (saved.secret_id, saved.bucket) == (secret_id, BUCKET)
    assert vault.use(secret_id, user=USER, connection="backups").allowed_hosts == {BUCKET.address}
    assert vault.recovery_kit().version == 2


_NOT = P.NOT_TESTED


@pytest.mark.parametrize(
    ("bucket", "found"),
    [
        (FakeBucket(locked=False), (None, P.NOT_LOCKED, None)),
        (FakeBucket(locked=False, versions=True), (None, P.NOT_LOCKED, None)),
        (FakeBucket(refuses={"DELETE": httpx2.Response(500)}), (None, P.LOCK_UNKNOWN, None)),
        (FakeBucket(rules=EXPIRY_RULE), (None, None, P.EXPIRES)),
        (FakeBucket(rules=EXPIRY_RULE.replace("Expiration", "NoncurrentVersionExpiration")), (None, None, P.EXPIRES)),
        (FakeBucket(refuses={"lifecycle": refusal(403, "AccessDenied")}), (None, None, P.EXPIRY_UNKNOWN)),
        (FakeBucket(refuses={"lifecycle": refusal(501, "NotImplemented")}), (None, None, P.EXPIRY_UNKNOWN)),
        (FakeBucket(refuses={"lifecycle": httpx2.Response(200, text="<html/>")}), (None, None, P.EXPIRY_UNKNOWN)),
        (FakeBucket(refuses={"GET": refusal(403, "AccessDenied")}), (P.CANNOT_READ, _NOT, _NOT)),
        (FakeBucket(refuses={"PUT": refusal(403, "AccessDenied")}), (P.CANNOT_WRITE, _NOT, _NOT)),
        (FakeBucket(refuses={"PUT": refusal(403, "SignatureDoesNotMatch")}), (P.WRONG_KEY, _NOT, _NOT)),
        (FakeBucket(refuses={"PUT": refusal(404, "NoSuchBucket")}), (P.NO_BUCKET, _NOT, _NOT)),
        (FakeBucket(refuses={"PUT": httpx2.Response(302)}), (P.NO_ANSWER, _NOT, _NOT)),
    ],
)
async def test_any_other_is_refused_and_not_saved(
    vault: Vault, bucket: FakeBucket, found: tuple[BucketProblem | None, ...]
) -> None:
    with pytest.raises(BucketRefusedError) as refused:
        await save_bucket(vault, _client(bucket), USER, BUCKET.model_dump_json())

    write_read, lock, expiry = found
    assert refused.value.test == BucketTest(write_read=write_read, lock=lock, expiry=expiry)
    with pytest.raises(SecretNotFoundError):
        read_bucket(vault, USER)


async def test_another_bucket_takes_the_place_of_the_first_and_a_refused_one_leaves_it(vault: Vault) -> None:
    first = await save_bucket(vault, _client(FakeBucket()), USER, BUCKET.model_dump_json())
    # The same bucket with a new key keeps its secret
    new_key_value = BUCKET.model_copy(update={"key": "another-key"}).model_dump_json()
    assert await save_bucket(vault, _client(FakeBucket()), USER, new_key_value) == first
    with pytest.raises(BucketRefusedError):
        await save_bucket(vault, _client(FakeBucket(locked=False)), USER, BUCKET.model_dump_json())
    assert read_bucket(vault, USER).bucket.key == "another-key"

    other = BUCKET.model_copy(update={"address": "storage.example.net"})
    assert await save_bucket(vault, _client(FakeBucket(other.address)), USER, other.model_dump_json()) != first
    assert read_bucket(vault, USER).bucket == other

    happened = [event.happened.what for event in vault.events(0) if not isinstance(event.happened, Used)]
    assert happened == ["added", "replaced", "removed", "added"]
    assert vault.recovery_kit().version == 4


# A provider's own API, SDK or address: D65. The guides, in the web app, are the one place that names providers
_PROVIDERS = re.compile(
    r"cloudflare|backblaze|\bb2sdk\b|\bb2_|\br2\b|wasabi|amazonaws|boto|minio|digitalocean|hetzner|googleapis|azure",
    re.IGNORECASE,
)


def _backup_code() -> list[Path]:
    folders = [ROOT / "jess_secrets", ROOT / "jess_backups", ROOT / "jess" / "commands" / "backups"]
    files = [path for folder in folders for path in folder.rglob("*.py")]
    named = [ROOT / "jess", ROOT / "shared", ROOT / "host" / "jess_host"]
    return [*files, *(path for folder in named for path in folder.rglob("*backup*.py"))]


def test_backups_know_no_provider() -> None:
    files = _backup_code()
    assert {"s3.py", "off_site.py", "backups.py"} <= {path.name for path in files}

    found = [f"{path.name}: {match[0]}" for path in files if (match := _PROVIDERS.search(path.read_text("utf-8")))]
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]

    assert found == []
    assert [name for name in project["dependencies"] if _PROVIDERS.search(name) or "s3" in name] == []
