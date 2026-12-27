"""
A run's token for the proxy: which run it is, signed by `secrets` (tech §1.4).

A JWT, as the proxy checks it. It says nothing of what the run may reach, which `secrets` answers from what it kept.
"""

import base64
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from nacl.exceptions import BadSignatureError
from nacl.signing import SigningKey

from jess_secrets.egress.keys import encoded
from jess_secrets.errors import EgressUnavailableError
from jess_secrets.key_file import KeyFileError, read_key
from shared.core.logging import get_logger
from shared.forward_contract import RunLease

# What the proxy expects of a token (deploy/egress/config.yaml)
ISSUER, AUDIENCE = "jess-secrets", "jess-egress"
# The most the proxy takes. A run ends sooner by its lease
_LASTS = timedelta(hours=24)
_HEADER = encoded(json.dumps({"alg": "EdDSA", "typ": "JWT"}).encode())


class RunTokens:
    def __init__(self, key_file: Path | None) -> None:
        self._key: SigningKey | None = None
        try:
            key = read_key(key_file) if key_file else None
        except KeyFileError as error:
            get_logger().error("The key for the runs' tokens fails its checks", problem=str(error))
            return
        if key is not None:
            self._key = SigningKey(key)

    def sign(self, lease: RunLease) -> str:
        now = datetime.now(UTC)
        claims = {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": str(lease.run),
            "jti": str(lease.token),
            "iat": int(now.timestamp()),
            "exp": int((now + _LASTS).timestamp()),
        }
        signed = f"{_HEADER}.{encoded(json.dumps(claims).encode())}"
        return f"{signed}.{encoded(self._opened().sign(signed.encode()).signature)}"

    def check(self, token: str) -> bool:
        """Whether this key signed it."""
        signed, _, signature = token.rpartition(".")
        try:
            self._opened().verify_key.verify(signed.encode(), _decoded(signature))
        except BadSignatureError, ValueError:
            return False
        return True

    def _opened(self) -> SigningKey:
        if self._key is None:
            raise EgressUnavailableError
        return self._key


def _decoded(part: str) -> bytes:
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))
