# Testing Jess

Jess's own testing rules. They add to the general ones, and win where they differ: `/kahnclaude:testing` in a person's
session, the testing rules in the prompt in a run of fact (the same text). Those for the web app are in
[frontend.md](frontend.md#tests).

Write the fewest tests that pin the behaviour. A feature that needs a new test file for each of its parts usually tests
the same path many times.

## What counts here

- **Spec rules** are what [docs/spec/](../spec/README.md) or the task states as a rule. One rule is one test, or one row
  of a table. A sentence that describes a screen or says why is no rule.
- **Published contracts** are the API's schema, the commands and their undo, the migrations, what is written to Google,
  the frames of the sandbox and the `secrets` service, and the host tools' exit codes and `--json`.
- **Entry points** are the route, command, job or tool a caller uses.
- **Security:** anything the security model depends on has a security test, and a rule no run may break has an invariant
  test (tech §1.17). It is one test for each rule, at the place that enforces it. A feature that goes through that
  place, such as the trust ladder, the broker, the taint or `@open_to_agents`, doesn't test it again: it tests only what
  it adds to the rule, or that it can't go around it.
- **Read, not tested:** settings, prompts and the wording of cards, what Pydantic, FastAPI, SQLAlchemy and procrastinate
  guarantee, and what a generic test already covers.
- **Linux only:** Jess and its host tools run on Linux alone, and so does CI. Never write a test of how something
  behaves on Windows or macOS, or make one pass there: the general rules on Windows paths and processes don't apply
  here. Only the development scripts (`scripts/`) must work on all three.

## Already covered

These run on everything registered, so a new command, table or migration needs no test of its own for them:

- `tests/test_commands.py`: every command is recorded, then undone to the start, from its `example`.
- `tests/test_user_data.py`: no table gives or takes a row of another user.
- `tests/test_migrations.py`: every migration, up, down and up again, and the models match.
- `tests/test_agent_reach.py`: what the key of another agent opens.

## The cheapest level that can fail

A test on the database costs about half a second, and one that runs an agent or git a second to several. Those of a
second or more are about a tenth of the tests and over half of the suite's time.

- **Logic that branches is a function of values**, tested without a database in one parametrized table: times, limits,
  ranking, parsing, what a gate decides. When it can only be reached through the API, take it out of there first.
- **Through the whole app, once:** the golden path of a feature, then only what the database, a job or a run changes: a
  race, a crash halfway, an undo.
- **A variant is a row, not a test**, and a row stays only if a wrong implementation could fail it alone. Cover each
  condition, never every combination, unless the combinations are the rule, as in `tests/test_effect_decisions.py`.
- **Adjust before adding:** look for the test that already takes this path, and change it or add an assertion. Delete
  the ones the change makes useless.

## What runs where

- **The session that writes a change** runs the test files it wrote or changed and the existing ones that cover the code
  it touched, by name. Never the whole suite, nor a whole tests folder.
- **fact's `test` check** (`uv run scripts/change_tests.py`) runs the changed test files again and `WHOLE_APP_TESTS`, a
  short list. A test joins it when a change to a file it never names can break it, and it takes a few seconds;
  `tests/test_commands.py` alone takes longer, as every change to a command may break it.
- **CI** alone runs the full suite, once, before a merge, in shards of whole test files (`pytest --shard K/N`,
  `tests/shard.py`) with four processes each. When the shards' times drift apart, refresh `tests/durations.json` from a
  full run on Linux with `uv run pytest --store-durations`.
- **When a check nears its time limit, make the tests cost less.** Never raise the limit.

## How they run

- pytest, with pytest-asyncio (`asyncio_mode = "auto"`), pytest-randomly (random order every run; `--randomly-seed`
  reproduces one), pytest-xdist (a process per core, at most four, each with its own server) and a 60-second timeout per
  test, against a hang. The processes must collect the same tests, so a parameter of `parametrize` is never random.
  `-n 0` runs them in one process, for a debugger.
- Database tests run on a real PostgreSQL, never a mock: each gets a database with nothing of another test in it
  (`empty_database`, or `migrated_database` at the latest revision, a copy of one database migrated once per process).
  - After the test, a migrated one is cleared, renamed and given to a later test (`tests/databases.py`), or dropped when
    the test changed its schema, its rights or the migrations' rows, or once 20 tests had it.
  - The copy has the same rights, those on the database itself included, which `tests/test_migrations.py` checks.
  - Every engine of a run shares its compiled SQL (`sql_compiled_once`), and every app shares the API's routes, worked
    out once (`routes_worked_out_once`, both in `tests/conftest.py`), so never change them in a test.
  - `settings` and `database` give the app account's view of it, as the API and the worker have it.
- The server is a throwaway one the tests start from the installed PostgreSQL binaries (`pg_ctl`, found through
  `pg_config`, `PATH` or the Windows install folder), so no Docker is needed. With `JESS_TEST_DATABASE_URL` set to a
  superuser URL, they use that server instead, such as the one of `compose.dev.yaml`
  (`postgresql://postgres:postgres@localhost:5432/postgres`). It takes `-n 0`, and pytest refuses to start without it:
  the event log waits for the transactions still running on the whole server, so one process would hold back another's
  events.
- The worker is tested for real: `run_worker(settings, wait=False, install_signal_handlers=False)` runs the jobs already
  queued, then returns.
- A signed-in client: the `api` fixture, or `signed_in_token(session)` for a session opened by a stored passkey. Writes
  carry `write_headers()`: Jess's test address (`https://jess.test`) as `Origin`, the CSRF header and an idempotency
  key. Passkey ceremonies use the virtual authenticator of `tests/authenticator.py`.
