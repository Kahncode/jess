"""
The addresses a run may open (tech §5.4, D180): those it was given word for word, and only on the public web.

An address made up by a tricked run would carry what it knows to whoever tricked it, so no other is ever opened. The
proxy checks again where a name leads, once it is resolved (`deploy/egress/config.yaml`).
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from ipaddress import IPv4Address, ip_address
from urllib.parse import quote, urldefrag, urlsplit, urlunsplit

from jess.commands.layer import CommandError

MOST_LENGTH = 2_000
_WHOLE = re.compile(r"https?://[^\s<>\"'`\\^{|}\x00-\x1f\x7f]+", re.IGNORECASE)
# A page's link, as `read_page.py` writes it: whole, whatever it ends with
_LINKED = re.compile(r"\]\((https?://[^\s()<>]+)\)", re.IGNORECASE)
# As people write one: example.com/rates, or 192.0.2.1/rates
_BARE = re.compile(
    r"(?<![\w@./:-])(?:(?:[a-z0-9-]{1,63}\.)+[a-z]{2,63}|\d{1,3}(?:\.\d{1,3}){3})(?::\d{1,5})?"
    r"(?:[/?#][^\s<>\"'`\\^{|}]*)?",
    re.IGNORECASE,
)
_ENDS = ".,;:!?…'*_"
_PAIRS = {")": "(", "]": "["}
_PORTS = {"https": 443, "http": 80}
_HOST = re.compile(r"[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?")
# Names that lead inside a network, whoever resolves them
_INSIDE = (".local", ".localhost", ".internal", ".lan", ".home.arpa", ".ts.net")
_MOST_PORT = 65_535


class NotGivenError(CommandError):
    code = "address_not_given"

    def __init__(self) -> None:
        super().__init__(
            "This address isn't in the question, in a result or on a page you read, word for word: open only one that is"
        )


class OutsideRulesError(CommandError):
    code = "address_refused"

    def __init__(self) -> None:
        super().__init__("This address isn't a page of the public web")


@dataclass(frozen=True)
class Checked:
    address: str
    # As the way out names it: with its port, unless it is HTTPS's own
    host: str


def checked(address: str) -> Checked:
    """The address as it is asked for. Raises `OutsideRulesError` for any that isn't a public page's."""
    try:
        found = urlsplit(address)
        host = (found.hostname or "").encode("idna").decode("ascii").rstrip(".").lower()
        port = found.port or _PORTS.get(found.scheme, 0)
    except ValueError:
        raise OutsideRulesError from None
    if found.scheme not in _PORTS or "@" in found.netloc or not 0 < port <= _MOST_PORT or not _is_public(host):
        raise OutsideRulesError
    at = host if port == _PORTS[found.scheme] else f"{host}:{port}"
    path, query = quote(found.path or "/", safe="/%:@!$&'()*+,;=~-._"), quote(found.query, safe="/%:@!$&'()*+,;=~-._?")
    whole = urlunsplit((found.scheme, at, path, query, ""))
    if len(whole) > MOST_LENGTH:
        raise OutsideRulesError
    return Checked(whole, host if port == _PORTS["https"] else f"{host}:{port}")


def _is_public(host: str) -> bool:
    if not _HOST.fullmatch(host) or host.endswith(_INSIDE):
        return False
    try:
        by_number = ip_address(host)
    except ValueError:
        # A name on the web has a dot, and its last part isn't a number: 127.1 is another way to write an address
        return "." in host and not host.rpartition(".")[2][0].isdigit()
    return isinstance(by_number, IPv4Address) and by_number.is_global


def same(address: str) -> str:
    """Without the place on the page, which is never sent."""
    return urldefrag(address.strip()).url


def addresses_in(text: str, *, bare: bool = False) -> set[str]:
    """Those written in it. `bare`: also those without https://, as people write them."""
    found = {same(each) for each in _LINKED.findall(text)}
    found |= {same(_trimmed(each.group())) for each in _WHOLE.finditer(_LINKED.sub("] ", text))}
    return found | {same(each) for each in bare_in(text)} if bare else found


def bare_in(text: str) -> set[str]:
    """Those written without https://, which they are given here, with the place on the page."""
    without = _WHOLE.sub(" ", _LINKED.sub("] ", text))
    return {f"https://{_trimmed(each.group())}" for each in _BARE.finditer(without)}


def _trimmed(address: str) -> str:
    """Without what ends the sentence, or the parenthesis, that it is in."""
    while address and (address[-1] in _ENDS or _closes(address)):
        address = address[:-1]
    return address


def _closes(address: str) -> bool:
    opens = _PAIRS.get(address[-1])
    return opens is not None and address.count(address[-1]) > address.count(opens)


def spellings(address: str) -> Iterator[str]:
    """The ways a model may write one it was given: as it was, or with the / that a host alone has."""
    yield address
    found = urlsplit(address)
    if found.path in {"", "/"} and not found.query:
        yield f"{found.scheme}://{found.netloc}"
        yield f"{found.scheme}://{found.netloc}/"
