"""
One script of the library, run for real in the sandbox: `.library/given.json` in, `.library/answer.json` out.

With `alone`, nothing else goes back: a reader's file may be large.

When the script breaks, `.library/broke.json` says where, for the run that mends it: the kind of the error and the lines
it went through, without the error's own words, which may be someone else's.
"""

import importlib
import json
import shutil
import sys
import traceback
from pathlib import Path

_FOLDER = Path(".library")
_BAD_INPUT = 65
# As in `library/jess.py`, for a script that doesn't import it
_REACHES = frozenset({"socket.connect", "subprocess.Popen", "os.exec", "os.fork", "os.forkpty", "os.posix_spawn"})
_reached: list[str] = []


def _watch(event: str, _: object) -> None:
    if event in _REACHES and not _reached:
        _reached.append(event)


def _say_where(error: Exception) -> None:
    root = _FOLDER.absolute()
    places = [
        (Path(each.filename).relative_to(root).as_posix(), each.lineno)
        for each in traceback.extract_tb(error.__traceback__)
        if Path(each.filename).is_relative_to(root / "library")
    ]
    wrong = []
    if type(error).__name__ == "ValidationError" and hasattr(error, "errors"):
        found = error.errors(include_url=False, include_context=False, include_input=False)  # pyright: ignore[reportAttributeAccessIssue]
        wrong = [{"at": each["loc"], "type": each["type"]} for each in found[:100]]
    # Its own word for it leaves out what the script did in `once`
    toolbox = sys.modules.get("library.jess")
    reached = bool(_reached) if toolbox is None else toolbox._reached.is_set()  # noqa: SLF001
    said = {"error": type(error).__name__, "places": places[-100:], "wrong": wrong, "reached": reached}
    (_FOLDER / "broke.json").write_text(json.dumps(said), encoding="utf-8")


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
    sys.addaudithook(_watch)
    try:
        return _answer(name)
    except Exception as error:
        _say_where(error)
        raise


def _answer(name: str) -> int:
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
