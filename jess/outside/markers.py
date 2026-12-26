"""
The marks around someone else's words in what a model reads (tech §1.3, D35).

    <<outside 5f0c…>>their words<<end outside 5f0c…>>

The id is random, one for each run. No angle bracket is left inside, so nothing there can close the marks, open others, or
write a model's special token (`<|im_start|>`, `</s>`). It is a hint to the model: the boundary is taint and approvals.
"""

import re
import secrets
import unicodedata

_MARK = re.compile(r"<<(?:end )?outside ([0-9a-f]{16})>>")
_OPENED = re.compile(r"<<outside ([0-9a-f]{16})>>")
# The start of a mark that a cut left
_CUT = re.compile(r"<{1,2}(?:[eo][a-z ]*(?:[0-9a-f]{1,16}>?)?)?$")
# All that looks like an angle bracket, once NFKC made the full-width and small ones plain
_LEFT = "<‹〈⟨❬❮❰⧼˂ᐸ⋖≺ᚲ"  # noqa: RUF001 - they are the look-alikes
_RIGHT = ">›〉⟩❭❯❱⧽˃ᐳ⋗≻"  # noqa: RUF001 - as above
_DOUBLE = "«»《》⟪⟫≪≫⋘⋙⪡⪢"
_SAFE = str.maketrans(dict.fromkeys(_LEFT, "\u2039") | dict.fromkeys(_RIGHT, "\u203a") | dict.fromkeys(_DOUBLE, '"'))
# The tokens some models write in square brackets: [INST], [/INST], [TOOL_CALLS]
_BRACKETED = re.compile(r"\[(\s*/?\s*[A-Z][A-Z_ ]+/?\s*)\]")
_KEPT = "\n\t"


def new_mark() -> str:
    return secrets.token_hex(8)


def neutral(text: str) -> str:
    """The words, with nothing left that a model could take for a mark or a special token."""
    plain = unicodedata.normalize("NFKC", text.replace("\r\n", "\n"))
    # Invisible and control characters, which hide text or split a token
    seen = "".join(
        each for each in plain if each in _KEPT or unicodedata.category(each) not in {"Cc", "Cf", "Co", "Cs"}
    )
    return _BRACKETED.sub(r"(\1)", seen.translate(_SAFE))


def marked(text: str, mark: str) -> str:
    return f"<<outside {mark}>>{neutral(text)}<<end outside {mark}>>"


def unmarked[T](value: T) -> T:
    """Without the marks, in every text of it: for what a model wrote and copied them into."""
    if isinstance(value, str):
        return _MARK.sub("", value)  # pyright: ignore[reportReturnType]
    if isinstance(value, dict):
        return {unmarked(key): unmarked(each) for key, each in value.items()}  # pyright: ignore[reportReturnType]
    return [unmarked(each) for each in value] if isinstance(value, list) else value  # pyright: ignore[reportReturnType]


def has_marks(text: str) -> bool:
    return _MARK.search(text) is not None


def cut(text: str, length: int) -> str:
    """Its start, its marks closed: what follows it is never taken for part of it."""
    if len(text) <= length:
        return text
    start = _CUT.sub("", text[:length])
    marks = list(_MARK.finditer(start))
    is_open = bool(marks) and _OPENED.fullmatch(marks[-1].group()) is not None
    return f"{start}<<end outside {marks[-1][1]}>>" if is_open else start


def alike(one: str, other: str) -> bool:
    """The same but for the ids of their marks, which each run has its own of."""
    return _MARK.sub("<<>>", one) == _MARK.sub("<<>>", other)
