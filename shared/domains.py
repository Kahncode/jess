"""
Domain names: how one is written in DNS, and which part of it someone registered.

The registrable part comes from the public suffix list (`public_suffix_list.dat`, Mozilla's, kept as it is published):
`mail.contoso.co.uk` is part of `contoso.co.uk`. To renew it, save https://publicsuffix.org/list/public_suffix_list.dat
over the file.
"""

import re
from functools import cache
from pathlib import Path

_LIST = Path(__file__).with_name("public_suffix_list.dat")
_PRIVATE = "===BEGIN PRIVATE DOMAINS==="
_LABEL = re.compile(r"(?!-)[a-z0-9_-]{1,63}(?<!-)")
_LONGEST = 253
# Names that aren't on the web: a server must not send Jess to one, nor you by mistake
_NOT_PUBLIC = (".ts.net", ".local", ".internal", ".localhost", ".lan", ".home.arpa")
# IDNA 2003, which Python has, writes these as other letters: another domain than the one meant
_WRITTEN_OTHERWISE = frozenset("\u00df\u03c2\u200c\u200d")


def in_dns(domain: str) -> str | None:
    """As DNS has it, `xn--…` for other letters than Latin ones. None: it isn't the name of a domain."""
    if not _WRITTEN_OTHERWISE.isdisjoint(domain):
        return None
    try:
        name = domain.strip().rstrip(".").lower().encode("idna").decode("ascii").lower()
    except UnicodeError:
        return None
    labels = name.split(".")
    named = len(labels) > 1 and not labels[-1].isdigit() and all(_LABEL.fullmatch(each) for each in labels)
    return name if named and len(name) <= _LONGEST else None


def is_public(host: str) -> bool:
    """Whether this host is a name on the web, and not an address, a container or a machine of yours."""
    name = in_dns(host.partition(":")[0])
    return name is not None and not name.endswith(_NOT_PUBLIC)


def registrable(domain: str, *, private: bool = False) -> str | None:
    """
    The part someone registered, as DNS has it. None: it is a public suffix itself, or no domain.

    `private`: also as companies share out names under their own domain, so two sites of one host are two owners.
    """
    if (name := in_dns(domain)) is None:
        return None
    labels, rules = name.split("."), _rules(private=private)
    length = 1
    for start in range(len(labels)):
        rest = labels[start:]
        if f"!{'.'.join(rest)}" in rules:
            length = len(rest) - 1
            break
        if ".".join(rest) in rules or ".".join(["*", *rest[1:]]) in rules:
            length = len(rest)
            break
    return ".".join(labels[-length - 1 :]) if len(labels) > length else None


@cache
def _rules(*, private: bool) -> frozenset[str]:
    text = _LIST.read_text(encoding="utf-8")
    if not private:
        text = text.partition(_PRIVATE)[0]
    lines = (line.split()[0] for line in text.splitlines() if line.strip() and not line.startswith("//"))
    return frozenset(_in_dns(each) for each in lines)


def _in_dns(rule: str) -> str:
    sign = next((each for each in ("!", "*.") if rule.startswith(each)), "")
    return sign + rule.removeprefix(sign).encode("idna").decode("ascii")
