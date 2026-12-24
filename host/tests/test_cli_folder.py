"""`jess update` can be run from a folder it is about to replace."""

import os
from pathlib import Path

import pytest
from jess_host import cli
from jess_host.update import command


def test_update_leaves_the_folder_it_was_run_from(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = tmp_path / "config"
    config.mkdir()
    monkeypatch.chdir(config)
    ran: list[tuple[Path, Path]] = []
    monkeypatch.setattr(command, "run_update", lambda root, **_: ran.append((Path.cwd(), root)) or 0)

    assert cli.main(["update", "--rollback", "--root", os.pardir]) == 0

    [(folder, root)] = ran
    assert folder == Path(folder.anchor)
    assert root.resolve() == tmp_path.resolve()
