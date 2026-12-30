"""What a researcher's run holds while it works (tech §5.4): the addresses it was given, and the pages it read."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class PageRead:
    # Where it was, once its redirects were followed
    address: str
    title: str
    text: str


@dataclass
class OnTheWeb:
    # Word for word, from the question, a result or a page of this run: it opens no other
    given: set[str] = field(default_factory=set)
    # By each address it was asked by
    read: dict[str, PageRead] = field(default_factory=dict)
    # What couldn't be read, with why
    unread: dict[str, str] = field(default_factory=dict)
    # Searches that were answered, and those that failed
    searched: int = 0
    refused: int = 0
    # Going out from the server: the sites that answered, those of them that refused, and whether no engine answered
    answered_direct: set[str] = field(default_factory=set)
    refused_direct: set[str] = field(default_factory=set)
    engines_refused_direct: bool = False
