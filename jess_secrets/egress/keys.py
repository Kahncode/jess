"""
The keys of the way out of the sandbox, made on the server by a one-shot step before `secrets` and the proxy start.

Three folders, each mounted by the one container that needs it:

- the proxy's: its certificate authority, with which it opens the runs' TLS, and the public half of the key below;
- `secrets`': the key it signs the runs' tokens with;
- the sandbox's: the authority's certificate alone, which its runs trust.
"""

import base64
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.x509.oid import NameOID

from jess_secrets.key_file import read_key, replace_key

CA_KEY, CA_CERTIFICATE, TOKENS_PUBLIC, TOKENS_KEY = "ca.key", "ca.crt", "run-tokens.pub", "signing.key"
_LASTS = timedelta(days=3650)
_RENEW_BEFORE = timedelta(days=60)
_PEM = serialization.Encoding.PEM


def create_keys(proxy: Path, tokens: Path, sandbox: Path) -> None:
    """
    Make what is missing, and an authority about to expire again. Every public half is written anew from its key.

    Raises `KeyFileError` when the signing key is there and fails its checks.
    """
    certificate = _authority(proxy)
    _write(sandbox / CA_CERTIFICATE, certificate, 0o444)
    signing = read_key(tokens / TOKENS_KEY)
    if signing is None:
        signing = Ed25519PrivateKey.generate().private_bytes_raw()
        replace_key(tokens / TOKENS_KEY, signing)
    public = Ed25519PrivateKey.from_private_bytes(signing).public_key()
    _write(proxy / TOKENS_PUBLIC, public.public_bytes(_PEM, serialization.PublicFormat.SubjectPublicKeyInfo), 0o400)


def _authority(folder: Path) -> bytes:
    """The certificate, of an authority made again when a file is missing, doesn't fit the other or nearly expired."""
    try:
        key = serialization.load_pem_private_key((folder / CA_KEY).read_bytes(), password=None)
        written = (folder / CA_CERTIFICATE).read_bytes()
        certificate = x509.load_pem_x509_certificate(written)
    except OSError, ValueError, TypeError:
        return _new_authority(folder)
    expired = certificate.not_valid_after_utc - _RENEW_BEFORE < datetime.now(UTC)
    if expired or certificate.public_key() != key.public_key():
        return _new_authority(folder)
    return written


def _new_authority(folder: Path) -> bytes:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Jess's sandbox proxy, this server only")])
    now = datetime.now(UTC)
    usage = dict.fromkeys(
        (
            "content_commitment",
            "key_encipherment",
            "data_encipherment",
            "key_agreement",
            "encipher_only",
            "decipher_only",
        ),
        False,
    )
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + _LASTS)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=True, key_cert_sign=True, crl_sign=True, **usage), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
        .public_bytes(_PEM)
    )
    private = key.private_bytes(_PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    _write(folder / CA_KEY, private, 0o400)
    _write(folder / CA_CERTIFICATE, certificate, 0o400)
    return certificate


def _write(path: Path, content: bytes, mode: int) -> None:
    """In the file's place at once, with its mode from the start."""
    draft = path.with_name(f"{path.name}.new")
    draft.unlink(missing_ok=True)
    created = os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(created, "wb") as file:
        file.write(content)
        file.flush()
        os.fchmod(file.fileno(), mode)
        os.fsync(file.fileno())
    draft.replace(path)


def encoded(part: bytes) -> str:
    """Base64 for a token's parts: URL-safe, without padding."""
    return base64.urlsafe_b64encode(part).rstrip(b"=").decode()
