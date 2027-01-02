"""
Which model is worth changing to (tech §4.3, D160): by the list's public scores and prices, and what you used.

Pure: it reads nothing and asks nobody. What "clearly" and "about" mean is here, and nowhere else. A model with no score
is never compared, and one with a price of zero never suggested: free ones are limited, and may keep what they read.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from jess.db.model_models import ModelPrice

# Points out of 100. A new generation of a model gains about this much; less is within what a test's own changes move
CLEARLY_BETTER = Decimal(5)
# Two models this close trade places from one test to the next
ABOUT_THE_SAME_SCORE = Decimal(2)
# A tenth more or less isn't felt in a month, and what you use varies by more
ABOUT_THE_SAME_COST = Decimal("0.1")
# A quarter less: under that, a change isn't worth what you know of the model you have
CLEARLY_CHEAPER = Decimal("0.75")
# Dollars a month: a card asks for your attention, which is worth more than cents
LEAST_SAVED = Decimal(1)
# A chat is summed up before it passes this, whatever the model could hold (`jess.chat.compaction`)
_ENOUGH_CONTEXT = 200_000


@dataclass(frozen=True)
class Tokens:
    read: int
    written: int
    calls: int = 0

    def cost(self, price: ModelPrice) -> Decimal:
        """In dollars, at the model's prices of the list."""
        return self.read * price.read_price + self.written * price.written_price + self.calls * price.call_price


# When nothing was used, to tell which prices are close: a model reads more than it writes
TYPICAL = Tokens(read=3, written=1)


@dataclass(frozen=True)
class Change:
    other: ModelPrice
    # What it makes better, in dollars a month: what it saves, and what you spend made worth more by a higher score
    worth: Decimal = Decimal(0)


def _usable(yours: ModelPrice, other: ModelPrice, *, sees: bool) -> bool:
    """
    The role can use it: it takes what yours takes, and the tools every role answers with.

    A variant (`:batch`, `:free`) and an alias that moves (`~`) are the same models on other terms.
    """
    return (
        (other.place, other.model) != (yours.place, yours.model)
        and ":" not in other.model
        and not other.model.startswith("~")
        and other.ends_on is None
        and other.read_price > 0
        and other.written_price > 0
        and other.tools
        and (other.sees or not (sees or yours.sees))
        and other.context_tokens >= min(yours.context_tokens, _ENOUGH_CONTEXT)
    )


def is_better(yours: ModelPrice, other: ModelPrice) -> bool:
    return yours.score is not None and other.score is not None and other.score - yours.score >= CLEARLY_BETTER


def costs_less(yours: ModelPrice, other: ModelPrice, used: Tokens) -> bool:
    """By more than about."""
    return used.cost(other) < used.cost(yours) * (1 - ABOUT_THE_SAME_COST)


def _is_worth_it(yours: ModelPrice, other: ModelPrice, used: Tokens) -> bool:
    if yours.score is None or other.score is None:
        return False
    now, then = used.cost(yours), used.cost(other)
    if is_better(yours, other) and then <= now * (1 + ABOUT_THE_SAME_COST):
        return True
    as_good = other.score >= yours.score - ABOUT_THE_SAME_SCORE
    return as_good and then <= now * CLEARLY_CHEAPER and now - then >= LEAST_SAVED


def _worth(yours: ModelPrice, other: ModelPrice, used: Tokens) -> Decimal:
    now, gained = used.cost(yours), Decimal(0)
    if yours.score is not None and other.score is not None:
        gained = now * (other.score - yours.score) / yours.score
    return now - used.cost(other) + gained


def best_change(yours: ModelPrice, others: Iterable[ModelPrice], used: Tokens, *, sees: bool) -> Change | None:
    """The change worth most, among those clearly better at about the same cost, or clearly cheaper and as good."""
    changes = [
        Change(other, _worth(yours, other, used))
        for other in others
        if _usable(yours, other, sees=sees) and _is_worth_it(yours, other, used)
    ]
    return max(changes, key=lambda each: (each.worth, each.other.model), default=None)


def in_place_of(yours: ModelPrice, others: Sequence[ModelPrice], used: Tokens, *, sees: bool) -> ModelPrice | None:
    """For one that ends: the cheapest that is as good, else the one whose cost is closest, with a score if any has."""
    usable = [other for other in others if _usable(yours, other, sees=sees)]
    scored = [other for other in usable if other.score is not None]
    if yours.score is not None:
        least = yours.score - ABOUT_THE_SAME_SCORE
        as_good = [other for other in scored if other.score is not None and other.score >= least]
        if as_good:
            return min(as_good, key=lambda other: (used.cost(other), other.model))
    now = used.cost(yours)
    return min(scored or usable, key=lambda other: (abs(used.cost(other) - now), other.model), default=None)
