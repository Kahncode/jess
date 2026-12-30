"""What a script may say it needs of the package index, and which locks are refused (D163)."""

import pytest

from jess.commands.library import published
from jess.commands.library.published import (
    BadLockError,
    BadRequirementError,
    PackageRefusedError,
    TooNewError,
    judge,
    name_of,
)
from jess.library.tree import LOCK, Tree
from tests.fake_index import ADDRESS


@pytest.mark.parametrize(
    "said",
    [
        "rates @ https://example.com/rates.whl",
        "git+https://example.com/rates",
        "../rates",
        "rates; python_version > '3'",
        'rates",\n"other',
        "rates --index-url https://example.com",
        "-r other.txt",
        "",
    ],
)
def test_a_need_is_a_name_and_versions_alone(said: str) -> None:
    with pytest.raises(BadRequirementError):
        name_of(said)


def test_a_need_may_have_extras_and_versions() -> None:
    assert name_of("Rates_Of.Day[fast,small]>=1.2,<2.0") == "rates-of-day"


_SHA = "a" * 64
_OLD, _NEW = "2026-01-01T00:00:00Z", "2099-01-01T00:00:00Z"


def _lock(source: str = f'{{ registry = "{ADDRESS}/simple" }}', digest: str = f', hash = "sha256:{_SHA}"') -> Tree:
    entries = f"""[[package]]
name = "library"
version = "0"
source = {{ virtual = "." }}
dependencies = [{{ name = "rates" }}]

[[package]]
name = "rates"
version = "1.0"
source = {source}
wheels = [{{ url = "{ADDRESS}/files/rates.whl"{digest} }}]
"""
    return {LOCK: entries.encode()}


def _said(sha256: str = _SHA, uploaded: str = _OLD) -> bytes:
    files = f'[{{"sha256": "{sha256}", "uploaded": "{uploaded}"}}]'
    return f'[{{"name": "rates", "version": "1.0", "files": {files}, "vulnerabilities": []}}]'.encode()


@pytest.mark.parametrize(
    ("tree", "report", "refused"),
    [
        (_lock('{ git = "https://example.com/rates" }'), _said(), BadLockError),
        (_lock('{ registry = "https://other.example.com/simple" }'), _said(), BadLockError),
        (_lock(digest=""), _said(), BadLockError),
        (_lock(), _said(sha256="b" * 64), BadLockError),
        # Whatever uv was told
        (_lock(), _said(uploaded=_NEW), TooNewError),
        (_lock(), b"[]", PackageRefusedError),
        (_lock(), b"", PackageRefusedError),
        ({LOCK: b"version = 1"}, _said(), BadLockError),
        (_lock(), _said(), None),
    ],
)
def test_what_can_t_be_told_of_a_lock_refuses_it(
    monkeypatch: pytest.MonkeyPatch, tree: Tree, report: bytes, refused: type[PackageRefusedError] | None
) -> None:
    monkeypatch.setattr(published, "INDEX", ADDRESS)
    now = published.datetime.fromisoformat("2026-12-28T00:00:00Z")
    if refused is None:
        judge(tree, report, now)
        return
    with pytest.raises(refused):
        judge(tree, report, now)
