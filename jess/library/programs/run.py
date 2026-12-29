"""One script of the library, run for real in the sandbox: `.library/given.json` in, `.library/answer.json` out."""

import importlib
import sys
from pathlib import Path

_FOLDER = Path(".library")
_BAD_INPUT = 65


def main(name: str) -> int:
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
    sys.exit(main(sys.argv[1]))
