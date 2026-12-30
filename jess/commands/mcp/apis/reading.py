"""
Whether an operation of an API is plainly a read (tech §5.8). Anything else is an action, which asks first.

An unknown word is never taken for a harmless one. A GET is a read only when nothing about it says that it does
something, and when either its path only names things, or the API's own name for it starts with a word for reading.
"""

import re

from shared.api_contract import ApiRequest

# In a name, a title or a path: it does something
_ACTS = (
    "activate|add|approve|archive|assign|buy|cancel|clear|close|confirm|create|deactivate|delete|deploy|destroy|disable"
    "|edit|enable|erase|execute|insert|install|invite|kick|kill|launch|logout|mark|merge|modify|move|patch|pay|provision"
    "|publish|purchase|purge|put|refund|regenerate|register|reject|remove|rename|renew|reset|restart|restore|revoke"
    "|rotate|save|send|set|shutdown|start|stop|submit|subscribe|suspend|terminate|trigger|unregister|unsubscribe|update"
    "|upload|write"
)
# These also name things (`getOrderById`), so they only tell in a longer word: `transferdomains`
_MAY_ACT = "book|call|change|charge|order|post|release|reply|request|run|schedule|sync|test|transfer"
_ACTING = frozenset(_ACTS.split("|"))
# A verb with something after it that isn't the end of a noun or of a participle: `deleteusers`, not `updates`
_JOINED = re.compile(
    rf"(?:{_ACTS}|{_MAY_ACT})(?!(?:d|ed|led|e?s|[eo]?rs?|ments?|ings?|ions?|lations?|ations?|als?)$).+"
)
# `read` in a path may mark as read: /messages/{id}/read
_READING_PATH = frozenset(["browse", "describe", "export", "fetch", "find", "get", "list", "lookup", "search", "show"])
_READING = _READING_PATH | {"count", "read", "retrieve", "view"}
# Those a plural doesn't show, and those that begin as a verb does
_THINGS = frozenset(
    [
        "account",
        "address",
        "addresses",
        "all",
        "api",
        "availability",
        "balance",
        "bookmarks",
        "by",
        "calendar",
        "callbacks",
        "catalog",
        "children",
        "config",
        "contact",
        "count",
        "currency",
        "current",
        "customer",
        "data",
        "details",
        "dns",
        "domain",
        "feed",
        "health",
        "history",
        "id",
        "info",
        "inventory",
        "invoice",
        "item",
        "json",
        "latest",
        "location",
        "markets",
        "me",
        "media",
        "metadata",
        "movie",
        "movies",
        "name",
        "news",
        "of",
        "organization",
        "payment",
        "people",
        "price",
        "pricing",
        "profile",
        "project",
        "quota",
        "rest",
        "settings",
        "status",
        "summary",
        "team",
        "user",
        "v",
        "version",
        "wallet",
        "weather",
        "workspace",
    ]
)
# A parameter that says what to do: ?action=delete
_SWITCHES = frozenset(["action", "cmd", "command", "do", "method", "op", "operation", "verb"])
_WORDS = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")
_SHORTEST_PLURAL = 4


def is_plainly_a_read(request: ApiRequest, own_name: str | None, title: str) -> bool:
    """`own_name`: the API's name for it, not one made of its path. Of its title, only what says that it acts counts."""
    if request.method != "GET" or any(each.name.lower() in _SWITCHES for each in request.parameters):
        return False
    path, name = _words(re.sub(r"\{[^}]*\}", "", request.path)), _words(own_name or "")
    if not _ACTING.isdisjoint([*path, *name, *_words(title)[:1]]) or any(map(_is_joined, [*path, *name[:1]])):
        return False
    if path and all(map(_names_a_thing, path)):
        return True
    # `getFrobnicate` of /frobnicate says no more than its method and its path
    return bool(name) and name[0] in _READING and not set(name[1:]) <= {*path, *_words(request.path)}


def _words(text: str) -> list[str]:
    return [each.lower() for each in _WORDS.findall(text)]


def _is_joined(word: str) -> bool:
    return word not in _THINGS and _JOINED.fullmatch(word) is not None


def _names_a_thing(word: str) -> bool:
    plural = len(word) >= _SHORTEST_PLURAL and word.endswith("s") and not word.endswith("ss")
    return plural or word in _THINGS or word in _READING_PATH
