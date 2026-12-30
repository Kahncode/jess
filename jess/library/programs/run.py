"""
One script of the library, run for real in the sandbox: `.library/given.json` in, `.library/answer.json` out.

With `alone`, nothing else goes back: a reader's file may be large.
"""

import importlib
import shutil
import sys
from pathlib import Path

_FOLDER = Path(".library")
_BAD_INPUT = 65


def main(name: str, alone: str = "") -> int:
    try:
        return _run(name)
    finally:
        if alone:
            _leave_the_answer()


def _leave_the_answer() -> None:
    answer = _FOLDER / "answer.json"
    said = answer.read_bytes() if answer.is_file() else None
    for each in Path().iterdir():
        shutil.rmtree(each, ignore_errors=True) if each.is_dir() else each.unlink()
    if said is not None:
        _FOLDER.mkdir(exist_ok=True)
        answer.write_bytes(said)


def _run(name: str) -> int:
    sys.path[:0] = [str(_FOLDER.absolute()), str((_FOLDER / "packages").absolute())]
    from pydantic import ValidationError  # noqa: PLC0415 - the library's own, when it has one

    script = importlib.import_module(f"library.scripts.{name}")
    try:
        given = script.Given.model_validate_json((_FOLDER / "given.json").read_bytes())
    except ValidationError as error:
        sys.stderr.write(f"{error}\n")
        return _BAD_INPUT
    # Checked again: what it answers is what it says it gives
    answer = script.Answer.model_validate(script.run(given))
    (_FOLDER / "answer.json").write_text(answer.model_dump_json(), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
