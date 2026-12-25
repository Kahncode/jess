"""Whether Jess acts, asks or refuses (D119, D120), for every combination; and which rule covers whom."""

from itertools import product
from typing import Literal
from uuid import UUID

import pytest

from jess.commands.effects.deciding import decide
from shared.effect_contract import Claim, Level, TrustRule

SPACE, ELSEWHERE = UUID(int=1), UUID(int=2)
MARTA, ANNA = "marta@example.com", "anna@example.com"
type Rule = Literal["none", "ask", "tell", "silent", "tell marta"]
RULES: tuple[Rule, ...] = ("none", "ask", "tell", "silent", "tell marta")


def claim(*recipients: str, **more: bool) -> Claim:
    values = {"undoable": True, "tainted": False, "answers_you": False, "reaches_others": bool(recipients)} | more
    return Claim(
        action="tests.move",
        space=SPACE,
        target="dentist",
        version="1",
        digest="0" * 64,
        recipients=recipients,
        **values,
    )


def rule(level: Level, recipient: str | None = None, space: UUID = SPACE, action: str = "tests.move") -> TrustRule:
    return TrustRule(connection="jess", action=action, space=space, recipient=recipient, level=level)


def rules(which: Rule) -> list[TrustRule]:
    if which == "none":
        return []
    return [rule(Level.TELL, MARTA)] if which == "tell marta" else [rule(Level(which))]


def expected(answers_you: bool, others: bool, undoable: bool, which: Rule, tainted: bool) -> str:  # noqa: FBT001
    """D119 and D120, as features §9 and tech §1.3 say them."""
    match which:
        case "ask":
            return "ask"
        case "tell" | "silent":
            # A rule for everyone names nobody
            return "ask" if tainted and others else "rule"
        case "tell marta" if others:
            return "rule"
        case _:
            return "message" if answers_you and undoable and not others else "ask"


@pytest.mark.parametrize("declined", [False, True])
@pytest.mark.parametrize(
    ("answers_you", "others", "undoable", "which", "tainted"),
    list(product([True, False], [True, False], [True, False], RULES, [True, False])),
)
def test_who_asked_who_is_affected_the_rule_and_taint_decide(  # noqa: PLR0913, PLR0917 - the table's columns
    answers_you: bool,  # noqa: FBT001
    others: bool,  # noqa: FBT001
    undoable: bool,  # noqa: FBT001
    which: Rule,
    tainted: bool,  # noqa: FBT001
    declined: bool,  # noqa: FBT001
) -> None:
    wanted = claim(*([MARTA] if others else []), undoable=undoable, tainted=tainted, answers_you=answers_you)

    verdict = decide(wanted, "jess", rules(which), declined=declined)

    if declined:
        assert verdict.does == "refuse"
    else:
        assert (verdict.by or verdict.does) == expected(answers_you, others, undoable, which, tainted)


@pytest.mark.parametrize(
    ("recipients", "allowed", "does"),
    [
        # One of two isn't enough
        ((MARTA, ANNA), [rule(Level.TELL, MARTA)], "ask"),
        ((MARTA, ANNA), [rule(Level.TELL, MARTA), rule(Level.SILENT, ANNA)], "act"),
        ((MARTA, ANNA), [rule(Level.TELL, MARTA), rule(Level.TELL)], "act"),
        # A person's own rule comes first
        ((MARTA,), [rule(Level.TELL), rule(Level.ASK, MARTA)], "ask"),
        ((MARTA,), [rule(Level.ASK), rule(Level.TELL, MARTA)], "act"),
        ((" Marta@Example.com",), [rule(Level.TELL, MARTA)], "act"),
        # Another space or action
        ((MARTA,), [rule(Level.TELL, MARTA, ELSEWHERE), rule(Level.TELL, MARTA, action="tests.rename")], "ask"),
    ],
)
def test_a_rule_covers_only_whom_it_names_where_it_says(
    recipients: tuple[str, ...], allowed: list[TrustRule], does: str
) -> None:
    assert decide(claim(*recipients), "jess", allowed, declined=False).does == does


def test_nothing_reaches_someone_nobody_can_name_from_a_tainted_run() -> None:
    public = claim(reaches_others=True, tainted=True, answers_you=True)

    assert decide(public, "jess", [rule(Level.SILENT)], declined=False).does == "ask"
