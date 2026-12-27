"""What an address says by itself, from its domain alone. Pure."""

import unicodedata

from jess.commands.people.alike import as_read

# Where anyone can have a mailbox
FREE_MAILBOXES = frozenset(
    [
        "126.com",
        "163.com",
        "aim.com",
        "aol.com",
        "bluewin.ch",
        "cock.li",
        "duck.com",
        "email.com",
        "fastmail.com",
        "free.fr",
        "freenet.de",
        "gmail.com",
        "gmx.at",
        "gmx.ch",
        "gmx.com",
        "gmx.de",
        "gmx.net",
        "googlemail.com",
        "hey.com",
        "hotmail.be",
        "hotmail.co.uk",
        "hotmail.com",
        "hotmail.de",
        "hotmail.es",
        "hotmail.fr",
        "hotmail.it",
        "icloud.com",
        "inbox.com",
        "laposte.net",
        "libero.it",
        "live.be",
        "live.co.uk",
        "live.com",
        "live.fr",
        "live.nl",
        "mac.com",
        "mail.com",
        "mail.ru",
        "mailbox.org",
        "me.com",
        "msn.com",
        "naver.com",
        "orange.fr",
        "outlook.be",
        "outlook.com",
        "outlook.de",
        "outlook.es",
        "outlook.fr",
        "outlook.it",
        "pm.me",
        "posteo.de",
        "proton.me",
        "protonmail.com",
        "qq.com",
        "rocketmail.com",
        "seznam.cz",
        "sfr.fr",
        "skynet.be",
        "t-online.de",
        "telenet.be",
        "tuta.com",
        "tutanota.com",
        "virgilio.it",
        "wanadoo.fr",
        "web.de",
        "wp.pl",
        "yahoo.co.jp",
        "yahoo.co.uk",
        "yahoo.com",
        "yahoo.de",
        "yahoo.es",
        "yahoo.fr",
        "yahoo.it",
        "yandex.com",
        "yandex.ru",
        "ymail.com",
        "zoho.com",
    ]
)
# Written together in one language (UTS 39, highly restrictive)
_TOGETHER = (
    {"LATIN", "CJK", "HIRAGANA", "KATAKANA"},
    {"LATIN", "CJK", "HANGUL"},
    {"LATIN", "CJK", "BOPOMOFO"},
)


def domain_of(address: str) -> str:
    return address.rpartition("@")[2].lower()


def is_free_mailbox(domain: str) -> bool:
    return domain in FREE_MAILBOXES


def mixes_scripts(domain: str) -> bool:
    """Whether a part of it mixes alphabets that no language writes together: a Cyrillic letter among Latin ones."""
    return any(_mixed(label) for label in as_read(domain).split("."))


def _mixed(label: str) -> bool:
    scripts = {unicodedata.name(each, "UNKNOWN").split()[0].split("-")[0] for each in label if each.isalpha()}
    return len(scripts) > 1 and not any(scripts <= together for together in _TOGETHER)
