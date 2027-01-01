"""The model benchmark's cases of work to offer: how code judges an answer, and that the look's own call runs."""

import sys
from pathlib import Path

import httpx2
import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from model_benchmark import KEY, main

from tests.fake_openrouter import KEY as ACCEPTED
from tests.fake_openrouter import LARGE, FakeOpenRouter, calls

NEW = {"name": "compare plans", "belongs": "Phone plans"}


@pytest.mark.parametrize(
    ("offer", "expects", "why"),
    [
        (None, "nothing", ""),
        (None, "K1", "offers nothing"),
        ({"does": "compare plans", "kind": "K1"}, "K1", ""),
        ({"does": "compare plans", "new_kind": NEW}, "K1", "its kind is new, not K1"),
        ({"does": "compare plans", "kind": "K1"}, "nothing", 'offers to "compare plans"'),
    ],
)
def test_an_offer_is_judged_by_its_kind(  # noqa: PLR0913, PLR0917 - fixtures, and a case
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    offer: dict[str, object] | None,
    expects: str,
    why: str,
) -> None:
    monkeypatch.setenv(KEY, ACCEPTED)
    asked = (
        f"{{name: plan, language: en, title: Pick a plan, kinds: {{K1: {{name: compare offers}}}}, expects: {expects}}}"
    )
    (tmp_path / "offers.yaml").write_text(f"cases:\n  - {asked}\n", encoding="utf-8")
    fake = FakeOpenRouter()
    fake.answers = [calls("final_result", offer=offer)]

    assert main(["--models", LARGE, "--job", "offers"], outside=httpx2.MockTransport(fake), folder=tmp_path) == 0

    table = capsys.readouterr().out
    assert ("1 of 1" in table) is not bool(why)
    assert why in table
