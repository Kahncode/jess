"""Windows, opening hours and rules through the API (features §7, D85): what is refused, one list, the defaults."""

from typing import Any

import pytest
from httpx2 import AsyncClient

from jess.commands import Actor, execute
from jess.commands.scheduling.starting import StartScheduling
from jess.db.database import Database
from tests.conftest import write_headers

MORNING = {"day": 0, "starts": "09:00", "ends": "12:00"}
HOURS = {"weekly": [MORNING]}


async def write(api: AsyncClient, method: str, url: str, body: dict[str, Any] | None = None) -> Any:  # noqa: ANN401
    response = await api.request(method, url, json=body, headers=write_headers())
    assert response.status_code == 200, response.text
    return response.json()


async def refused(api: AsyncClient, method: str, url: str, body: dict[str, Any] | None = None) -> tuple[int, str]:
    """The status, and the error's code or, of a 422, the type of its one problem."""
    response = await api.request(method, url, json=body, headers=write_headers())
    answer = response.json()
    return response.status_code, answer["error"] if "error" in answer else answer["detail"][0]["type"]


async def rules(api: AsyncClient) -> dict[str, dict[str, Any]]:
    return {rule["parameters"]["kind"]: rule for rule in (await api.get("/api/rules")).json()}


async def test_each_default_is_a_row_you_change_and_undo(api: AsyncClient, database: Database, user_id: Any) -> None:  # noqa: ANN401
    async with database.transaction(user_id=user_id) as session:
        await execute(session, StartScheduling(), actor=Actor.SYSTEM)
        # A second start leaves everything as it is
        assert (await execute(session, StartScheduling(), actor=Actor.SYSTEM)).change_set_id is None
    start = await rules(api)
    # D85
    assert start["limit_day"]["parameters"]["minutes"] == 360
    # features §7b
    assert start["limit_travel_day"]["parameters"]["minutes"] == 120
    assert start["longest_without_break"]["parameters"] | {"kind": ""} == {
        "kind": "",
        "minutes": 120,
        "break_minutes": 10,
    }
    assert start["break_per_hour"]["parameters"]["break_minutes"] == 5
    assert {rule["strength"] for rule in start.values()} == {"when_possible"}
    windows = (await api.get("/api/windows")).json()
    assert [window["name"] for window in windows] == ["Work", "Deep work", "Personal"]

    for kind, changed in {
        "limit_day": {"minutes": 420},
        "longest_without_break": {"minutes": 90, "break_minutes": 15},
        "break_per_hour": {"break_minutes": 10},
    }.items():
        body = {"parameters": {"kind": kind, **changed}, "strength": "always"}
        done = await write(api, "PATCH", f"/api/rules/{start[kind]['id']}", body)
        now = (await rules(api))[kind]
        assert (now["strength"], now["parameters"] | changed) == ("always", now["parameters"])
        await write(api, "POST", f"/api/activity/{done['change_set_id']}/undo")
    assert await rules(api) == start

    work = windows[0]
    done = await write(api, "PUT", f"/api/windows/{work['id']}", {"name": "Office", "hours": HOURS})
    assert (await api.get("/api/windows")).json()[0]["name"] == "Office"
    await write(api, "POST", f"/api/activity/{done['change_set_id']}/undo")
    assert (await api.get("/api/windows")).json() == windows


async def _older_undo_is_refused(
    api: AsyncClient, change: tuple[str, str], listed: str, bodies: list[dict[str, Any]]
) -> None:
    before = (await api.get(listed)).json()
    older, later = [(await write(api, *change, body))["change_set_id"] for body in bodies]
    assert await refused(api, "POST", f"/api/activity/{older}/undo") == (409, "changed_since")
    # The latest first, each can be undone
    for change_set in (later, older):
        await write(api, "POST", f"/api/activity/{change_set}/undo")
    assert (await api.get(listed)).json() == before


