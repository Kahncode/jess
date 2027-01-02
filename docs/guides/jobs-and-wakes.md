# Jobs, routines and wakes

Work that runs outside a request: queued, at its own times, or when something comes true. What is built:
[the time engine](../as-built/time-engine.md).

## Jobs

Background work goes through procrastinate's queue, in Jess's database (`jess/jobs/`).

```python
from jess.jobs import defer, job


@job(name="items.summarise")
async def summarise(session: AsyncSession, item_id: str) -> None: ...  # runs in its own transaction


@router.post("/items/{item_id}/summary")
async def ask_summary(session: Session, item_id: str) -> None:
    ...  # write what the job needs
    await defer(session, summarise, item_id=item_id)  # queued in this request's transaction
```

- A job that computes or waits for seconds is a `long_job(name=...)`: it has no transaction of its own, and opens short
  ones with the `Work` it gets as its first argument (`work.transaction()`). What it committed stays when it fails, so
  it records where it is, as the [planner's runs](../as-built/replanning.md#replanning) do. A run it opens itself gets its `work.job_id`
  (`open_run(…, job_id=…)`), so that Stop ends the job too.
- `defer(session, task, **kwargs)` is the one way to queue a job; `defer_at(session, at, task, **kwargs)` queues it to
  run once `at` has come. The job's transaction acts for the user the caller's did, or for none. It queues on the
  session's own connection, so the job exists only if that transaction commits: the job and the data it needs commit
  together (§1.11). Arguments are keywords and stored as JSON.
- The highest priority starts first (`Priority`), then the oldest: `CHAT` for what you wait for, `ROUTINE` for every job
  that names none, `BACKGROUND`. The jobs of agent runs are queued with `queue_run`, never `defer`
  ([Runs of agents and their tools](agent-runs.md)).
- A job's name is what the queue stores: never rename it, or jobs already queued under the old name fail.
- Jobs are declared under `jess/commands/`, which the worker imports (`import_paths` of `jess/jobs/queue.py`): a job
  declared elsewhere is never found.
- A job runs in its own transaction, given as its first argument. When it raises, its writes and the jobs it queued are
  rolled back and the job is marked failed.
- Waiting never holds a worker: a job that needs an answer stores its state and ends (§1.8).
- The worker writes a tick to `worker_ticks` every `worker.tick_interval_seconds`. `/ready` reports the worker as stale
  once the last tick is older than `worker.stale_after_seconds`.

## Routines and wakes

Work that comes back at its own times is a routine of the time engine (`jess/commands/runs/`, tech §3.1):

```python
async def tidy(session: AsyncSession) -> Outcome:
    ...  # runs in its run's transaction: its writes commit with its result
    return Outcome(result=RunResult.SILENT, output="Nothing to tidy")


register_routine(
    Routine(
        name="items.tidy",
        label="the tidy-up",  # as its cards say it: "The tidy-up failed twice."
        script=tidy,
        next_time=lambda after: after + timedelta(days=1),
        needs=(Need(what="the Gmail connection", present=gmail_connected),),  # checked before each run
        sources=(Source(name="inbox", marker=inbox_history_id),),  # unchanged since it worked: skipped
        late_limit=LateLimit(until=time(12)),  # after an outage, still useful until noon; the default: always
    )
)
```

- Register it at import, in a module under `jess/commands/`.
  - Its name is stored with its runs: never rename it.
  - Look one up with `routine_named`, never in `ROUTINES`: one [made of parts](../as-built/routines.md) is kept in the
    database.
  - A routine is off until a test-fire of it worked (`try_routine`), but for
    [the routines Jess ships](../as-built/brief-and-wrap.md#how-they-come); then it runs at each next time, claimed once
    by the worker's loop.
  - Every run records one of the five results and its output; a script that raises is `failed`, with its writes rolled
    back.
  - A script never waits for an answer: like a job, it stores what it needs and ends.
- **An account:** a need that is one names it (`connection="google:<id>"`, as `needs_secret` does), so Automations
  offers to reconnect it when the routine fails.
- **Preflight:** a run whose routine lacks one of its `needs` (or whose script is gone) is `blocked`: its script doesn't
  run, it waits for its next time, and one card says what is missing.
- **Skip:** a run whose every source returns a change marker, all as they were at its last run, which worked, is
  `skipped`. A source that returns `None` can't tell, so the routine always runs. A marker is a value that changes
  whenever its source does: a condition's saved state, or for the calendars `calendar_changes()`
  (`jess/commands/calendars/markers.py`), of all of them or of those its `reads` names. It tells what changed in them,
  not that the days moved on: a routine about today's events needs another source for the day.
- **Late:** a wake that came due while Jess was offline runs once, late, within the routine's `late_limit`, for the
  latest of its times; past it, it joins the one missed card instead (`jess/commands/runs/missed.py`). Declare a limit
  only when the routine's use is tied to a time. One that tells what another job is still working out declares
  `holds_back`, which delays its start by three minutes at most. After a restart, only `worker.catch_ups_at_once`
  catch-ups run at once, and a routine with `calls_model=True` waits `worker.model_wakes_after_start_seconds`.
- **Stopping:** a pause (its own or its space's), a skip and a move are values of the routine's row, applied as its
  times come (`jess/commands/runs/holds.py`): a routine needs nothing of its own for them, as long as `next_time` gives
  its schedule.
- **Failures** never need code of their own: a failed run is retried after 30 s, 1 min, 5 min, 15 min and 60 min, then
  at its next time, and failures with one signature (the output without ids, times and numbers) raise one Inbox card on
  the second in a row (`jess/commands/runs/alerts.py`).
  - Keep what tells two problems apart in the words of the output, and what changes between tries in numbers and ids.
  - A routine whose failures are all one problem to the user, whatever stops it, declares `failure_card`: its card in
    its own words and answers, and one card for all of them (`jess/commands/backups/off_site.py`).

## Conditions and reminders

A condition is a cheap check in code that wakes Jess only when it comes true (`jess/commands/conditions/`, tech §3.3):

```python
async def page_changed(session: AsyncSession, condition: Condition, saved: str | None, now: datetime) -> Checked:
    digest = ...  # read what the condition names, in code
    return Checked(fire=saved is not None and digest != saved, state=digest)  # the state is kept for the next check


register_check(Check(name="pages.changed", interval=timedelta(minutes=15), run=page_changed))
```

- Register it at import, from a module `jess.commands` imports, such as the reminders package
  (`jess/commands/reminders/__init__.py`) or the calendars'. Its name is stored with each condition, in a check
  constraint of `conditions.kind` with the columns it reads: a new check is a migration too. Never rename one.
- The state is a few KB at most (4,096 characters), compared in code; a check never calls a model. A check that raises
  is logged and waits for its next time; the deadline still holds. `Checked(deadline=…)` moves the deadline
  (`conditions.move_deadline`).
- A condition is written with `add_condition` in the change set of the command that sets it, and fires once
  (`conditions.fire`). What its firing does is its owner's: a reminder raises its card. Reminders are the only owner.
- A reminder's wake is computed by the database from the rows it depends on
  ([as built](../as-built/time-engine.md#reminders-and-conditions)): a command never writes it. A new fact a reminder's
  moment depends on gets a trigger calling `jess_sync_reminder_wakes(item)`.

## Update pause

The host updater pauses Jess around an update (§1.10, D40), through the admin API (`jess/api/admin.py`). The state is
one row of `update_pause`, so it survives restarts, and only the updater changes it: Jess never lifts it itself, at
startup neither.

| State | Set by | Jobs | Writes |
| --- | --- | --- | --- |
| `none` | `POST /admin/resume` | run | accepted |
| `draining` | `POST /admin/drain` (never loosens `read_only`) | running ones finish, none starts, queued ones wait; no wake is claimed | accepted |
| `read_only` | `POST /admin/read-only` | none starts | refused: `503`, `{"error": "updating"}` |

- **One place each.**
  - The worker's job fetch (`PausableJobManager` in `jess/jobs/queue.py`) finds no job while paused, and its loop over
    wakes claims none (`jess/worker/wakes.py`).
  - `Database.transaction()` makes every transaction read-only while Jess is, so PostgreSQL refuses any write, from a
    route, a job or a job it queues, and the write raises `JessIsUpdatingError`, which the API answers with the `503`.
  - A new route or job needs nothing of its own, unless it is outside the guard's write and changes something outside
    the database before it writes there: it first calls `refuse_while_read_only(session)`, as saving a secret's value
    (`jess/api/secrets.py`) and finishing a sign-in at Google (`jess/api/oauth.py`) do.
- **Exact switches.** Each fetch and each transaction holds an advisory lock shared; a change that tightens the pause
  takes it exclusively, so it waits for those under way, and everything after it sees the new state
  (`jess/db/pause.py`).
- **Interrupting.** `POST /admin/interrupt`, only while paused, asks the worker to cancel each running job: its
  transaction rolls back and it ends `aborted`, which is Jess's "interrupted"; procrastinate never runs it again. A
  routine's run cut short this way is marked interrupted by the loop's next pass once the pause is lifted, and its wake
  is due again. `GET /admin/drain-status` gives the state and how many jobs are running.
