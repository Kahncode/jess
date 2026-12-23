"""
The setup's test of a bucket (tech §2.8, D65), before it is saved: what each check found, typed, never S3's words.

It writes an object and reads it back, tries to delete it, which a locked bucket refuses, and reads the bucket's
lifecycle configuration, which must hold no expiry rule. A check the bucket can't answer fails. The object of a bucket
that passes stays there: nothing can delete it.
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
        version = await s3.put(key, Content.of(text))
    except S3Error as error:
        return _not_written(_found("write", error, _why_not_written(error)))
    try:
        if await s3.get(key) != text:
            return _not_written(BucketProblem.CANNOT_READ)
    except S3Error as error:
        return _not_written(_found("read", error, BucketProblem.CANNOT_READ))
    return BucketTest(write_read=None, lock=await _lock(s3, key, version), expiry=await _expiry(s3))


def _not_written(problem: BucketProblem) -> BucketTest:
    return BucketTest(write_read=problem, lock=BucketProblem.NOT_TESTED, expiry=BucketProblem.NOT_TESTED)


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


async def _lock(s3: S3, key: str, version: str | None) -> BucketProblem | None:
    try:
        await s3.delete_version(key, version)
    except S3Error as error:
        # Refused: each provider has its own code for it, so its effect is what counts (D65)
        if error.status in (HTTPStatus.FORBIDDEN, HTTPStatus.CONFLICT) or "Locked" in error.code:
            return None
        return _found("delete", error, BucketProblem.LOCK_UNKNOWN)
    return BucketProblem.NOT_LOCKED


async def _expiry(s3: S3) -> BucketProblem | None:
    try:
        return BucketProblem.EXPIRES if await s3.deletes_old_objects() else None
    except S3Error as error:
        return _found("lifecycle", error, BucketProblem.EXPIRY_UNKNOWN)


def _found(call: str, error: S3Error, problem: BucketProblem) -> BucketProblem:
    get_logger().warning("The bucket failed a check", call=call, status=error.status, code=error.code, problem=problem)
    return problem