async def test_an_older_change_is_not_undone_over_a_later_one(api: AsyncClient) -> None:
    """Though they wrote different rows: put together, those would be hours or a rule nobody set, or none at all."""
    # Each adds a part, then removes the one there was before
    both, second = [{"weekly": weekly} for weekly in ([MORNING, MORNING | {"day": 1}], [MORNING | {"day": 1}])]
    ids = [
        (await write(api, "POST", "/api/windows", {"name": name, "hours": HOURS}))["value"]["id"]
        for name in ("Work", "Studio")
    ]
    windows = [{"name": "Work", "hours": hours} for hours in (both, second)]
    await _older_undo_is_refused(api, ("PUT", f"/api/windows/{ids[0]}"), "/api/windows", windows)

    zone, url = {"time_zone": "Europe/Paris"}, "/api/modes/call/opening-hours"
    await write(api, "PUT", url, zone | {"hours": HOURS})
    openings = [zone | {"hours": hours} for hours in (both, second)]
    await _older_undo_is_refused(api, ("PUT", url), "/api/opening-hours", openings)

    in_first = {"parameters": {"kind": "hours", "windows": ids[:1]}}
    rule = (await write(api, "POST", "/api/rules", in_first))["value"]["id"]
    changed = [{"parameters": {"kind": "hours", "windows": each}} for each in (ids, ids[1:])]
    await _older_undo_is_refused(api, ("PATCH", f"/api/rules/{rule}"), "/api/rules", changed)


def _window(*weekly: tuple[int, str, str], **more: Any) -> dict[str, Any]:  # noqa: ANN401
    ranges = [{"day": day, "starts": starts, "ends": ends} for day, starts, ends in weekly]
    return {"name": "Work", "hours": {"weekly": ranges, "dates": more.pop("dates", [])}, **more}


@pytest.mark.parametrize(
    ("url", "body", "error"),
    [
        ("windows", _window((0, "12:00", "09:00")), "range_order"),
        ("windows", _window((0, "09:00", "09:00")), "range_order"),
        ("windows", _window((0, "09:00", "12:00"), (0, "11:00", "13:00")), "ranges_overlap"),
        ("windows", _window((0, "20:00", "00:00"), (0, "22:00", "23:00")), "ranges_overlap"),
        ("windows", _window((7, "09:00", "12:00")), "less_than_equal"),
        ("windows", _window((0, "09:00:30", "12:00")), "time_of_day"),
        ("windows", _window(), "no_hours"),
        ("windows", _window((0, "09:00", "12:00"), dates=[{"on": "2027-01-04"}] * 2), "date_twice"),
        ("windows", _window((0, "09:00", "12:00"), zone_mode="fixed"), "zone_of_fixed"),
        ("rules", {"parameters": {"kind": "gap", "minutes": 0}}, "greater_than_equal"),
        ("rules", {"parameters": {"kind": "gap", "minutes": 10, "tasks": 1}}, "extra_forbidden"),
        ("rules", {"parameters": {"kind": "nap", "minutes": 10}}, "union_tag_invalid"),
        ("rules", {"parameters": {"kind": "break_per_hour", "break_minutes": 61}}, "less_than_equal"),
        ("rules", {"parameters": {"kind": "limit_day"}}, "one_limit"),
        ("rules", {"parameters": {"kind": "limit_day", "minutes": 60, "tasks": 1}}, "one_limit"),
        ("rules", {"parameters": {"kind": "limit_day", "tasks": 1, "starts": "18:00"}}, "whole_range"),
        ("rules", {"parameters": {"kind": "no_go", "starts": "14:00", "ends": "12:00"}}, "range_order"),
        ("rules", {"parameters": {"kind": "hours"}}, "no_hours"),
        ("rules", {"parameters": {"kind": "hours", "days": []}}, "too_short"),
        (
            "rules",
            {
                "parameters": {"kind": "gap", "minutes": 10},
                "applies_to": {"mode": "call", "item_id": "0190f5a0-0000-7000-8000-000000000000"},
            },
            "one_scope",
        ),
    ],
)
async def test_bad_ranges_and_parameters_are_refused_with_their_type(
    api: AsyncClient, url: str, body: dict[str, Any], error: str
) -> None:
    assert await refused(api, "POST", f"/api/{url}", body) == (422, error)


