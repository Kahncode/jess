"""
Addresses that look the same (tech §1.5): one letter from a known one, or the same once look-alike characters are one.

Two are nearly the same when one sign was added, left out, changed or moved, in the whole address or in its domain.
Pure: each address is kept by all it becomes without one of its signs, and two that share one of those are that near,
so thousands are compared at once.
"""

import unicodedata
from collections import defaultdict
from collections.abc import Iterable

# As they are read, several signs first
_READ_AS = (("rn", "m"), ("vv", "w"), ("cl", "d"))
# Digits and letters of one shape, then the Cyrillic and the Greek ones that look Latin
_SAME_SHAPE = str.maketrans(
    "01i"
    "\u0456\u0269\u0131\u0430\u0435\u043e\u0440\u0441\u0443\u0445\u0458\u0455\u0501\u051b\u051d\u04bb"
    "\u03bd\u03bf\u03b1\u03c1\u03c4\u03ba",
    "olllllaeopcyxjsdqwhvoaptk",
)


def as_read(domain: str) -> str:
    """A domain in its own letters, not as DNS writes them."""
    labels = []
    for label in domain.split("."):
        try:
            labels.append(label.encode("ascii").decode("idna") if label.startswith("xn--") else label)
        except UnicodeError:
            labels.append(label)
    return ".".join(labels)


def folded(text: str) -> str:
    """What the eye sees: without accents, look-alikes as one."""
    bare = "".join(each for each in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(each))
    for signs, one in _READ_AS:
        bare = bare.replace(signs, one)
    return bare.translate(_SAME_SHAPE)


def nearly(one: str, other: str) -> bool:
    """Whether they are one sign apart at most, once look-alikes are one."""
    return not _without_one(folded(one)).isdisjoint(_without_one(folded(other)))


def _without_one(text: str) -> set[str]:
    return {text, *(text[:at] + text[at + 1 :] for at in range(len(text)))}


class Known:
    """Known addresses, in lower case, to compare others with."""

    def __init__(self, addresses: Iterable[str] = ()) -> None:
        self._whole: dict[str, set[str]] = defaultdict(set)
        self._domains: dict[str, set[str]] = defaultdict(set)
        self._at: dict[str, set[str]] = defaultdict(set)
        for each in addresses:
            self.add(each)

    def add(self, address: str) -> None:
        name, _, domain = address.rpartition("@")
        for each in _without_one(folded(f"{name}@{as_read(domain)}")):
            self._whole[each].add(address)
        if domain not in self._at:
            for each in _without_one(folded(as_read(domain))):
                self._domains[each].add(domain)
        self._at[domain].add(address)

    def discard(self, address: str) -> None:
        """No longer known, nor is its domain when nobody else is there."""
        name, _, domain = address.rpartition("@")
        for each in _without_one(folded(f"{name}@{as_read(domain)}")):
            self._whole[each].discard(address)
        self._at[domain].discard(address)
        if not self._at[domain]:
            del self._at[domain]
            for each in _without_one(folded(as_read(domain))):
                self._domains[each].discard(domain)

    def near(self, address: str) -> set[str]:
        """
        The known ones this may be taken for, itself left out.

        A domain near a known one counts whatever the name before it, unless someone known is at that domain too.
        """
        name, _, domain = address.rpartition("@")
        found: set[str] = set()
        for each in _without_one(folded(f"{name}@{as_read(domain)}")):
            found |= self._whole.get(each, set())
        if domain not in self._at:
            for each in _without_one(folded(as_read(domain))):
                for close in self._domains.get(each, set()):
                    found |= self._at[close]
        return found - {address}
