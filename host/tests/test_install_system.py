"""The layout on a real file system: `jess layout` of a new release, as the updater runs it, and its secrets."""

import os
import shlex
import stat
import sys
from pathlib import Path

import pytest
from jess_host.install import host_tools
from jess_host.install.system import SystemMachine
from jess_host.update.system import SystemInstance

# The host tools of a release whose layout, owned by the test's user, has a folder and a secret more than the server
NEW_TOOLS = """
import os, sys
from jess_host import cli
from jess_host.install import apparmor, layout

me = os.getuid(), os.getgid()
layout.account = lambda machine: []
apparmor.actions = lambda machine: []
layout.FOLDERS = tuple(layout.Spec(name, *me, 0o700) for name in ("data", "config", "config/secrets", "vault"))
layout.SECRETS = tuple(layout.Spec(f"config/secrets/{name}", *me, 0o400) for name in ("old", "new"))
sys.exit(cli.main())
"""


def test_the_new_release_s_host_tools_create_what_its_layout_adds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(host_tools, "HOST_TOOLS", tmp_path / "opt é")
    command = host_tools.executable("0.2.0")
    command.parent.mkdir(parents=True)
    script = tmp_path / "tools.py"
    script.write_text(NEW_TOOLS, encoding="utf-8")
    command.write_text(f'#!/bin/sh\nexec {shlex.join([sys.executable, str(script)])} "$@"\n', encoding="utf-8")
    command.chmod(0o755)
    root = tmp_path / "srv jess é"
    for name in ("data", "config", "config/secrets"):
        (root / name).mkdir(parents=True, mode=0o700)
    (root / "data" / "note").write_text("kept", encoding="utf-8")
    (root / "config" / "secrets" / "old").write_text("the old value", encoding="utf-8")
    (root / "config" / "secrets" / "old").chmod(0o400)
    instance = SystemInstance(root)

    changed = instance.apply_layout("0.2.0")

    new = root / "config" / "secrets" / "new"
    assert changed == [f"Create {root / 'vault'}", f"Generate {new}"]
    assert stat.S_IMODE((root / "vault").stat().st_mode) == 0o700
    value = new.read_text(encoding="utf-8")
    assert len(value) >= 32
    assert (root / "config" / "secrets" / "old").read_text(encoding="utf-8") == "the old value"
    assert (root / "data" / "note").read_text(encoding="utf-8") == "kept"
    assert instance.apply_layout("0.2.0") == []
    assert new.read_text(encoding="utf-8") == value


def test_an_interrupted_secret_is_never_left_empty(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    secret = tmp_path / "secrets é" / "token"
    secret.parent.mkdir()

    def interrupted(_descriptor: int) -> None:
        raise KeyboardInterrupt

    def create(value: str) -> None:
        SystemMachine().create_secret(secret, value, user=os.getuid(), group=os.getgid(), mode=0o400)

    monkeypatch.setattr(os, "fsync", interrupted)
    with pytest.raises(KeyboardInterrupt):
        create("the first value")
    assert not secret.exists()
    monkeypatch.undo()

    create("the second value")
    create("a third value")

    assert secret.read_text(encoding="utf-8") == "the second value"
    assert list(secret.parent.iterdir()) == [secret]
