"""The folder of the stack that runs from the sources: prepared again, it keeps the home route on."""

import stat
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import stack


def test_preparing_again_keeps_the_home_route_and_writes_the_rest_anew(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(stack, "load_profile", lambda: None)
    env = stack.prepare(tmp_path / "jess", "jess:one")
    assert "COMPOSE_PROFILES" not in env.read_text(encoding="utf-8")
    assert stat.S_IMODE((tmp_path / "jess" / "state" / "home-exit").stat().st_mode) == 0o700

    with env.open("a", encoding="utf-8") as file:
        file.write("COMPOSE_PROFILES=home-route\n")
    stack.prepare(tmp_path / "jess", "jess:two")

    lines = env.read_text(encoding="utf-8").splitlines()
    assert "JESS_IMAGE=jess:two" in lines
    assert lines.count("COMPOSE_PROFILES=home-route") == 1
