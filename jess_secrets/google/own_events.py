"""
Writes to your own events, those Jess didn't create (tech §5.1, D119): only as an effect that your yes or a rule allows.

`jess_secrets.effects` checks that something allows the effect. Here, that the request is that very effect, and nothing
is taken at `jess`'s word: which event, which version, each value written, whose event it is, who its guests are now, and
whom the write adds to them or removes. A guest who stays is written back exactly as Google has them.
"""

from collections.abc import Callable

from jess_secrets.errors import RefusedAddressError
from jess_secrets.google.event_forms import Guest, Kept, Write
from shared.calendar_contract import MAIN, WITH_GUESTS, EventChange, OwnEventAction, event_target
from shared.effect_contract import Claim, address_key

_ACTIONS = frozenset(OwnEventAction)
_CREATES = frozenset({OwnEventAction.CREATE, OwnEventAction.CREATE_WITH_GUESTS, OwnEventAction.CREATE_TIME_OFF})
_TEXTS = ("title", "description", "place")


def is_own_event(effect: Claim | None) -> bool:
    return effect is not None and effect.action in _ACTIONS


def _moves(change: EventChange) -> bool:
    return change.starts is not None and change == EventChange(starts=change.starts, ends=change.ends)


def _changes(change: EventChange) -> bool:
    rewrites = any(getattr(change, name) is not None for name in _TEXTS)
    return rewrites and not change.brings_back and not change.deletes and change.busy is None and not _invites(change)


def _invites(change: EventChange) -> bool:
    return bool(change.adds_guests or change.removes_guests)


def _creates(change: EventChange) -> bool:
    return not (change.brings_back or change.deletes or change.removes_guests or change.out_of_office)


def _takes_time_off(change: EventChange) -> bool:
    """Out of office at times, or an ordinary event on whole days."""
    on_days = change.starts is not None and change.starts.on is not None
    ordinary = change.model_copy(update={"out_of_office": False})
    return _creates(ordinary) and not _invites(change) and change.out_of_office != on_days


def _adds(change: EventChange) -> bool:
    return bool(change.adds_guests) and change == EventChange(adds_guests=change.adds_guests)


def _removes(change: EventChange) -> bool:
    return bool(change.removes_guests) and change == EventChange(removes_guests=change.removes_guests)


def _cancels(change: EventChange) -> bool:
    return change == EventChange(deletes=True)


# What each action may do, so that allowing one never allows another
_SHAPES: dict[OwnEventAction, Callable[[EventChange], bool]] = {
    OwnEventAction.CREATE: lambda change: _creates(change) and not _invites(change),
    OwnEventAction.CREATE_WITH_GUESTS: lambda change: _creates(change) and _invites(change),
    OwnEventAction.CREATE_TIME_OFF: _takes_time_off,
    OwnEventAction.MOVE: _moves,
    OwnEventAction.MOVE_WITH_GUESTS: _moves,
    OwnEventAction.CHANGE: _changes,
    OwnEventAction.CHANGE_WITH_GUESTS: _changes,
    OwnEventAction.CANCEL: _cancels,
    OwnEventAction.CANCEL_WITH_GUESTS: _cancels,
    OwnEventAction.ADD_GUESTS: _adds,
    OwnEventAction.REMOVE_GUESTS: _removes,
    OwnEventAction.PUT_BACK: lambda change: not _invites(change),
}


def check_named(write: Write, effect: Claim) -> None:
    """The request is the effect: this event, at this version, changed so. Raises `RefusedAddressError`."""
    action, change, says = OwnEventAction(effect.action), write.change, effect.event
    assert write.calendar_id is not None  # noqa: S101 - a new calendar is no event
    creates = write.event_id is None
    if says is None or not _SHAPES[action](says):
        raise RefusedAddressError
    # Of an event that is there, the request gives the whole guest list: `check_kept` finds what that changes
    guests = {} if creates else {"adds_guests": (), "removes_guests": ()}
    named = event_target(write.calendar_id, write.event_id, change.starts)
    if (
        (effect.target, effect.version, says.model_copy(update=guests)) != (named, write.etag, change)
        or (action in _CREATES) != creates
        or (action is OwnEventAction.PUT_BACK and effect.grant is None)
        or write.about_item
        or (change.out_of_office and write.calendar_id != MAIN)
    ):
        raise RefusedAddressError
    if creates:
        new = write.attendees or ()
        if any(_more_than_address(each) for each in new) or len(set(change.adds_guests)) != len(new):
            raise RefusedAddressError
        _check_guests(write, effect, frozenset(change.adds_guests))


def check_kept(write: Write, effect: Claim, kept: Kept) -> None:
    """The event is one you run, with the guests the effect says, and no other. Raises `RefusedAddressError`."""
    # Of a deleted date of a series, Google may say nothing but its id
    yours = kept.deleted if kept.organizer is None else kept.organizer.is_self
    if not yours or kept.is_jesss or kept.deleted != write.change.brings_back or kept.attendees_omitted:
        raise RefusedAddressError
    guests = [address_key(each.email) for each in kept.attendees if not each.is_self]
    if not all(guests):
        raise RefusedAddressError
    adds, removes = _changed_guests(write, kept)
    says = effect.event or EventChange()
    if (adds, removes) != (says.adds_guests, says.removes_guests):
        raise RefusedAddressError
    _check_guests(write, effect, frozenset(str(each) for each in guests) | frozenset(adds))


def _changed_guests(write: Write, kept: Kept) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Whom the write adds and removes. Raises `RefusedAddressError` when it changes anything else of a guest, or you."""
    if write.attendees is None:
        return (), ()
    there = {each.email.lower(): each for each in kept.attendees}
    after = {each.address: each for each in write.attendees}
    added, removed = sorted(after.keys() - there.keys()), sorted(there.keys() - after.keys())
    if (
        len(there) != len(kept.attendees)
        or len(after) != len(write.attendees)
        or any(_more_than_address(after[each]) for each in added)
        or any(there[each].is_self for each in removed)
        or not all(there[each].is_same(after[each]) for each in there.keys() & after.keys())
    ):
        raise RefusedAddressError
    return tuple(added), tuple(removed)


def _more_than_address(guest: Guest) -> bool:
    return guest != Guest(email=guest.email)


def _check_guests(write: Write, effect: Claim, guests: frozenset[str]) -> None:
    has_guests = bool(guests)
    said = frozenset(effect.recipients), effect.reaches_others, write.emails, effect.action in WITH_GUESTS
    if said != (guests, has_guests, has_guests, has_guests):
        raise RefusedAddressError
