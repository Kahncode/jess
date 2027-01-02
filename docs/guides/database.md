# The database

How code reads and writes PostgreSQL: its accounts, transactions, the rows of each user, and migrations. Writes of user
data are [commands](commands.md).

## Database accounts

Two PostgreSQL accounts per instance (§1.11, §2.1):

| Account | Used by | Can |
| --- | --- | --- |
| `jess_owner` | `python -m jess migrate` only (`database.owner_url`) | owns the database, its schema and every table |
| `jess_app` | the API and the worker (`database.url`) | read and write rows; create, alter or drop nothing, not even a temporary table. On a server, also call `pg_switch_wal()`, a right the `backups` container gives it, not a migration ([as built](../as-built/backups.md#local-backups)) |

Both exist before the first migration: [dev/postgres/10-roles.sql](../../dev/postgres/10-roles.sql) creates them with
development passwords, and [20-database.sql](../../dev/postgres/20-database.sql) the `jess` database owned by
`jess_owner`. The first migration then revokes everything `PUBLIC` had, and grants `jess_app` the rows of every table
the owner creates from then on (`ALTER DEFAULT PRIVILEGES`). Row-level security keeps `jess_app` to the rows of one user
([User data](#user-data-and-row-level-security)).

## Sessions and transactions

One transaction per unit of work: a request or a job. It commits when the work ends and rolls back when it raises, so a
failed request or job leaves none of its writes and none of the jobs it queued.

- **Routes** take a `Session` (`jess/api/dependencies.py`). FastAPI opens the transaction before the route and ends it
  when the route returns, before the response is sent: a client never sees a success whose commit failed. Raising,
  `HTTPException` included, rolls it back. Never call `commit()` or `rollback()` in a route.
- **Jobs** get their session as their first argument ([jobs](jobs-and-wakes.md#jobs)).
- **Elsewhere** (the tick, a script): `async with database.transaction() as session:`, from `jess.db.database.Database`;
  `transaction(user_id=...)` acts for that user.
- What must start only once the transaction is committed, such as a chat's turn, is given to
  `after_commit(session, callback)`: it never runs after a rollback. Prefer a job, which outlives the process.
- Every transaction is under the [update pause](jobs-and-wakes.md#update-pause). Only the worker's tick, the admin API's
  own state and the worker's claim of wakes (which applies the pause itself, after the job-starts lock:
  `wakes_may_be_claimed`) pass `transaction(ignore_pause=True)`: never add another.
- Sessions are SQLAlchemy 2 `AsyncSession`s on psycopg 3, the only driver. A URL may name any driver: `sqlalchemy_url`
  and `libpq_url` set the one each library needs. Objects stay usable after the commit (`expire_on_commit=False`).
- Models are in `jess/db/models.py` and in the modules it imports ([which holds what](#the-modules-of-the-models)), on
  the base of `jess/db/base.py`, with fixed constraint names.
  - Write ids in Python with `uuid.uuid7()`.
  - Ids, times and `user_id` follow §2.1: UUIDv7, `timestamptz` in UTC, `user_id` on every row of user data.
  - A day or a time of day of the user's is read with `current_zone` (`jess/commands/zones.py`), which follows
    [trips](../as-built/trips.md), and in SQL with `jess_your_day` and `jess_your_moment`; `home_zone` is only for what
    is about home itself.
  - System tables (such as `worker_ticks`) belong to the instance and have no `user_id`.

### The modules of the models

All are imported by `models.py`.

| Module | Holds |
| --- | --- |
| `jess/db/item_models.py` | items and their side tables |
| `jess/db/kept_view_models.py` | [the views you keep](../as-built/views.md#the-views-you-keep) |
| `jess/db/decision_models.py` | decision cards |
| `jess/db/change_models.py` | change sets |
| `jess/db/agent_models.py` | the [keys of your other agents](../as-built/agent-keys.md) and what they work on |
| `jess/db/item_work_models.py` | [Jess's work on tasks](../as-built/own-tasks.md) |
| `jess/db/research_models.py` | [what Jess looked up before tasks](../as-built/task-research.md) |
| `jess/db/work_offer_models.py` | [the work Jess offers](../as-built/work-offers.md) |
| `jess/db/capture_models.py` | what you add until it is sorted |
| `jess/db/source_models.py` | [the files you add](../as-built/sources.md) and their text |
| `jess/db/project_file_models.py` | [the files of projects](../as-built/project-files.md) and where they are kept |
| `jess/db/project_drive_models.py` | [their folders in Drive](../as-built/project-files.md#in-drive), and who made each version there |
| `jess/db/idempotency_models.py` | the keys of the API's writes |
| `jess/db/notes_search_models.py` | the looks for [a meeting's notes](../as-built/after-meetings.md) |
| `jess/db/import_models.py` | [what you import](../as-built/imports.md) |
| `jess/db/time_models.py` | the time engine's tables |
| `jess/db/run_models.py` | what a run did and read |
| `jess/db/chat_models.py` | chats |
| `jess/db/series_models.py` | repeating series |
| `jess/db/reminder_models.py` | conditions and reminders |
| `jess/db/secret_models.py` | the secret inventory |
| `jess/db/connection_models.py` | connected accounts and calendars |
| `jess/db/calendar_models.py` | the copy of the calendars' events |
| `jess/db/mail_models.py` | [mail](../as-built/mail.md) |
| `jess/db/mail_sorting_models.py` | [what its sorting made of each email](../as-built/mail-sorting.md) |
| `jess/db/mail_meeting_models.py` | the meetings agreed in emails |
| `jess/db/mail_follow_models.py` | [the threads followed](../as-built/mail-follow-ups.md) |
| `jess/db/offered_time_models.py` | the [times offered](../as-built/days-and-week.md#free-times-for-a-meeting) for a meeting |
| `jess/db/meeting_note_models.py` | [the notes before a meeting](../as-built/meeting-notes.md) |
| `jess/db/calendar_write_models.py` | the Jess calendar and the note of each calendar write |
| `jess/db/effect_models.py` | [effects](../as-built/effects.md), your trust rules, yeses and noes |
| `jess/db/learning_models.py` | what Jess counts to learn from |
| `jess/db/backup_models.py` | the approved cleanups of the bucket and the restore tests |
| `jess/db/place_models.py` | places |
| `jess/db/model_models.py` | models, their prices, the costs and your limits |
| `jess/db/push_models.py` | the devices that take [notifications](../as-built/notifications.md) |
| `jess/db/notification_models.py` | each notification with its reason |
| `jess/db/slow_burn_models.py` | what is kept of [what you never get to](../as-built/slow-burn.md) |
| `jess/db/settings_models.py` | your settings and shortcuts |
| `jess/db/agreement_models.py` | how to work with you and the soul file |
| `jess/db/brain_models.py` | the versions of the [brain](../as-built/brain.md)'s pages and what is kept of their facts |
| `jess/db/writing_models.py` | [how you write](../as-built/writing.md) and its interview |
| `jess/db/people_models.py` | [people and companies](../as-built/people.md) |
| `jess/db/contact_models.py` | when you were in touch with people |
| `jess/db/scheduling_models.py` | windows, scheduling rules and how you get around |
| `jess/db/planning_models.py` | the weekly objectives, the planned blocks, travel blocks and the planner's runs |
| `jess/db/goal_models.py` | [how goals are measured](../as-built/goals.md) |
| `jess/db/pace_models.py` | [how long things take](../as-built/scheduling.md#what-is-learned) |
| `jess/db/trip_models.py` | [trips](../as-built/trips.md) |
| `jess/db/routine_models.py` | routines |
| `jess/db/review_models.py` | [the weekly review](../as-built/weekly-review.md) and [the goals review](../as-built/goals-review.md) |

## User data and row-level security

Every table with a `user_id` is under row-level security (§2.1): the app account sees and writes only the rows of the
user its transaction acts for, and none while it acts for nobody. The user is set once per transaction (`jess.db.user`):
for a request under `/api`, from its sign-in session; for a job, from the transaction that queued it; elsewhere, with
`database.transaction(user_id=...)`. One instance has one user: `create_user` refuses a second.

A new table of user data, in its migration:

```python
from jess.migrations.user_data import protect_user_rows, record_changes, run_sql_script

run_sql_script(protect_user_rows("items") + record_changes("items"))  # record_changes(table, key="id")
```

- `protect_user_rows`: the row-level security policy on `user_id`. Every table with a `user_id` needs it:
  `tests/test_user_data.py` checks, with no user and with another user's id, that the app account reads and writes no
  row of any of them, and fails for a table it finds empty, so give the new table a row in `tests/user_rows.py`: add a
  command whose `example` writes in it to `FILLING`, or, for a table no command writes yet, write it in
  `fill_planning_tables`.
- `record_changes`: the command layer's trigger. Every table with a `user_id` has it, except the bookkeeping tables of
  `jess.db.user.BOOKKEEPING_TABLES`; a test checks that too. Its key is the table's one-column primary key, a UUID.
- `jess.migrations.user_data` also has the columns and keys these tables share (`user_id_column`, `user_fk`, `item_fk`,
  `created_at_column`) and `run_sql_script`, for revisions from `0004` on.

## Migrations

- Alembic, in `jess/migrations/`, configured in code (`jess/migrate.py`): there is no `alembic.ini`. Run
  `python -m jess migrate upgrade head`, or any Alembic command after `migrate`.
- Revisions are numbered: `uv run python -m jess migrate revision --rev-id 0002 -m "add items"` writes
  `jess/migrations/versions/0002_add_items.py`. Write them by hand, or start from `--autogenerate` and read what it
  wrote.
- `jess/migrations/latest.txt` names the newest migration, and that command rewrites it. Two branches that each add a
  migration so conflict on it, and the second can't be merged until it takes in `main`: give its migration the next
  number (its file, `revision`, `down_revision`, docstring and whatever cites it) and write its name in the file.
  `tests/test_migrations.py` fails when the file is wrong. Never resolve the conflict by keeping both lines.
- Call `op` inside functions only: `op.f` at the top of a file stops that command. A constraint's name kept in a
  constant is `sa.schema.conv("…")`.
- Every revision has a working `downgrade`. `tests/test_migrations.py` applies all of them, rolls them back and checks
  the database is exactly as before (tables, types, routines, privileges), then applies them again; and it checks the
  models match the migrated schema.
- Until 1.0, migrations may be rewritten or squashed, released ones included, and stored data isn't converted (D104).
  From 1.0, a released migration is never edited, and migrations are expand/contract, so the previous image runs on the
  migrated database (§1.10, D42).
- procrastinate's schema is copied into `jess/migrations/sql/` at the version the first migration installed. Upgrading
  procrastinate means a new revision that runs the files of its `sql/migrations/` added since that version.
- SQL with several statements runs on the driver connection (`run_sql_script` of `jess.migrations.user_data`), so
  neither SQLAlchemy nor psycopg reads `:name` or `%` in it.