async def test_every_rule_is_in_one_list_and_a_window_or_a_kind_in_use_is_refused(api: AsyncClient) -> None:
    space = (await write(api, "POST", "/api/spaces", {"name": "Work"}))["value"]["id"]
    project = {"title": "Contoso", "preset": "project", "space_id": space}
    project_id = (await write(api, "POST", "/api/items", project))["value"]["id"]
    window = (await write(api, "POST", "/api/windows", {"name": "Work", "hours": HOURS}))["value"]["id"]
    in_window = {"kind": "hours", "windows": [window]}
    on_space = {"parameters": in_window, "applies_to": {"space_id": space}}
    rule = (await write(api, "POST", "/api/rules", on_space))["value"]
    item_hours = {"windows": [window], "days": [3, 1, 2], "week_minutes": 960, "strength": "ask_first"}
    await write(api, "PUT", f"/api/items/{project_id}/hours", item_hours)

    listed = (await api.get("/api/rules")).json()
    assert [(each["parameters"]["kind"], each["applies_to"]["name"], each["strength"]) for each in listed] == [
        ("hours", "Work", "when_possible"),
        ("hours", "Contoso", "ask_first"),
        ("limit_week", "Contoso", "ask_first"),
    ]
    assert listed[1]["parameters"]["days"] == [1, 2, 3]

    assert await refused(api, "POST", "/api/rules", on_space) == (409, "rule_exists")
    assert await refused(api, "DELETE", f"/api/windows/{window}") == (409, "window_in_use")
    assert await refused(api, "POST", "/api/windows", {"name": "WORK", "hours": HOURS}) == (409, "window_name_taken")
    gap = {"parameters": {"kind": "gap", "minutes": 10}}
    assert await refused(api, "PATCH", f"/api/rules/{rule['id']}", gap) == (409, "other_kind")

    # With nothing said, the project follows its space again
    await write(api, "PUT", f"/api/items/{project_id}/hours", {})
    assert [each["id"] for each in (await api.get("/api/rules")).json()] == [rule["id"]]

    # A space's rules go with it, and come back with it
    await write(api, "POST", "/api/spaces", {"name": "Personal"})
    other = (await api.get("/api/spaces")).json()[1]["id"]
    removed = await write(api, "DELETE", f"/api/spaces/{space}?move_to={other}")
    assert (await api.get("/api/rules")).json() == []
    await write(api, "POST", f"/api/activity/{removed['change_set_id']}/undo")
    assert (await api.get("/api/rules")).json() == [rule]


async def test_when_it_can_happen_is_read_over_a_bounded_period(api: AsyncClient) -> None:
    space = (await write(api, "POST", "/api/spaces", {"name": "Work"}))["value"]["id"]
    item = (await write(api, "POST", "/api/items", {"title": "Outline", "space_id": space}))["value"]["id"]
    await write(api, "POST", "/api/windows", {"name": "Work", "hours": HOURS})
    period = "starts_at=2027-01-11T00:00:00Z&ends_at=2027-01-18T00:00:00Z"
    url = f"/api/items/{item}/can-happen"
    assert await refused(api, "GET", f"{url}?{period}") == (409, "no_time_zone")

    await write(api, "PATCH", "/api/settings", {"home_time_zone": "Europe/Paris"})
    found = (await api.get(f"{url}?{period}")).json()
    assert found["ranges"] == [{"starts_at": "2027-01-11T08:00:00Z", "ends_at": "2027-01-11T11:00:00Z"}]
    assert found["usual"] == [{"days": [0], "starts": "09:00:00", "ends": "12:00:00"}]

    for starts, ends in (("2027-01-18", "2027-01-11"), ("2027-01-01", "2029-01-01"), ("0001-01-01", "0001-01-02")):
        asked = f"starts_at={starts}T00:00:00Z&ends_at={ends}T00:00:00Z"
        assert await refused(api, "GET", f"{url}?{asked}") == (422, "bad_period")
