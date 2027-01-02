"""
A number that starts at what is assumed and moves by how much was seen (tech §3.8, D202). Pure.

What was assumed counts as so much seen. So one thing changes little, each further one more, and what has little of its
own leans on what it belongs to, which is given without it: nothing counts twice.
"""

from collections.abc import Iterable
from datetime import date
from typing import NamedTuple

# What was assumed stands for so many things seen
ASSUMED = 6.0


class Seen(NamedTuple):
    value: float
    weight: float


def lean(start: float, *groups: Iterable[Seen]) -> float:
    """From the widest group to its own."""
    for group in groups:
        total, weight = ASSUMED * start, ASSUMED
        for each in group:
            total += each.value * each.weight
            weight += each.weight
        start = total / weight
    return start


def fading(day: date, today: date, half_life_days: int) -> float:
    """What is older counts for less: how you work now, not last year."""
    return 0.5 ** (max(0, (today - day).days) / half_life_days)
