"""`jess --version`: the release the host tools came from."""

import sys

import pytest
from jess_host import cli
from jess_host.install import host_tools


def test_installed_host_tools_name_their_release(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "prefix", str(host_tools.executable("0.4.0").parent.parent))

    with pytest.raises(SystemExit):
        cli.main(["--version"])

    assert capsys.readouterr().out == "jess 0.4.0\n"
