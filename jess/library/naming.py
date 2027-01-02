"""What a change is about, by the paths of its files: the scripts and the skill it changes, by their names."""

from jess.library.tree import is_script, is_test, module_of, script_name

_NAMED_AT_MOST = 3


def named(paths: list[str]) -> str:
    """What a change is about, as its summary says it: a script or a skill, by its name."""
    names = dict.fromkeys(
        path.split("/")[1] if path.startswith("prose/") else path.rpartition("/")[2].removesuffix(".py")
        for path in paths
        if not is_test(path)
    )
    said = list(names) or [path.rpartition("/")[2] for path in paths]
    more = len(said) - _NAMED_AT_MOST
    return ", ".join(said[:_NAMED_AT_MOST]) + (f" and {more} more" if more > 0 else "")


def names_of(paths: list[str]) -> list[str]:
    """The scripts and the skill among them. Empty: only what scripts share."""
    of = [path.split("/")[1] if path.startswith("prose/") else module_of(path) for path in paths]
    return list(dict.fromkeys(script_name(each) for each in of if "/" not in each or is_script(each)))


def title_of(name: str) -> str:
    """A name as you read it: "Write a quote" for "write-a-quote", "Invoice check" for "invoice_check"."""
    words = name.replace("-", " ").replace("_", " ").strip()
    return words[:1].upper() + words[1:]
