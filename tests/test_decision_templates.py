"""Decision card templates: payloads hold data and Markdown only, answers must fit the card, and the Inbox's groups."""

from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ANSWER, PAYLOAD, ChoosePayload, answer_error
from jess.commands.decisions.views import inbox_group

CHOOSE: dict[str, Any] = {
    "template": "choose",
    "title": "Which time for the dentist?",
    "options": [{"key": "thu", "label": "Thursday 16:30"}, {"key": "tue", "label": "Tue 29/12 09:00"}],
}


@pytest.mark.parametrize(
    "change",
    [
        {"line": "Thursday needs <b>no</b> travel"},
        {"line": "<img src=x onerror=alert(1)>"},
        {"line": "<!-- hidden -->"},
        {"style": "color: red"},
        {"component": "AmberBanner"},
        {"options": [{"key": "thu", "label": "Thursday", "class": "danger"}, {"key": "tue", "label": "Tuesday"}]},
        {"options": [{"key": "thu", "label": "Thursday"}, {"key": "thu", "label": "Tuesday"}]},
    ],
)
def test_a_payload_with_html_styles_or_an_unknown_field_is_refused(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        PAYLOAD.validate_python(CHOOSE | change)


def test_markdown_and_plain_text_are_kept_as_written() -> None:
    payload = PAYLOAD.validate_python(
        CHOOSE | {"line": "Thursday needs **no** travel: 2 < 3", "title": "Which <b>time</b>?"}
    )
    assert isinstance(payload, ChoosePayload)
    assert (payload.title, payload.line) == ("Which <b>time</b>?", "Thursday needs **no** travel: 2 < 3")


def test_an_approval_can_not_be_raised_from_a_payload() -> None:
    approve = {"template": "approve", "title": "Send this email", "yes_label": "Send it", "no_label": "Don't send"}
    with pytest.raises(ValidationError):
        RaiseDecision.model_validate({"kind": "examples.drop", "matter_key": "m", "payload": approve})


@pytest.mark.parametrize(
    ("payload", "answer", "fits"),
    [
        (CHOOSE, {"template": "choose", "option": "thu"}, True),
        (CHOOSE, {"template": "choose", "option": "wed"}, False),
        (CHOOSE, {"template": "confirm", "confirmed": True}, False),
        (
            {"template": "fill_in", "title": "Gift budget?", "field": {"label": "Amount", "kind": "number"}},
            {"template": "fill_in", "value": "55.50"},
            True,
        ),
        (
            {"template": "fill_in", "title": "Gift budget?", "field": {"label": "Amount", "kind": "number"}},
            {"template": "fill_in", "value": "NaN"},
            False,
        ),
        (
            {"template": "fill_in", "title": "When?", "field": {"label": "Date", "kind": "date"}},
            {"template": "fill_in", "value": "31/12/2027"},
            False,
        ),
    ],
)
def test_an_answer_must_fit_its_card(payload: dict[str, Any], answer: dict[str, Any], *, fits: bool) -> None:
    error = answer_error(PAYLOAD.validate_python(payload), ANSWER.validate_python(answer))
    assert (error is None) == fits


# Wednesday 6 January 2027, 23:30 in Paris (22:30 UTC)
WEDNESDAY = datetime(2027, 1, 6, 22, 30, tzinfo=UTC)
# Friday 8 and Sunday 10 January 2027, 10:00 in Paris
FRIDAY = datetime(2027, 1, 8, 9, 0, tzinfo=UTC)
SUNDAY = datetime(2027, 1, 10, 9, 0, tzinfo=UTC)
PARIS = ZoneInfo("Europe/Paris")


@pytest.mark.parametrize(
    ("now", "decide_by", "group"),
    [
        (WEDNESDAY, None, "no_rush"),
        (WEDNESDAY, datetime(2027, 1, 5, 9, 0, tzinfo=UTC), "today"),
        (WEDNESDAY, datetime(2027, 1, 6, 22, 59, tzinfo=UTC), "today"),
        # Midnight in Paris: tomorrow
        (WEDNESDAY, datetime(2027, 1, 6, 23, 0, tzinfo=UTC), "this_week"),
        (WEDNESDAY, datetime(2027, 1, 10, 22, 59, tzinfo=UTC), "this_week"),
        # Monday in Paris
        (WEDNESDAY, datetime(2027, 1, 10, 23, 0, tzinfo=UTC), "no_rush"),
        # Late in the week, three days ahead: to the end of Monday, then of Wednesday, in Paris
        (FRIDAY, datetime(2027, 1, 11, 22, 59, tzinfo=UTC), "this_week"),
        (FRIDAY, datetime(2027, 1, 11, 23, 0, tzinfo=UTC), "no_rush"),
        (SUNDAY, datetime(2027, 1, 13, 22, 59, tzinfo=UTC), "this_week"),
        (SUNDAY, datetime(2027, 1, 13, 23, 0, tzinfo=UTC), "no_rush"),
    ],
)
def test_the_inbox_groups_cards_by_their_decide_by_in_the_home_time_zone(
    now: datetime, decide_by: datetime | None, group: str
) -> None:
    assert inbox_group(decide_by, now, PARIS) == group
