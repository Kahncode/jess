"""
Which addresses an action on a website may use (tech §1.4, §5.5), decided here and never by the browser or its page.

- The site's own, and those your card named: any page of them, and what is sent to them.
- Any other public one: only as a part that a page of the site asks for, such as a picture or a script. Nothing is sent
  there, and no page of it is opened or read.
- Nothing inside a network. The proxy checks that again, once a name is resolved (`deploy/egress/config.yaml`).
"""

from collections.abc import Collection
from enum import StrEnum

from jess.web.addresses import OutsideRulesError, checked
from shared.domains import registrable

# Beside the site's, so that the proxy's list holds them all (`StartEgress`)
MOST_PARTS = 60
_HTTP = 80
_WEB_PORTS = frozenset({"", "80"})


class Is(StrEnum):
    SITE = "site"
    PART = "part"
    NO = "no"


def what_is(host: str, sites: Collection[str], parts: int, *, whole: bool) -> Is:
    """
    `host`: as the proxy names it, with its port unless it is HTTPS's own. `parts`: how many others it uses already.

    `whole`: asked for as a page of its own, or to send it something.
    """
    name, _, port = host.partition(":")
    if not _is_on_the_web(name, port):
        return Is.NO
    if host in sites or (port in _WEB_PORTS and any(_same_site(name, each.partition(":")[0]) for each in sites)):
        return Is.SITE
    return Is.PART if not whole and port in _WEB_PORTS and parts < MOST_PARTS else Is.NO


def open_at_first(sites: Collection[str]) -> tuple[list[str], list[str]]:
    """
    The hosts and the domains that are the site's, as `what_is` says, for the run's list (`StartEgress`).

    All at once: a browser asks about an address before its request, and never about the one a redirect leads to.
    """
    names = {each.partition(":")[0] for each in sites}
    hosts = {*sites, *names, *(f"{each}:{_HTTP}" for each in names)}
    return sorted(hosts), sorted(filter(None, {registrable(each, private=True) for each in names}))


def _is_on_the_web(name: str, port: str) -> bool:
    try:
        checked(f"http://{name}:{port or _HTTP}/")
    except OutsideRulesError:
        return False
    return True


def _same_site(one: str, other: str) -> bool:
    """Of one owner: two sites of one hosting company are not."""
    mine = registrable(one, private=True)
    return one == other or (mine is not None and mine == registrable(other, private=True))
