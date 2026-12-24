"""
The setup's test of a bucket (tech §2.8, D74), before it is saved: what it found, typed, never S3's words.

It writes an object and reads it back. The lock rule, and no rule that deletes, are the user's to set: the guide says so.
The object stays there: Jess deletes nothing in the bucket.
"""

import secrets
from http import HTTPStatus

from jess_secrets.s3 import BACKUPS_PREFIX, S3, Content, S3Error
from shared.core.logging import get_logger
from shared.secrets_contract import BucketProblem, BucketTest

PREFIX = f"{BACKUPS_PREFIX}setup-test/"
_WRONG_KEY = frozenset({"InvalidAccessKeyId", "SignatureDoesNotMatch", "Unauthorized", "InvalidArgument"})


async def check_bucket(s3: S3) -> BucketTest:
    key, text = f"{PREFIX}{secrets.token_hex(16)}", secrets.token_bytes(32)
    try:
        await s3.put(key, Content.of(text))
    except S3Error as error:
        return BucketTest(write_read=_found("write", error, _why_not_written(error)))
    try:
        same = await s3.get(key) == text
    except S3Error as error:
        return BucketTest(write_read=_found("read", error, BucketProblem.CANNOT_READ))
    return BucketTest(write_read=None if same else BucketProblem.CANNOT_READ)


def _why_not_written(error: S3Error) -> BucketProblem:
    if error.status is None:
        return BucketProblem.NO_ANSWER
    if error.code in _WRONG_KEY or error.status == HTTPStatus.UNAUTHORIZED:
        return BucketProblem.WRONG_KEY
    if error.status == HTTPStatus.NOT_FOUND:
        return BucketProblem.NO_BUCKET
    if error.status == HTTPStatus.FORBIDDEN:
        return BucketProblem.CANNOT_WRITE
    return BucketProblem.NO_ANSWER


def _found(call: str, error: S3Error, problem: BucketProblem) -> BucketProblem:
    get_logger().warning("The bucket failed a check", call=call, status=error.status, code=error.code, problem=problem)
    return problem
