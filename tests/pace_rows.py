"""A row in each table of how long things take, as each night writes them."""

from typing import LiteralString

PACE_ROWS: list[LiteralString] = [
    (
        "INSERT INTO finished_tasks (id, user_id, item_id, done_at, day, planned_min, spent_min, moved, resized, split,"
        " slipped, event_there) VALUES (uuidv7(), jess_user_id(), :item, now(), '2027-01-04', 60, 60, 0, 0, 0, 0, 0)"
    ),
    "INSERT INTO day_times (id, user_id, day, what, minutes) VALUES (uuidv7(), jess_user_id(), '2027-01-04', 'meetings', 0)",
    (
        "INSERT INTO learned_ratios (id, user_id, of, ratio, spread, tasks)"
        " VALUES (uuidv7(), jess_user_id(), 'everything', 1, 0, 0)"
    ),
    (
        "INSERT INTO learned_capacities (id, user_id, of, minutes, days)"
        " VALUES (uuidv7(), jess_user_id(), 'day', 480, 0)"
    ),
]
