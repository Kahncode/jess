"""What a planning rule's script may be, and what the solver does with any answer it gives (tech §3.6)."""

from datetime import datetime, time, timedelta
from uuid import uuid5
from zoneinfo import ZoneInfo

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from jess.commands.planning.own_words import OwnRule, as_rules, moments
from jess.commands.scheduling.kinds import OwnWordsRule
from jess.library import ruling
from jess.library.planning import Time, Times
from jess.library.ruling import wrong_rule
from jess.solver import solve
from jess.solver.types import Strength
from tests.solver_weeks import PERIOD, broken, named, task, week

RULE = "from library.planning import Times, Week\n"
ZONE = ZoneInfo("Europe/Brussels")
DAYS = [PERIOD.starts_at.astimezone(ZONE).date() + timedelta(days=each) for each in range(7)]
# As a script says "from then on"
END = "9999-12-31T23:59:59.999999"
_NAMES = ("one", "two", "three")
SAID = OwnWordsRule(words="Not then", script="not_then", version="a" * 40)


def test_a_rule_answers_from_what_it_is_given_alone() -> None:
    assert list(wrong_rule(f"{RULE}import math\nfrom datetime import date, time\n".encode())) == []
    # Any other script may do these: the sandbox confines it
    assert list(wrong_rule(b"import random\n")) == []


@pytest.mark.parametrize(
    "line",
    [
        "import random",
        "import time",
        "import os",
        "import urllib.request",
        "from library.jess import mail_find",
        "from library.shared.dates import read_date",
        "from datetime import datetime\nx = datetime.now()",
        "from datetime import date\nx = date.today()",
        "x = open('answers.json')",
        "x = ().__class__",
    ],
)
def test_a_rule_has_no_tool_network_clock_or_chance(line: str) -> None:
    assert list(wrong_rule(f"{RULE}{line}\n".encode()))


def test_the_contract_is_the_file_jess_itself_uses() -> None:
    assert b"class Week(BaseModel)" in ruling.RULE.content()


@pytest.mark.parametrize("zone", ["Europe/Brussels", "America/New_York"])
def test_times_without_end_are_those_of_the_days_planned(zone: str) -> None:
    there = ZoneInfo(zone)
    [all_of_it] = moments([Time.model_validate({"starts": "0001-01-01T00:00", "ends": END})], DAYS, there)
    first, last = (datetime.combine(each, time(), there) for each in (DAYS[0], DAYS[-1] + timedelta(days=1)))
    assert (all_of_it.starts_at, all_of_it.ends_at) == (first, last)
    assert moments([Time.model_validate({"starts": last.replace(tzinfo=None), "ends": END})], DAYS, there) == ()


@st.composite
def _times(draw: st.DrawFn) -> list[Time]:
    first = PERIOD.starts_at.astimezone(ZONE).replace(tzinfo=None)
    found = []
    for _ in range(draw(st.integers(0, 4))):
        starts: datetime = first + timedelta(minutes=5 * draw(st.integers(0, 3 * 288)))
        found.append(Time(starts=starts, ends=starts + timedelta(minutes=7 * draw(st.integers(1, 200)))))
    return found


@st.composite
def _answers(draw: st.DrawFn) -> Times:
    allowed = draw(st.none() | _times())
    return Times(allowed=allowed, refused=draw(_times()), penalised=draw(_times()))


@given(st.lists(st.tuples(st.sampled_from(Strength), st.lists(_answers(), min_size=3, max_size=3)), max_size=3))
@settings(max_examples=40, deadline=None)
def test_no_plan_breaks_a_rule_in_your_own_words(said: list[tuple[Strength, list[Times]]]) -> None:
    rules = []
    for index, (strength, answers) in enumerate(said):
        by_task = dict(zip(map(named, _NAMES), answers, strict=True))
        rule = OwnRule(uuid5(named("rule"), str(index)), SAID, strength, frozenset(by_task))
        rules += as_rules(rule, by_task, DAYS, ZONE)
    asked = week(*(task(name) for name in _NAMES), rules=tuple(rules))
    assert broken(asked, solve(asked)) == []
