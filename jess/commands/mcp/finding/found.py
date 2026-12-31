"""
What a researcher wrote down of how a service connects (tech §5.2), and what code keeps of it.

A page can lie about where a service is, and so can a draft of it. The address, or the package, must be on the page it is
said to come from, word for word, and that page must have been read. Then code compares whose each is: the domains of
the page, of the address and of what a package reaches, and of the service's own site as the researcher gives it. One
that differs is a warning, never a refusal: services are often hosted by someone else.
"""

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from enum import StrEnum
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, ValidationError

from jess.commands.mcp.local import configuration
from jess.commands.mcp.local.configuration import read_configuration
from jess.commands.mcp.local.taken import CannotRun, Ecosystem, NotAConfigurationError
from jess.commands.mcp.new_domains import NewDomain
from jess.commands.mcp.pins import one_line
from jess.db.plain import plain
from jess.web.addresses import OutsideRulesError, addresses_in, checked, same, spellings
from shared.addresses import https_address
from shared.domains import in_dns, is_public, registrable
from shared.mcp_contract import MOST_HOSTS, MOST_KEYS, Variable, Way

MOST_OPTIONS = 5
_NAME = 60
_Text = Annotated[str, StringConstraints(max_length=2_000)]
_Word = Annotated[str, StringConstraints(max_length=300)]
_VARIABLE = TypeAdapter(Variable)


class DraftedConnection(BaseModel):
    """What the model writes of one, all of it from the pages it opened."""

    name: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    # Why this one, for what was asked
    why: Annotated[str, StringConstraints(max_length=600)] = ""
    # `server`: an MCP server on the web. `package`: an MCP server that is run. `api`: neither, but it has an API
    kind: Literal["server", "package", "api"]
    # The page that says how it connects, one you opened
    page: _Text
    # The domain of the service's own site
    site: _Word
    # Of the server, or of the API's description or documentation
    address: _Text = ""
    # What starts the package, as the page has it: a command and its arguments
    command: _Word = ""
    arguments: Annotated[list[_Word], Field(max_length=50)] = []
    # The names of its variables that hold a key, and the hosts it reaches
    keys: Annotated[list[_Word], Field(max_length=MOST_KEYS)] = []
    hosts: Annotated[list[_Word], Field(max_length=MOST_HOSTS)] = []
    # It gives access to many services at once, through whoever runs it
    gateway: bool = False


class DraftedConnections(BaseModel):
    # The best first
    options: Annotated[list[DraftedConnection], Field(max_length=MOST_OPTIONS)]
    # When there is none: why, in a sentence
    nothing: Annotated[str, StringConstraints(max_length=300)] = ""


