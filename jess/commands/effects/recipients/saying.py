"""How a card says what was found of an address, in code's words: the large warning, and the plain line under an address."""

from collections.abc import Sequence

from jess.commands.decisions.templates import Compared, Fact, LargeWarning, Piece
from jess.commands.effects.actions import Effect
from jess.commands.effects.recipients.findings import CheckedAddress, Found, first_large
from jess.commands.effects.saying import bold, listed
from jess.commands.people.alike import folded, nearly

_NAME = 60
# How many are told in full beside the first, and the room they share: the other warnings need some of the card too
_MOST_OTHERS, _OTHERS_ROOM = 3, 1500
_DOMAIN_WRONG = {Found.FREE_MAILBOX, Found.MIXED_SCRIPTS, Found.NO_MAIL, Found.NEW_DOMAIN, Found.WRONG_COMPANY}
_UNCHECKED = {
    Found.MAIL_UNKNOWN: "whether it gets mail",
    Found.AGE_UNKNOWN: "how old its domain is",
    Found.FIT_UNKNOWN: "whether it fits who it's for",
}
NEVER = "You've never written to this address."


def large_warning(effect: Effect, checked: tuple[CheckedAddress, ...]) -> LargeWarning | None:
    if (about := first_large(checked)) is None:
        return None
    return LargeWarning(
        wrong=wrong_of(about),
        compare=_compare(effect.goes_to, about),
        why=" ".join(_why(about)),
        usual_label=f"{effect.sends} to the usual address" if readdressed(effect, checked) else None,
    )


def readdressed(effect: Effect, checked: tuple[CheckedAddress, ...]) -> Effect | None:
    """The same to the address you know. None: there is none, or the effect can't choose whom it reaches."""
    about = first_large(checked)
    return effect.readdressed(about.address, about.usual) if about and about.usual else None


def yes_label(effect: Effect, checked: tuple[CheckedAddress, ...]) -> str:
    """It says what it does: never a plain yes under a large warning."""
    if first_large(checked) is None:
        return effect.yes_label
    if readdressed(effect, checked) is not None:
        return f"{effect.sends} to the new one anyway"
    return f"{effect.yes_label} anyway"


def others_warned(checked: tuple[CheckedAddress, ...]) -> tuple[str, ...]:
    """The large warnings beside the first, when an action goes to several people: a few in full, the rest counted."""
    first = first_large(checked)
    more = [each for each in checked if each.large and each is not first]
    said = list[str]()
    for each in more[:_MOST_OTHERS]:
        words = f"{bold(each.address, 320)}: {wrong_of(each)}. {' '.join(_why(each))}"
        if said and sum(map(len, said)) + len(words) > _OTHERS_ROOM:
            break
        said.append(words)
    if left := len(more) - len(said):
        said.append(f"{left} more {'address looks' if left == 1 else 'addresses look'} wrong too.")
    return tuple(said)


def journal_lines(checked: tuple[CheckedAddress, ...]) -> tuple[str, ...]:
    return tuple(f"{wrong_of(each)}: {each.address}" for each in checked if each.large)


def wrong_of(about: CheckedAddress) -> str:
    who = _short(about.person or about.company)
    if Found.REPLY_ELSEWHERE in about.found:
        return "This reply doesn't go to who wrote to you"
    if who is not None and about.usual is not None:
        return f"This isn't {who}'s usual address"
    if about.like is not None:
        return "This only looks like an address you know"
    return f"This may not be {who}" if who else "This address looks wrong"


def _short(name: str | None) -> str | None:
    """On one line, without what doesn't show: a name may be anyone's words."""
    shown = " ".join("".join(each if each.isprintable() else " " for each in name or "").split())
    return (shown if len(shown) <= _NAME else f"{shown[: _NAME - 1].rstrip()}…") or None


def _compare(goes_to: str, about: CheckedAddress) -> list[Compared]:
    who, other = _short(about.person or about.company), about.usual or about.like
    if Found.REPLY_ELSEWHERE in about.found and about.sender is not None:
        here, there = _domains_marked(about.address), _domains_marked(about.sender)
        return [Compared(label=goes_to, value=here), Compared(label="They wrote from", value=there)]
    if other is not None:
        near = other == about.like
        here, there = _differing(about.address, other) if near else (_whole(about.address, other))
        label = f"{who}'s usual address" if who and about.usual else "The one you know"
        return [Compared(label=goes_to, value=here), Compared(label=label, value=there)]
    if _DOMAIN_WRONG.isdisjoint(about.found):
        name, _, domain = about.address.rpartition("@")
        marked = [Piece(text=name or "?", differs=True), Piece(text=f"@{domain}")]
        return [Compared(label=goes_to, value=marked)]
    first = Compared(label=goes_to, value=_domains_marked(about.address))
    if about.company is None or about.company_domain is None or about.address.endswith(f"@{about.company_domain}"):
        return [first]
    company = Compared(
        label=f"{_short(about.company)} writes from", value=[Piece(text=about.company_domain, differs=True)]
    )
    return [first, company]


