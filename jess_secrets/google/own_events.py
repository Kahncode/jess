"""
Writes to your own events, those Jess didn't create (tech §5.1, D119): only as an effect that your yes or a rule allows.

`jess_secrets.effects` checks that something allows the effect. Here, that the request is that very effect, and nothing
is taken at `jess`'s word: which event, which version, each value written, whose event it is and who its guests are now.
"""

from collections.abc import Callable

from jess_secrets.errors import RefusedAddressError
from jess_secrets.google.event_forms import Kept, Write
from shared.calendar_contract import WITH_GUESTS, EventChange, OwnEventAction, event_target
from shared.effect_contract import Claim, address_key

_ACTIONS = frozenset(OwnEventAction)
_TEXTS = ("title", "description", "place")


def is_own_event(effect: Claim | None) -> bool:
    return effect is not None and effect.action in _ACTIONS


def _moves(change: EventChange) -> bool:
    return change.starts is not None and change == EventChange(starts=change.starts, ends=change.ends)


def _changes(change: EventChange) -> bool:
    rewrites = any(getattr(change, name) is not None for name in _TEXTS)
    return rewrites and not change.brings_back and not change.deletes and change.busy is None


def _cancels(change: EventChange) -> bool:
    return change == EventChange(deletes=True)


# What each action may do, so that allowing one never allows another
_SHAPES: dict[OwnEventAction, Callable[[EventChange], bool]] = {
    OwnEventAction.CREATE: lambda change: not change.brings_back and not change.deletes,
    OwnEventAction.MOVE: _moves,
    OwnEventAction.MOVE_WITH_GUESTS: _moves,
    OwnEventAction.CHANGE: _changes,
    OwnEventAction.CHANGE_WITH_GUESTS: _changes,
    OwnEventAction.CANCEL: _cancels,
    OwnEventAction.CANCEL_WITH_GUESTS: _cancels,
    OwnEventAction.PUT_BACK: lambda _: True,
}


def check_named(write: Write, effect: Claim) -> None:
    """The request is the effect: this event, at this version, changed so. Raises `RefusedAddressError`."""
    action, change = OwnEventAction(effect.action), write.change
    assert write.calendar_id is not None  # noqa: S101 - a new calendar is no event
    named = event_target(write.calendar_id, write.event_id, change.starts)
    if (
        (effect.target, effect.version, effect.event) != (named, write.etag, change)
        or not _SHAPES[action](change)
        or (action is OwnEventAction.CREATE) != (write.event_id is None)
        or (action is OwnEventAction.PUT_BACK and effect.grant is None)
        or write.about_item
    ):
        raise RefusedAddressError
    if write.event_id is None:
        _check_guests(write, effect, frozenset())


def check_kept(write: Write, effect: Claim, kept: Kept) -> None:
    """The event is one you run, with the guests the effect says, and no other. Raises `RefusedAddressError`."""
    # Of a deleted date of a series, Google may say nothing but its id
    yours = kept.deleted if kept.organizer is None else kept.organizer.is_self
    if not yours or kept.is_jesss or kept.deleted != write.change.brings_back or kept.attendees_omitted:
        raise RefusedAddressError
    guests = [address_key(each.email) for each in kept.attendees if not each.is_self]
    if not all(guests):
        raise RefusedAddressError
    _check_guests(write, effect, frozenset(str(each) for each in guests))


def _check_guests(write: Write, effect: Claim, guests: frozenset[str]) -> None:
    has_guests = bool(guests)
    said = frozenset(effect.recipients), effect.reaches_others, write.emails, effect.action in WITH_GUESTS
    if said != (guests, has_guests, has_guests, has_guests):
        raise RefusedAddressError