class _Kept(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class FoundPackage(_Kept):
    """What would run in the sandbox, once you accepted a version of it."""

    ecosystem: Ecosystem
    name: str
    # With a version, if the page names one
    asked: str
    program: str | None = None
    arguments: tuple[str, ...] = ()
    variables: dict[str, str] = Field(default_factory=dict)
    # The names of those that hold a key
    keys: tuple[str, ...] = ()
    hosts: tuple[str, ...] = ()


class Found(_Kept):
    """One way to connect what you asked for, as code checked it."""

    kind: Literal["server", "package", "api"]
    # As the service calls itself, and why this one: the researcher's words, from someone else's pages
    name: str
    why: str = ""
    # The page that says so. None: you gave it yourself
    page: str | None = None
    # Of a server; of an API, where it is described
    address: str | None = None
    package: FoundPackage | None = None
    # How a server lets Jess in, the best first
    ways: tuple[Way, ...] = ()
    # Whose site it is: the domain of its address, or of its page for a package
    run_by: str | None = None
    # Those that aren't the page's own: of its address, of what it reaches, of the service's own site
    other_domains: tuple[str, ...] = ()
    # Registered in the last 30 days, and those that couldn't be checked
    new_domains: tuple[NewDomain, ...] = ()
    unchecked_domains: tuple[str, ...] = ()
    # A third party sees all that goes through it, your sign-ins included
    gateway: bool = False

    def matter(self) -> str:
        """
        What tells it from another, however it was found: so that it is proposed once.

        One package can start many servers, told apart by its arguments alone.
        """
        its = self.package
        said = [self.address] if its is None else [its.ecosystem, its.name, its.program, *its.arguments]
        return f"{self.kind}:{hashlib.sha256(json.dumps(said).encode()).hexdigest()}"

    def hosts(self) -> list[str]:
        """All whose age matters."""
        said = [_host(self.page), _host(self.address), *(self.package.hosts if self.package else ())]
        return [each for each in said if each]


class Kept(BaseModel):
    """What is left of a draft. Each refusal says why one isn't in it."""

    options: list[Found]
    refused: list[str]


class _Why(StrEnum):
    UNREAD = "I didn't read the page it is said to come from"
    NOT_ON_PAGE = "Its address isn't on the page it is said to come from"
    NOT_CALLED = "Its address isn't one I can call"
    NOT_STARTED = "I can't tell what it runs"
    NO_PACKAGE = "Its package isn't on the page it is said to come from"


class _RefusedError(Exception):
    """Why a draft isn't kept, for you."""


def kept_of(draft: DraftedConnections, pages: Mapping[str, str]) -> Kept:
    """`pages`: the text of each page it read, by every address it was asked by."""
    options, refused = list[Found](), list[str]()
    for each in draft.options:
        try:
            options.append(_checked(each, pages))
        except _RefusedError as error:
            refused.append(str(error))
    if not options and not refused and draft.nothing:
        refused.append(plain(draft.nothing))
    return Kept(options=options, refused=refused)


def of_address(address: str, ways: Iterable[Way]) -> Found:
    """A server at an address you gave yourself: it is named after its site until you call it otherwise."""
    run_by = _owner(_host(address))
    return Found(kind="server", name=run_by[:_NAME], address=address, ways=tuple(ways), run_by=run_by)


def _checked(draft: DraftedConnection, pages: Mapping[str, str]) -> Found:
    name = one_line(plain(draft.name))[:_NAME]
    if (text := _page(draft.page, pages)) is None or not name:
        raise _RefusedError(_Why.UNREAD)
    page = checked(same(draft.page)).address
    found = Found(kind=draft.kind, name=name, why=plain(draft.why).strip(), page=page, gateway=draft.gateway)
    if draft.kind == "package":
        package = _package(draft, text, pages.values())
        found = found.model_copy(update={"package": package, "run_by": _owner(_host(page))})
    else:
        address = _address(draft, text)
        found = found.model_copy(update={"address": address, "run_by": _owner(_host(address))})
    ours = _owner(_host(page))
    its = [_owner(each) for each in found.hosts()] + [_owner(_site(draft.site))]
    return found.model_copy(update={"other_domains": tuple(sorted({each for each in its if each} - {ours}))})


def _page(address: str, pages: Mapping[str, str]) -> str | None:
    try:
        return pages.get(checked(same(address)).address)
    except OutsideRulesError:
        return None


def _address(draft: DraftedConnection, text: str) -> str:
    """As it will be called. On the page word for word; an API's may be the page itself."""
    said = same(draft.address)
    said = said if "://" in said else f"https://{said}"
    on_it = not addresses_in(text, bare=True).isdisjoint(spellings(said))
    if not on_it and not (draft.kind == "api" and said == same(draft.page)):
        raise _RefusedError(_Why.NOT_ON_PAGE)
    try:
        # Only on the public web, whoever wrote it
        where = checked(said).address
        return where if draft.kind == "api" else str(https_address(where)[0])
    except OutsideRulesError, ValueError:
        raise _RefusedError(_Why.NOT_CALLED) from None


def _package(draft: DraftedConnection, text: str, texts: Iterable[str]) -> FoundPackage:
    """Read as a pasted configuration is: what runs is the package, never the command."""
    said = json.dumps({"command": draft.command, "args": draft.arguments})
    try:
        [read] = read_configuration(said)
    except NotAConfigurationError:
        raise _RefusedError(_Why.NOT_STARTED) from None
    if isinstance(read, configuration.Refused):
        raise _RefusedError(_CANNOT[read.why])
    if not isinstance(read, configuration.Found) or not _says_package(text, read):
        raise _RefusedError(_Why.NO_PACKAGE)
    texts = tuple(texts)
    hosts = [
        host for each in draft.hosts if (host := in_dns(_site(each))) and is_public(host) and _says(texts, _site(each))
    ]
    keys = [each for each in draft.keys if _is_variable(each) and _says(texts, each)]
    return FoundPackage(
        ecosystem=read.ecosystem,
        name=read.package,
        asked=read.asked,
        program=read.program,
        arguments=read.arguments,
        keys=tuple(dict.fromkeys(keys)),
        hosts=tuple(dict.fromkeys([*read.hosts, *hosts]))[:MOST_HOSTS],
    )


_CANNOT = {
    CannotRun.ON_THE_WEB: _Why.NOT_CALLED.value,
    CannotRun.YOUR_FILES: "It needs files, apps or a program of your computer, which I can't reach",
    CannotRun.DOCKER: "It needs Docker, which I never give to what I run",
    CannotRun.UNKNOWN_COMMAND: "I don't know how to start it",
    CannotRun.KEY_IN_COMMAND: "It takes its key in its command, where I can't keep it from the program",
    CannotRun.TOO_MANY: "It has more options than I take",
}


def _says_package(text: str, read: configuration.Found) -> bool:
    # The same package, however its separators are written: Python's index takes them all
    between = r"[-_.]+" if read.ecosystem == "python" else None
    name = between.join(map(re.escape, re.split(r"[-_.]+", read.package))) if between else re.escape(read.package)
    return re.search(rf"(?<![\w@/.-]){name}(?![\w/-]|\.\w)", text, re.IGNORECASE) is not None


def _says(texts: Iterable[str], word: str) -> bool:
    whole = re.compile(rf"(?<![\w.-]){re.escape(word)}(?![\w-]|\.\w)", re.IGNORECASE)
    return any(whole.search(each) for each in texts)


def _is_variable(name: str) -> bool:
    try:
        _VARIABLE.validate_python(name)
    except ValidationError:
        return False
    return True


def _site(said: str) -> str:
    """The host in it, however it was written."""
    return said.strip().partition("://")[2].partition("/")[0] or said.strip().partition("/")[0]


def _host(address: str | None) -> str:
    return (urlsplit(address).hostname or "") if address else ""


def _owner(host: str) -> str:
    """Whose it is: the part someone registered. As companies share out names under theirs, two of them are two owners."""
    return registrable(host, private=True) or host.lower()