def _domains_marked(address: str) -> list[Piece]:
    name, _, domain = address.rpartition("@")
    return [Piece(text=f"{name}@"), Piece(text=domain or "?", differs=True)]


def _whole(one: str, other: str) -> tuple[list[Piece], list[Piece]]:
    """Two addresses with little in common: the part that isn't the same, whole."""
    if one.rpartition("@")[2] != other.rpartition("@")[2]:
        return _domains_marked(one), _domains_marked(other)
    names = [each.rpartition("@") for each in (one, other)]
    here, there = ([Piece(text=name or "?", differs=True), Piece(text=f"@{domain}")] for name, _, domain in names)
    return here, there


def _differing(one: str, other: str) -> tuple[list[Piece], list[Piece]]:
    """The signs that differ, before and after the @. Two other names at nearly the same domain are only that."""
    (name, _, domain), (its_name, _, its_domain) = one.rpartition("@"), other.rpartition("@")
    names = _signs(name, its_name) if nearly(name, its_name) else (_pieces(name), _pieces(its_name))
    domains = _signs(domain, its_domain)
    here, there = ([*names[at], Piece(text="@"), *domains[at]] for at in (0, 1))
    return here, there


def _signs(one: str, other: str) -> tuple[list[Piece], list[Piece]]:
    """One that was only added has the one before it marked too, so both show where to look."""
    if one == other:
        return _pieces(one), _pieces(other)
    shortest = min(len(one), len(other))
    start = next((at for at in range(shortest) if one[at] != other[at]), shortest)
    end = next((at for at in range(shortest - start) if one[-1 - at] != other[-1 - at]), shortest - start)
    if shortest - end <= start:
        start = max(start - 1, 0)
    return _pieces(one, start, len(one) - end), _pieces(other, start, len(other) - end)


def _pieces(text: str, start: int = 0, end: int = 0) -> list[Piece]:
    parts = (text[:start], False), (text[start:end], True), (text[end:], False)
    return [Piece(text=part, differs=differs) for part, differs in parts if part]


def _why(about: CheckedAddress) -> list[str]:
    company = _short(about.company)
    said: list[tuple[Found, str]] = [
        (Found.REPLY_ELSEWHERE, "The email asks for answers at another domain than the one it came from."),
        (Found.OTHER_ADDRESS, "You know them at another address."),
        (Found.LOOKS_LIKE, f"{_difference(about)} People who pretend to be someone else often do this."),
        (Found.FREE_MAILBOX, f"It's a free mailbox, not one of {company}'s."),
        (Found.MIXED_SCRIPTS, "Its domain mixes letters of different alphabets."),
        (Found.NO_MAIL, "Its domain has no mail server, so this may never arrive."),
        (Found.NEW_DOMAIN, "Its domain is less than a month old."),
        (Found.WRONG_NAME, "The name in it doesn't seem to be theirs."),
        (Found.WRONG_COMPANY, f"Its domain doesn't seem to be {company}'s."),
        (Found.FIRST_TIME, NEVER),
    ]
    # A free mailbox says that already
    left_out = {Found.WRONG_COMPANY} if Found.FREE_MAILBOX in about.found else set[Found]()
    return [words for found, words in said if found in about.found and found not in left_out]


def _difference(about: CheckedAddress) -> str:
    like = about.like or ""
    same_name = nearly(like.rpartition("@")[0], about.address.rpartition("@")[0])
    # The card compares it with another address, so this one is named
    if Found.REPLY_ELSEWHERE in about.found or about.usual not in {None, like}:
        whose = like if same_name else f"those at {like.rpartition('@')[2]}"
        return f"This one looks like {whose}, which you know too."
    if folded(like) == folded(about.address):
        return "The letters look the same, but they aren't."
    if not same_name:
        return "Its domain is nearly the same as one you know."
    return "One letter is different."


def noted(facts: Sequence[Fact], checked: tuple[CheckedAddress, ...]) -> list[Fact]:
    """The card's lines, each with what is plain to say of the addresses on it. A large warning says all of its own."""
    plain, found = [each for each in checked if not each.large], list[Fact]()
    for fact in facts:
        here = [each for each in plain if each.address in fact.value.lower()]
        plain = [each for each in plain if each not in here]
        found.append(fact.model_copy(update={"note": _note(fact.value, here)}) if here else fact)
    return found


def _note(value: str, checked: Sequence[CheckedAddress]) -> str | None:
    alone = len(checked) == 1 and checked[0].address == value.lower()
    new = [each.address for each in checked if Found.FIRST_TIME in each.found]
    said = [NEVER if alone else f"You've never written to {listed(new)}."] if new else []
    unchecked = [words for each, words in _UNCHECKED.items() if any(each in one.found for one in checked)]
    if unchecked:
        said.append(f"Couldn't check {listed(unchecked)}.")
    return " ".join(said)[:600] or None
