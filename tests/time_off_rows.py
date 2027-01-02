"""A row in each table of time off that no command's example fills."""

from typing import LiteralString

TIME_OFF_ROWS: list[LiteralString] = [
    "INSERT INTO time_off_looks (id, user_id, calendar_id, event_id, title) VALUES (uuidv7(), jess_user_id(), 'a', 'b', 'c')",
    "INSERT INTO time_off_offers (time_off_id, user_id) VALUES (uuidv7(), jess_user_id())",
    "INSERT INTO time_off_asks (id, user_id, item_id, words, title) VALUES (uuidv7(), jess_user_id(), :item, 'calls', 'Call')",
    (
        "INSERT INTO time_off_yeses (id, user_id, item_id, starts_at, ends_at)"
        " VALUES (uuidv7(), jess_user_id(), :item, now(), now() + interval '1 hour')"
    ),
]
