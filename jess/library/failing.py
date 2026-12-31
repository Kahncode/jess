"""What went wrong in a script, in words of code alone: never the error's own, which may be those of what it read."""

import builtins
import re

from jess.library.tree import Tree

# The folder the library is in, beside the script's own files
_BESIDE = ".library/"
_ERRORS = {name for name, each in vars(builtins).items() if isinstance(each, type) and issubclass(each, Exception)} | {
    "BadZipFile",
    "JSONDecodeError",
    "ParseError",
    "RefusedError",
    "ValidationError",
}
_ERROR = re.compile(r"^(?:[\w.]+\.)?(\w+)(?::|$)", re.MULTILINE | re.ASCII)


def error_told(printed: str, path: str, tree: Tree) -> str:
    """The kind of the error, of those there are, and the line of the script, as the script has it."""
    names = [each for each in _ERROR.findall(printed) if each in _ERRORS]
    said = f"It raised {names[-1]}" if names else "It failed"
    lines = tree[path].decode().splitlines()
    places = re.findall(rf'/{re.escape(_BESIDE + path)}", line (\d{{1,6}})', printed, re.ASCII)
    numbers = [number for each in places if 0 < (number := int(each)) <= len(lines)]
    return f"{said} at this line: {lines[numbers[-1] - 1].strip()}" if numbers else said
