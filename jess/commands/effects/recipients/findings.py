"""What the check of a recipient found, typed. Kept with the effect and with your yes, which was given on it."""

from datetime import date
from enum import StrEnum

from jess.commands.effects.actions import FrozenData
from shared.effect_contract import Address


class Found(StrEnum):
    """Stored: never rename one."""

    # The person named has other addresses
    OTHER_ADDRESS = "other_address"
    # Nearly the same as one you know, or at nearly the same domain
    LOOKS_LIKE = "looks_like"
    # The thread's `Reply-To`, at another domain than who wrote it
    REPLY_ELSEWHERE = "reply_elsewhere"
    FREE_MAILBOX = "free_mailbox"
    MIXED_SCRIPTS = "mixed_scripts"
    NO_MAIL = "no_mail"
    NEW_DOMAIN = "new_domain"
    # What a model said of it
    WRONG_NAME = "wrong_name"
    WRONG_COMPANY = "wrong_company"
    # A plain line each
    FIRST_TIME = "first_time"
    MAIL_UNKNOWN = "mail_unknown"
    AGE_UNKNOWN = "age_unknown"
    FIT_UNKNOWN = "fit_unknown"


PLAIN = frozenset({Found.FIRST_TIME, Found.MAIL_UNKNOWN, Found.AGE_UNKNOWN, Found.FIT_UNKNOWN})


class Said(FrozenData):
    """What was asked about an address. None: it couldn't be checked, or there was nothing to compare it with."""

    gets_mail: bool | None = None
    registered_on: date | None = None
    name_fits: bool | None = None
    company_fits: bool | None = None


class CheckedAddress(FrozenData):
    address: Address
    # Who it should be, as you know them
    person: str | None = None
    company: str | None = None
    company_domain: str | None = None
    # The one of theirs you know
    usual: str | None = None
    # The known one it looks like
    like: str | None = None
    # Who wrote what this answers, when the answer goes elsewhere
    sender: str | None = None
    found: tuple[Found, ...]
    said: Said = Said()

    @property
    def large(self) -> bool:
        return any(each not in PLAIN for each in self.found)


def first_large(checked: tuple[CheckedAddress, ...]) -> CheckedAddress | None:
    """The one the card is about: against an address you know first, as it shows what to compare."""
    large = [each for each in checked if each.large]
    return min(large, key=lambda each: each.usual is None, default=None)
