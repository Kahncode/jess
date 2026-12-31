# Backend conventions

How the Python side of Jess is laid out and written: the API, the worker and the host tools. The target design is in the [technical spec](../spec/technical/01-backbone.md) (§1.8, §1.11, §1.14, §1.17) and its [data principles](../spec/technical/02-data.md) (§2.1); this guide is how the code follows it.

## Package layout

| Folder | What it is | May import |
| --- | --- | --- |
| `jess/` | The app: the API (`jess/api/`), the worker (`jess/worker/`), the job queue (`jess/jobs/`), the [command layer](#commands) (`jess/commands/`), the [tools](agent-runs.md) of its agents (`jess/tools/`), the [providers](secrets-and-providers.md#providers) of your accounts (`jess/providers/`), calling models ([`jess/ai/`](calling-models.md)), the [loop of its agents](agent-runs.md) (`jess/agents/`), [searching and reading the web](../as-built/web-research.md) (`jess/web/`), the [chat](../as-built/chat.md) (`jess/chat/`), what [other people's words](../as-built/outside-words.md) go through before a model (`jess/outside/`, which never imports `jess/tools/`), reading [files made by someone else](../as-built/sources.md#the-process-that-reads-a-document) in a process that can reach nothing (`jess/parsing/`), running a program in the [sandbox](../as-built/sandbox.md) (`jess/sandbox/`), checking the [script library](scripts.md) and installing its packages (`jess/library/`, with what a new instance starts with in `seed/`), signing in (`jess/access/`: passkeys, setup codes, devices), the [data repository](#the-data-repository) (`jess/data_repo.py`), the [solver](../as-built/scheduling.md#the-solver) (`jess/solver/`, pure: it imports nothing else of Jess), the user's theme files (`jess/theme.py`, its `theme.json` in `jess/theme_json.py`), the assistant's name from it (`jess/assistant.py`), the database (`jess/db/`) and the migrations (`jess/migrations/`). | `shared` |
| `shared/` | The library under the app: settings, logging, request IDs, the event loop, what `jess` and `secrets` say to each other (`shared/secrets_contract.py`, `shared/forward_contract.py`, `shared/sign_in_contract.py`, `shared/calendar_contract.py`, `shared/mail_contract.py`, `shared/heartbeat_contract.py`, `shared/approval_contract.py`, `shared/effect_contract.py`, `shared/stream_contract.py`, `shared/models_contract.py`, `shared/push_contract.py`, `shared/home_contract.py`), what `jess` and `sandbox` do (`shared/sandbox_frames.py`), and the local backups' files (`shared/backups.py`). | nothing of Jess |
| `host/` | The host tools, an independent package (`jess-host`, module `jess_host`) with the `jess` command. Linux only. | nothing of Jess |
| `jess_backups/` | The `backups` container (tech §2.8): the database's nightly full backup with wal-g, in Jess's image. Why it is a container of its own is in its `__init__.py`. | `shared` |
| `jess_secrets/` | The `secrets` container (tech §1.2, §6.1): the vault, secure fields, the broker, the sign-ins to Google accounts and to MCP servers, the backups' copy to your bucket, the heartbeat's pings and their service, in Jess's image. Why it is a container of its own is in its `__init__.py`. | `shared` |

import-linter enforces the last column (`[tool.importlinter]` in `pyproject.toml`); CI runs it. Each container of Jess's own code but `jess` gets its own top-level folder, and its own contract that it never imports `jess`. `jess_brain/`, the [`brain` container](../as-built/stack.md#compose-stack), has its own image too, of the standard library alone, so it doesn't import `shared` either. `jess_sandbox/`, the [`sandbox` container](../as-built/sandbox.md), is the same, but for the frames of its connection with Jess (`shared/sandbox_frames.py`). The contracts of `jess/solver` and `jess/parsing` list what each may not import by name, so whoever adds a module directly under `jess/` adds it to both.

The API and the worker are two processes of one image (`jess/Dockerfile`), started by `python -m jess`:

| Command | Runs |
| --- | --- |
| `python -m jess api [--reload]` | the API, served by uvicorn |
| `python -m jess worker` | the job worker, and its tick |
| `python -m jess migrate <alembic command>` | the migrations, as the owner account |
| `python -m jess healthcheck api\|worker` | the container's health check: exit 0 when healthy |
| `python -m jess setup-code` | a new setup code, printed on its own line: `jess setup-code` runs it in the `api` container |
| `python -m jess secrets [create-key\|recovery-kit\|rotate-key\|new-vault\|fetch\|write-rules\|mail-rules\|drive-rules\|create-egress-keys\|egress-rules\|push-rules\|healthcheck]` | the `secrets` container: its service, its key's one-shot step, the recovery kit for `jess recovery-kit`, a new key for `jess rotate-key`, a new vault for `jess new-vault`, backups back from the bucket for `jess go-back`, `jess restore` and its monthly test, the calendar write rules, the rules for mail, and what allows an effect, tried for `jess doctor --security`, the one-shot step of the [sandbox proxy's keys](../as-built/egress.md#keys-of-the-proxy), the rules for what a run may reach and for [notifications](../as-built/notifications.md), tried for the same check, its health check ([Secrets](secrets-and-providers.md#secrets)) |
| `python -m jess data [save\|go-back\|return-to\|restore]` | the data repository while Jess is stopped, for `jess go-back` and `jess restore` |
| `python -m jess backups [now\|install-wal-g]` | the `backups` container: its nightly full backup, one now, or the one-shot step that gives PostgreSQL wal-g ([as built](../as-built/backend.md#local-backups)) |
| `python -m jess home-probe` | whether the [home route](../as-built/home-route.md#the-self-check) still keeps out of your tailnet, as JSON: exits 1 if not; `jess doctor --security` reads it |
| `python -m jess send-probe` | whether each mailbox's sign-in could send mail, as JSON; nothing is sent: `jess doctor --security` reads it |
| `python -m jess confined [PATH…]` | what the process that reads files can reach, tried from inside it, as JSON: exits 1 if anything got through ([as built](../as-built/sources.md#the-process-that-reads-a-document)) |
| `python -m jess sandbox-probe` | what a run in the [sandbox](../as-built/sandbox.md) could reach, tried from inside runs, as JSON: exits 1 when a rule doesn't hold. `jess doctor --security` reads it |
| `python -m jess routes` | the API's routes under `/api` as JSON, with whether each is public: `jess doctor --security` reads it |

In the image, the API also serves the built web app at every address no route answers, except under `/api`, where every new route goes (`jess/api/web_app.py`, `web.dist`; the [front-end guide](frontend.md), Addresses). Neither `api` nor `worker` runs the migrations: they are a step of their own, before the app starts (§1.11). `python -m jess` sets the umask to `002` before anything else, so files Jess writes are group-readable and group-writable (§1.14).

## Settings

- Typed in `shared/core/config.py` (what every app needs) and `jess/settings.py` (Jess's own sections). Every section is a `Section`: frozen, and an unknown key is an error.
- Values come from environment variables first, then `.env`, then the YAML file that `CONFIG_YAML_PATH` names: `jess/config/config.local.yaml` in development, `config.prod.yaml` in the image (`config.prod.migrate.yaml` for the migrations' step), `tests/config.yaml` in tests. In production the database passwords are mounted secret files that these configs reference, never environment variables ([deploy/compose.yaml](../../deploy/compose.yaml)). A nested key is overridden with `__`: `DATABASE__URL` sets `database.url`.
- In YAML, `${NAME}` is the environment variable `NAME`, or the content of the file at path `NAME` (a mounted secret).
- A missing, misspelled or mistyped setting stops the process at startup. Secrets are `SecretStr`, so they never show in a `repr`, a log or a validation error.
- A new setting ships in its safe position: the default is the one that holds if nobody touches it.

## Database accounts

Two PostgreSQL accounts per instance (§1.11, §2.1):

| Account | Used by | Can |
| --- | --- | --- |
| `jess_owner` | `python -m jess migrate` only (`database.owner_url`) | owns the database, its schema and every table |
| `jess_app` | the API and the worker (`database.url`) | read and write rows; create, alter or drop nothing, not even a temporary table. On a server, also call `pg_switch_wal()`, a right the `backups` container gives it, not a migration ([as built](../as-built/backend.md#local-backups)) |

Both exist before the first migration: [dev/postgres/10-roles.sql](../../dev/postgres/10-roles.sql) creates them with development passwords, and [20-database.sql](../../dev/postgres/20-database.sql) the `jess` database owned by `jess_owner`. The first migration then revokes everything `PUBLIC` had, and grants `jess_app` the rows of every table the owner creates from then on (`ALTER DEFAULT PRIVILEGES`). Row-level security keeps `jess_app` to the rows of one user ([User data](#user-data-and-row-level-security)).

## Sessions and transactions

One transaction per unit of work: a request or a job. It commits when the work ends and rolls back when it raises, so a failed request or job leaves none of its writes and none of the jobs it queued.

- **Routes** take a `Session` (`jess/api/dependencies.py`). FastAPI opens the transaction before the route and ends it when the route returns, before the response is sent: a client never sees a success whose commit failed. Raising, `HTTPException` included, rolls it back. Never call `commit()` or `rollback()` in a route.
- **Jobs** get their session as their first argument (below).
- **Elsewhere** (the tick, a script): `async with database.transaction() as session:`, from `jess.db.database.Database`; `transaction(user_id=...)` acts for that user.
- What must start only once the transaction is committed, such as a chat's turn, is given to `after_commit(session, callback)`: it never runs after a rollback. Prefer a job, which outlives the process.
- Every transaction is under the [update pause](#update-pause). Only the worker's tick, the admin API's own state and the worker's claim of wakes (which applies the pause itself, after the job-starts lock: `wakes_may_be_claimed`) pass `transaction(ignore_pause=True)`: never add another.
- Sessions are SQLAlchemy 2 `AsyncSession`s on psycopg 3, the only driver. A URL may name any driver: `sqlalchemy_url` and `libpq_url` set the one each library needs. Objects stay usable after the commit (`expire_on_commit=False`).
- Models are in `jess/db/models.py` (items and their side tables in `jess/db/item_models.py`, decision cards in `jess/db/decision_models.py`, change sets in `jess/db/change_models.py`, the [keys of your other agents](../as-built/agent-keys.md) and what they work on in `jess/db/agent_models.py`, [Jess's work on tasks](../as-built/own-tasks.md) in `jess/db/item_work_models.py`, what you add until it is sorted in `jess/db/capture_models.py`, [the files you add](../as-built/sources.md) and their text in `jess/db/source_models.py`, [what you import](../as-built/imports.md) in `jess/db/import_models.py`, the time engine's in `jess/db/time_models.py`, what a run did and read in `jess/db/run_models.py`, chats in `jess/db/chat_models.py`, repeating series in `jess/db/series_models.py`, conditions and reminders in `jess/db/reminder_models.py`, the secret inventory in `jess/db/secret_models.py`, connected accounts and calendars in `jess/db/connection_models.py`, the copy of their events in `jess/db/calendar_models.py`, [mail](../as-built/mail.md) in `jess/db/mail_models.py`, [what its sorting made of each email](../as-built/mail-sorting.md) in `jess/db/mail_sorting_models.py` and the meetings agreed in them in `jess/db/mail_meeting_models.py`, [the threads followed](../as-built/mail-follow-ups.md) in `jess/db/mail_follow_models.py`, the [times offered](../as-built/scheduling.md#free-times-for-a-meeting) for one in `jess/db/offered_time_models.py`, [the notes before one](../as-built/meeting-notes.md) in `jess/db/meeting_note_models.py`, the Jess calendar and the note of each calendar write in `jess/db/calendar_write_models.py`, [effects](../as-built/effects.md), your trust rules, yeses and noes in `jess/db/effect_models.py`, what Jess counts to learn from in `jess/db/learning_models.py`, the approved cleanups of the bucket and the restore tests in `jess/db/backup_models.py`, places in `jess/db/place_models.py`, models, their prices, the costs and your limits in `jess/db/model_models.py`, the devices that take [notifications](../as-built/notifications.md) in `jess/db/push_models.py`, each notification with its reason in `jess/db/notification_models.py`, what is kept of [what you never get to](../as-built/slow-burn.md) in `jess/db/slow_burn_models.py`, your settings and shortcuts in `jess/db/settings_models.py`, how to work with you and the soul file in `jess/db/agreement_models.py`, the versions of the [brain](../as-built/brain.md)'s pages and what is kept of their facts in `jess/db/brain_models.py`, [how you write](../as-built/writing.md) and its interview in `jess/db/writing_models.py`, [people and companies](../as-built/people.md) in `jess/db/people_models.py`, when you were in touch with them in `jess/db/contact_models.py`, windows, scheduling rules and how you get around in `jess/db/scheduling_models.py`, the weekly objectives, the planned blocks, travel blocks, the planner's runs and the tables later milestones fill in `jess/db/planning_models.py`, routines in `jess/db/routine_models.py`, [the weekly review](../as-built/weekly-review.md) in `jess/db/review_models.py`, all imported by `models.py`), on the base of `jess/db/base.py`, with fixed constraint names. Write ids in Python with `uuid.uuid7()`. Ids, times and `user_id` follow §2.1: UUIDv7, `timestamptz` in UTC, `user_id` on every row of user data. System tables (such as `worker_ticks`) belong to the instance and have no `user_id`.

## User data and row-level security

Every table with a `user_id` is under row-level security (§2.1): the app account sees and writes only the rows of the user its transaction acts for, and none while it acts for nobody. The user is set once per transaction (`jess.db.user`): for a request under `/api`, from its sign-in session; for a job, from the transaction that queued it; elsewhere, with `database.transaction(user_id=...)`. One instance has one user: `create_user` refuses a second.

A new table of user data, in its migration:

```python
from jess.migrations.user_data import protect_user_rows, record_changes, run_sql_script

run_sql_script(protect_user_rows("items") + record_changes("items"))  # record_changes(table, key="id")
```

- `protect_user_rows`: the row-level security policy on `user_id`. Every table with a `user_id` needs it: `tests/test_user_data.py` checks, with no user and with another user's id, that the app account reads and writes no row of any of them, and fails for a table it finds empty, so give the new table a row in `tests/user_rows.py`: add a command whose `example` writes in it to `FILLING`, or, for a table no command writes yet, write it in `fill_planning_tables`.
- `record_changes`: the command layer's trigger. Every table with a `user_id` has it, except the bookkeeping tables of `jess.db.user.BOOKKEEPING_TABLES`; a test checks that too. Its key is the table's one-column primary key, a UUID.
- `jess.migrations.user_data` also has the columns and keys these tables share (`user_id_column`, `user_fk`, `item_fk`, `created_at_column`) and `run_sql_script`, for revisions from `0004` on.

## Commands

Every write of user data is a command (§2.1, `jess/commands/`). A write to a recorded table outside one fails: the trigger refuses it (SQLSTATE `JS001`).

```python
class RenameSpace(Command[SpaceView]):
    command = "spaces.rename"  # unique and stable: change sets store it
    space_id: UUID
    name: SpaceName

    async def apply(self, session: AsyncSession) -> Done[SpaceView]:
        ...  # read and write with SQLAlchemy, in the caller's transaction
        return Done(f'Renamed the space "{old}" to "{self.name}"', view, space_id=view.id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        created = await execute(session, CreateSpace(name="Before"), actor=Actor.YOU)
        return cls(space_id=created.value.id, name="After")


done = await execute(session, RenameSpace(space_id=space_id, name="Office"), actor=Actor.YOU)
done.change_set_id, done.value  # the change set, None if nothing changed; what apply returned
```

- **Typed:** a command is a frozen Pydantic model; a route may take it as its body. Its module is imported by `jess/commands/__init__.py`, which registers it.
- **Recorded:** `execute` runs `apply` in a savepoint of the caller's transaction, under a change set. The trigger records each row's values before and after; several writes to one row make one change. Then the change set is written: the actor (`you`, `jess`, `system`, `agent`), the summary in plain words, the space (a plain tag), the command's name. A command that changes nothing records nothing.
- **Refused:** raise a `CommandError` (409) or `NotFoundError` (404) subclass with a `code`: the savepoint rolls back, and the API answers `{"error": code, "detail": ...}`.
- **Rules across rows:** a rule the database keeps over several rows, such as an item never inside itself, is a constraint trigger or key `DEFERRABLE INITIALLY DEFERRED`, so a command may pass through a broken state. `execute` and `undo` check them before the command ends (`check_rules`): a broken one refuses it as `RuleBrokenError` (409 `rule_broken`, with the `rule`), in its savepoint, and never fails the commit. A trigger names its rule in the `HINT` of an error with a `JS0nn` SQLSTATE; a key, in `RULE_KEYS` of `jess/commands/refused.py`. A command checks the rule first itself, for a clearer refusal; the database's check also covers undo. A command that changes the items' parents or `blocks` links takes the user's tree lock (`lock_tree` of `jess/commands/items/common.py`, `jess_lock_item_tree()` in SQL) before it locks any row, so two transactions can't build a loop together; undo takes it too, first, for a change set that touched `items` or `item_links`. The database's loop checks take it too, but only when the tree changes (an item's parent changed, a `blocks` link written): taken on every write of an item, after the command's row locks, it would wait in the reverse order and deadlock.
- **Who acts:** while a command runs, the transaction setting `jess.actor` holds its actor, beside `jess.change_set_id`, for triggers that write history, such as an item's status change in `item_events`. A command that is your word, such as confirming an address someone claims, sets `only_yours = True`: `execute` refuses it to any other actor (409 `only_yours`). **Your other agents:** in the transaction of a [key](../as-built/agent-keys.md), `execute` takes only commands that set `agents_right` (`AgentsRight.ADD` or `UPDATE`, `jess/commands/actors.py`) to a right the key has, with `actor=Actor.AGENT`; all others are refused (403 `not_for_agents`), and so is undo. A new command is closed to them until it sets it. `Actor.AGENT` is refused anywhere else.
- **What follows your rows,** kept beside them for the engine, such as a routine's next wake: `follow_tables(tables, follower)` (`jess/commands/followers.py`) runs it at the end of each change set that wrote in one, an undo's too, as part of it.
- **Undo:** never write one. `undo(session, change_set_id, actor=...)` puts every old value back as a new change set, only while every value the change set wrote is still current (D53), and raises `ChangedSinceError`, naming what changed, otherwise. It locks the change set and the rows it compares, so two undos apply once and no write slips in between. Rows that go for good, the passages of files (`_GOES_FOR_GOOD` in `jess/commands/changes.py`), aren't compared: those still there are put back, and one deleted since never refuses the undo. A change set that wrote in a calendar is undone with `undo_change_set` of `jess/commands/calendars/undoing.py`, which takes any change set; `undo` refuses it (`wrote_events`).
- **Files with the rows:** a command that also writes files reads and writes them in `apply`, its row first. It raises `ReadAgainError` when a file changed since it read it: `execute` then starts it over, and after three tries refuses it (409 `changed_meanwhile`). `prepare(session)` runs before each try, outside the command's change set, for what must be recorded on its own first; its `ChangeSetRow` has `of_run=False`, so in a run it stays apart from the run's own changes. `on_failure(session, take_back)` (`jess/db/database.py`) puts the files back should the transaction fail; write them with `in_thread_to_its_end(work)`, which a cancellation waits for, never `asyncio.to_thread`, and register `take_back` inside `work`, once they changed; `data_root(session)` is the data folder. The [brain](../as-built/brain.md)'s commands work so.
- **Tested once:** `example` sets up what the command needs, through other commands, and returns one to run. `tests/test_commands.py` runs every registered command, undoes it and compares the database with the start, so a new command needs no test of its own for that.
- **Failures** that Activity shows, such as a calendar that can't be read, are recorded with `record_failure`: a change set with no changes, never undoable.
- **Final:** a command that records something done outside Jess sets `final = True`: Activity shows it, and undo refuses it (409 `not_undoable`), as putting the rows back would take nothing back. One that wrote no recorded row, such as the deletion of a file, returns its `Done` with `entry=True` to be in Activity.
- **History** that is never undone, such as a note in an item's update log (append-only, not recorded), is written beside a change set with no changes from `record_entry`, so Activity shows it.
- **Undo refused by the database:** when the old values break a key, because something written since depends on them or took their place, undo answers 409 `conflicts` and changes nothing.

## Decision cards

Anything that needs the user asks with a card (`jess/commands/decisions/`, features §9b). Register its kind once, at import, with its template and the command each answer runs:

```python
class ItemPriority(DecisionKind):
    name = "items.priority"  # stored with each card: never rename it
    template = Template.CHOOSE

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        return ChangeItem(item_id=card.item_id, priority=answer.option)  # runs in the answer's change set


register_kind(ItemPriority())
await execute(
    session, RaiseDecision(kind="items.priority", matter_key=f"priority:{item_id}", payload=...), actor=Actor.JESS
)
```

- **One card per matter:** `matter_key` names the matter, `material` the state it is raised with. Raising it again with the same `material` changes nothing, even once the card was answered or dismissed. An approval raised with `again_after_yes` is asked again after a yes: only for a change that you made and then took back.
- **What it is about:** `about`, given to `RaiseDecision`, keeps typed data of the kind's own with the card, for its `beside` and its answer. An answer that writes in a calendar does it in the kind's `carry_out`, in the request, as one change set with the answer (`jess/commands/planning/answering.py`). It may also leave the card open, with `again=True` and new words, when what it offered is gone. When what a yes does waits while Undo can take it back, the kind's `held` gives the seconds, sent as the answer's `held_s`: the app counts them down.
- **Whose words:** `words` says whether a card may hold someone else's words, in it or beside it (`CardWords`): none (`OURS`), those of its items (`ITEMS`), or those of the run that asked (`RUN`). Left out, it may (`OUTSIDE`), and a [chat about it](../as-built/chat.md#about-an-inbox-card) is tainted. Declare less only when code writes every word.
- **Approvals and text:** an `ApprovalKind` writes the whole card from the action in `describe`, or in `describe_for` when the card also says why Jess asks, from what code gives as `about`; raise it with `approval(kind, action, matter_key=..., expires_at=...)`. A yes runs exactly that action; no text from a model reaches the card. Any card's payload holds plain text and Markdown without HTML; never markup, styles or component names (D48).
- **Standing:** a kind with `standing = True` stays until what it asks for is done, which its own code sees: no answer or dismissal closes it, and it is always under This week. The recovery kit's is one (`jess/commands/secrets/recovery_kit.py`). With `by_time = True` too, it is listed by its time to decide by, as any other card: an account that stopped working is wanted now (`jess/commands/connections/incidents.py`). A kind that can be answered, but has no time to decide by and belongs under This week, sets `this_week = True` alone (`jess/commands/backups/cleanup.py`). **Later:** a kind with `stays = True` isn't closed by a dismissal: it loses its time to decide by and waits under No rush. The questions about [what you add](../as-built/captures.md#questions) are of this sort, and so is the one about a [task put off three times](../as-built/scheduling.md#what-slipped).
- **A time to decide by, or why not:** a kind's cards have a `decide_by`, or the kind says in `undated` why they have none: without either, `RaiseDecision` is refused. It is what [may interrupt the user](../as-built/notifications.md): a card notifies on its own, and nothing else asks for a notification. A failure of something the user depends on sets `notifies = NotificationKind.FAILURE`, with `depends_on` (the routine or connection "Less of this" is about) and, when one card can be about several incidents, `incident`. A routine that is one of the user's check-ins declares `check_in`, its title, and `tells_output` when its notification says its run's output: words of code alone, never of what it read.

## The API's guard

Every route under `/api` is behind `jess.api.guard.ApiGuard`, with nothing to add to the route:

- **Sign-in:** a route needs a session unless declared public with `@public`, under its route decorator; otherwise it answers `401`. The session is the cookie `__Host-jess_session` (httpOnly, Secure, SameSite=Strict), stored only as its token's SHA-256 (`jess.api.sessions`), opened by a passkey, and ends after 90 days without use or when that passkey is removed. Only the five routes of signing in are public (with `GET /api/setup`, whether the instance is fresh), and `GET /api/manifest.webmanifest`, the web app's manifest, Jess's own without a session (tech §1.19); `jess doctor --security` fails on any other, and on a route that answers without a session.
- **Outside it:** `GET /oauth/google/callback` (`jess/api/oauth.py`), where Google sends the browser back without the session's cookie, and `GET /oauth/callback` beside it, for the [servers you connect](../as-built/services.md#signing-in). The sign-in's one-time state proves the request instead ([as built](../as-built/backend.md#connected-accounts)). **Your other agents:** a request with `Authorization: Bearer` is another guard's, `jess.api.agent_guard.AgentGuard`: it takes the [key of an agent](../as-built/agent-keys.md) in place of the session and the CSRF header, and makes the request's transaction the agent's. It opens only the routes declared `@open_to_agents("read")` (or `"add"`, `"update"`, `"talk"`, `"any"`), under their route decorator, and answers `404` for all others. Those take no session. A write whose work goes on once it is committed, such as a message to Jess, is also declared `@answers_later(...)`, below that: what it names waits for the answer outside the transaction, and a repeat waits for the same one. A tool of `/mcp` has `later` for it. To open a new route, mark it; to open a new tool of `/mcp`, add it to `TOOLS` in `jess/api/agent_tools.py`. Either way, set `agents_right` on the command it runs, and add it to the list in `tests/test_agent_reach.py`, which fails on any it doesn't name. Never open decisions, approvals, rules, settings, secrets or effects (tech §1.20).
- **Origin:** every write needs the `Origin` header browsers send, equal to Jess's address (`web.address`), or answers `403` `origin`; public routes included.
- **CSRF:** every write (any method but `GET`, `HEAD`, `OPTIONS`) needs the header `X-Jess-CSRF: 1`, or answers `403`.
- **Idempotency:** every signed-in write needs an `Idempotency-Key` header, or answers `400`. The guard opens the write's transaction, which the route's `Session` shares, and stores the key, a hash of the request and the response in it. A repeat gets the first response; the same key with another request answers `422`; requests with one key wait for each other. Only a success is stored, and an answer of 400 or more rolls the transaction back. Keys are kept 30 days. Two kinds of route take no key: those declared `@relayed`, whose body may hold a secret's value ([Secrets](secrets-and-providers.md#secrets)), and a `POST` declared `@streamed` below its route's decorator, which changes nothing and whose answer must not be stored, such as the sound of what is read aloud. Its answer passes as it comes, and a repeat runs it again, so use `@streamed` for nothing else. **Shown once:** a write whose answer holds a secret, such as a new key, is declared `@shown_once`, under its route decorator. The answer is neither stored nor logged, and a repeat answers `409` `shown_once`.
- **Size:** a write's body over 64 MB, the largest recording's, or over `sources.max_file_mb` when that is more, answers `413`. What is over is read to the end and thrown away, up to 210 MB: a browser cut off while it sends sees a network that failed, never the `413`, and would send it again. A file is the body itself, never a multipart form, whose random boundary would make a resend another request.
- **Answers:** a write answers `Written`: the `change_set_id` it recorded, which Activity and `POST /api/activity/{id}/undo` take, its `summary`, which the app's undo line shows, and its `value`. `Written.of(done)` builds it from what `execute` returned.
- **The app's types** are generated from the routes and their models: after changing either, run `uv run scripts/api_client.py` ([front-end guide](frontend.md#the-api)). CI fails when they differ.

## Live updates

The app keeps one stream open, `GET /api/events` (tech §1.16): every change set writes an event in its own transaction, through a database trigger, so a change from a route, a job or an undo reaches every open app with nothing to add to the command or the job. `captures`, `sources` and `imports`, which change sets don't record, have triggers of their own. The event names the tables the change set wrote; the app refetches what reads them. A stream replays what a client missed from its `Last-Event-ID`, and says `reset` when it can't. The [as-built backend](../as-built/backend.md#live-updates) has the details. A run has a stream of its own, `GET /api/runs/{id}/events` ([chat](../as-built/chat.md#chats-and-turns)).

## Migrations

- Alembic, in `jess/migrations/`, configured in code (`jess/migrate.py`): there is no `alembic.ini`. Run `python -m jess migrate upgrade head`, or any Alembic command after `migrate`.
- Revisions are numbered: `uv run python -m jess migrate revision --rev-id 0002 -m "add items"` writes `jess/migrations/versions/0002_add_items.py`. Write them by hand, or start from `--autogenerate` and read what it wrote.
- Every revision has a working `downgrade`. `tests/test_migrations.py` applies all of them, rolls them back and checks the database is exactly as before (tables, types, routines, privileges), then applies them again; and it checks the models match the migrated schema.
- Until 1.0, migrations may be rewritten or squashed, released ones included, and stored data isn't converted (D104). From 1.0, a released migration is never edited, and migrations are expand/contract, so the previous image runs on the migrated database (§1.10, D42).
- procrastinate's schema is copied into `jess/migrations/sql/` at the version the first migration installed. Upgrading procrastinate means a new revision that runs the files of its `sql/migrations/` added since that version.
- SQL with several statements runs on the driver connection (`run_sql_script` of `jess.migrations.user_data`), so neither SQLAlchemy nor psycopg reads `:name` or `%` in it.

## The data repository

The data folder is one git repository (§1.13), and `jess.data_repo` alone runs git in it. Only the commands of `jess/commands/brain/` write the pages of `brain/` ([as built](../as-built/brain.md)), those of `jess/commands/writing/` the page of `writing/` ([as built](../as-built/writing.md)), those of `jess/commands/library/` the script library in `skills/` ([as built](../as-built/scripts.md)), and those of `jess/commands/skills/` the skills in `skills/prose/` ([as built](../as-built/skills.md)). Code that writes other files under `skills/`, `files/` or `theme/` then commits them, in a thread, as every call here blocks:

```python
await asyncio.to_thread(DataRepo(root).commit, Area.SKILL, "add triage")  # "skill: add triage"
```

- A commit takes everything that changed in the area's folder; `within=("draft", "live")` limits it to those paths of the folder. With nothing changed there is no commit, and it returns `False`.
- `save()`, `go_back(at)`, `return_to(commit)`, `write_bundle(path)` and `restore(bundle)` work on the whole repository ([as built](../as-built/backend.md#data-repository)). `committed(area)`, `content(blob)`, `content_at(commit, area, path)` and `history(area, path, limit)` read what the commits hold; `blob_id(content)` is the id git gives a content.
- A git command that fails raises `DataRepoError`: put back what the caller changed, or let it fail; never ignore it.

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

- A job that computes or waits for seconds is a `long_job(name=...)`: it has no transaction of its own, and opens short ones with the `Work` it gets as its first argument (`work.transaction()`). What it committed stays when it fails, so it records where it is, as the [planner's runs](../as-built/scheduling.md#replanning) do.
- `defer(session, task, **kwargs)` is the one way to queue a job; `defer_at(session, at, task, **kwargs)` queues it to run once `at` has come. The job's transaction acts for the user the caller's did, or for none. It queues on the session's own connection, so the job exists only if that transaction commits: the job and the data it needs commit together (§1.11). Arguments are keywords and stored as JSON.
- The highest priority starts first (`Priority`), then the oldest: `CHAT` for what you wait for, `ROUTINE` for every job that names none, `BACKGROUND`. The jobs of agent runs are queued with `queue_run`, never `defer` ([Runs of agents and their tools](agent-runs.md)).
- A job's name is what the queue stores: never rename it, or jobs already queued under the old name fail.
- Jobs are declared under `jess/commands/`, which the worker imports (`import_paths` of `jess/jobs/queue.py`): a job declared elsewhere is never found.
- A job runs in its own transaction, given as its first argument. When it raises, its writes and the jobs it queued are rolled back and the job is marked failed.
- Waiting never holds a worker: a job that needs an answer stores its state and ends (§1.8).
- The worker writes a tick to `worker_ticks` every `worker.tick_interval_seconds`. `/ready` reports the worker as stale once the last tick is older than `worker.stale_after_seconds`.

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

- Register it at import, in a module under `jess/commands/`. Its name is stored with its runs: never rename it. Look one up with `routine_named`, never in `ROUTINES`: one [made of parts](../as-built/routines.md) is kept in the database. A routine is off until a test-fire of it worked (`try_routine`), but for [the routines Jess ships](../as-built/brief-and-wrap.md#how-they-come); then it runs at each next time, claimed once by the worker's loop. Every run records one of the five results and its output; a script that raises is `failed`, with its writes rolled back. A script never waits for an answer: like a job, it stores what it needs and ends.
- **An account:** a need that is one names it (`connection="google:<id>"`, as `needs_secret` does), so Automations offers to reconnect it when the routine fails.
- **Preflight:** a run whose routine lacks one of its `needs` (or whose script is gone) is `blocked`: its script doesn't run, it waits for its next time, and one card says what is missing.
- **Skip:** a run whose every source returns a change marker, all as they were at its last run, which worked, is `skipped`. A source that returns `None` can't tell, so the routine always runs. A marker is a value that changes whenever its source does: a condition's saved state, or for the calendars `calendar_changes()` (`jess/commands/calendars/markers.py`), of all of them or of those its `reads` names. It tells what changed in them, not that the days moved on: a routine about today's events needs another source for the day.
- **Late:** a wake that came due while Jess was offline runs once, late, within the routine's `late_limit`, for the latest of its times; past it, it joins the one missed card instead (`jess/commands/runs/missed.py`). Declare a limit only when the routine's use is tied to a time. One that tells what another job is still working out declares `holds_back`, which delays its start by three minutes at most. After a restart, only `worker.catch_ups_at_once` catch-ups run at once, and a routine with `calls_model=True` waits `worker.model_wakes_after_start_seconds`.
- **Stopping:** a pause (its own or its space's), a skip and a move are values of the routine's row, applied as its times come (`jess/commands/runs/holds.py`): a routine needs nothing of its own for them, as long as `next_time` gives its schedule.
- **Failures** never need code of their own: a failed run is retried after 30 s, 1 min, 5 min, 15 min and 60 min, then at its next time, and failures with one signature (the output without ids, times and numbers) raise one Inbox card on the second in a row (`jess/commands/runs/alerts.py`). Keep what tells two problems apart in the words of the output, and what changes between tries in numbers and ids. A routine whose failures are all one problem to the user, whatever stops it, declares `failure_card`: its card in its own words and answers, and one card for all of them (`jess/commands/backups/off_site.py`).

## Conditions and reminders

A condition is a cheap check in code that wakes Jess only when it comes true (`jess/commands/conditions/`, tech §3.3):

```python
async def page_changed(session: AsyncSession, condition: Condition, saved: str | None, now: datetime) -> Checked:
    digest = ...  # read what the condition names, in code
    return Checked(fire=saved is not None and digest != saved, state=digest)  # the state is kept for the next check


register_check(Check(name="pages.changed", interval=timedelta(minutes=15), run=page_changed))
```

- Register it at import, from a module `jess.commands` imports, such as the reminders package (`jess/commands/reminders/__init__.py`) or the calendars'. Its name is stored with each condition, in a check constraint of `conditions.kind` with the columns it reads: a new check is a migration too. Never rename one.
- The state is a few KB at most (4,096 characters), compared in code; a check never calls a model. A check that raises is logged and waits for its next time; the deadline still holds. `Checked(deadline=…)` moves the deadline (`conditions.move_deadline`).
- A condition is written with `add_condition` in the change set of the command that sets it, and fires once (`conditions.fire`). What its firing does is its owner's: a reminder raises its card. Reminders are the only owner.
- A reminder's wake is computed by the database from the rows it depends on ([as built](../as-built/backend.md#reminders-and-conditions)): a command never writes it. A new fact a reminder's moment depends on gets a trigger calling `jess_sync_reminder_wakes(item)`.

## Update pause

The host updater pauses Jess around an update (§1.10, D40), through the admin API (`jess/api/admin.py`). The state is one row of `update_pause`, so it survives restarts, and only the updater changes it: Jess never lifts it itself, at startup neither.

| State | Set by | Jobs | Writes |
| --- | --- | --- | --- |
| `none` | `POST /admin/resume` | run | accepted |
| `draining` | `POST /admin/drain` (never loosens `read_only`) | running ones finish, none starts, queued ones wait; no wake is claimed | accepted |
| `read_only` | `POST /admin/read-only` | none starts | refused: `503`, `{"error": "updating"}` |

- **One place each.** The worker's job fetch (`PausableJobManager` in `jess/jobs/queue.py`) finds no job while paused, and its loop over wakes claims none (`jess/worker/wakes.py`). `Database.transaction()` makes every transaction read-only while Jess is, so PostgreSQL refuses any write, from a route, a job or a job it queues, and the write raises `JessIsUpdatingError`, which the API answers with the `503`. A new route or job needs nothing of its own, unless it is outside the guard's write and changes something outside the database before it writes there: it first calls `refuse_while_read_only(session)`, as saving a secret's value (`jess/api/secrets.py`) and finishing a sign-in at Google (`jess/api/oauth.py`) do.
- **Exact switches.** Each fetch and each transaction holds an advisory lock shared; a change that tightens the pause takes it exclusively, so it waits for those under way, and everything after it sees the new state (`jess/db/pause.py`).
- **Interrupting.** `POST /admin/interrupt`, only while paused, asks the worker to cancel each running job: its transaction rolls back and it ends `aborted`, which is Jess's "interrupted"; procrastinate never runs it again. A routine's run cut short this way is marked interrupted by the loop's next pass once the pause is lifted, and its wake is due again. `GET /admin/drain-status` gives the state and how many jobs are running.

## Health

- `GET /health`: the process is alive, and which build it is: `{"status": "ok", "version": …, "commit": …}`. It never touches the database. The image sets the version and commit from its build (`APP_VERSION` and `APP_COMMIT`, see [releasing](releasing.md)); elsewhere they come from the config file, and the commit is `unknown`.
- `GET /ready`: 200 when the database answers and the worker ticked recently, 503 otherwise. The body reports each separately: `{"database": "ok" | "unavailable", "worker": "ok" | "stale" | "unknown", "seconds_since_worker_tick": …}`. It answers within 2 seconds, even when the database hangs.

## Models, secrets and providers

How code calls a model, and what it is charged to: [Calling a model](calling-models.md). How code uses a secret, reaches Google and talks to the providers of your accounts: [Secrets and providers](secrets-and-providers.md).

## Event loop and Windows

psycopg's async mode doesn't support Windows' default event loop. Every process runs on the selector loop, on every OS (`shared/core/event_loop.py`): uvicorn through its `loop` option, the worker through `shared.core.event_loop.run`, and async tests through the `pytest_asyncio_loop_factories` hook in `tests/conftest.py`. Code that starts its own loop uses `shared.core.event_loop.run`, never `asyncio.run` alone. Starlette's synchronous `TestClient` runs its own loop: tests that reach the database use `httpx2.AsyncClient` with `ASGITransport` instead.

## Logging

- structlog, configured by `shared.core.logging.configure_logging`: a colored console in `local`, JSON lines elsewhere. Get a logger with `get_logger()`; pass values as keywords, never in the message.
- Each request has an ID (`X-Request-ID`), on every log line of the request. Headers, query parameters and JSON keys that look like secrets are masked by name (`shared/core/log_masking.py`); a secret under an ordinary name is not, so never log one. A route whose query or body is private, such as a search typed letter by letter, is declared `@unlogged`, under its route decorator (`jess/api/guard.py`).

## Tests

- pytest, with pytest-asyncio (`asyncio_mode = "auto"`), pytest-randomly (random order every run), pytest-xdist (six processes, each with its own server) and a 60-second timeout per test. The processes must collect the same tests, so a parameter of `parametrize` is never random. `-n 0` runs them in one process, for a debugger.
- Database tests run on a real PostgreSQL, never a mock: each gets a database with nothing of another test in it (`empty_database`, or `migrated_database` at the latest revision, a copy of one database migrated once per process). After the test, a migrated one is cleared, renamed and given to a later test (`tests/databases.py`), or dropped when the test changed its schema, its rights or the migrations' rows, or once 20 tests had it. The copy has the same rights, those on the database itself included, which `tests/test_migrations.py` checks. Every engine of a run shares its compiled SQL (`sql_compiled_once`), and every app shares the API's routes, worked out once (`routes_worked_out_once`, both in `tests/conftest.py`), so never change them in a test. `settings` and `database` give the app account's view of it, as the API and the worker have it.
- The server is a throwaway one the tests start from the installed PostgreSQL binaries (`pg_ctl`, found through `pg_config`, `PATH` or the Windows install folder), so no Docker is needed. With `JESS_TEST_DATABASE_URL` set to a superuser URL, the tests use that server instead, such as the one of `compose.dev.yaml` (`postgresql://postgres:postgres@localhost:5432/postgres`); CI does this with a PostgreSQL 18 service, in five parallel jobs that share out the test files, each with its own. It takes `-n 0`, and pytest refuses to start without it: the event log waits for the transactions still running on the whole server, so one process would hold back another's events.
- The worker is tested for real: `run_worker(settings, wait=False, install_signal_handlers=False)` runs the jobs already queued, then returns.
- The quality gates of [AGENTS.md](../../AGENTS.md) apply: anything the security model depends on has a security test, such as the app account's refused statements in `tests/test_migrations.py`.
- A signed-in client: the `api` fixture, or `signed_in_token(session)` for a session opened by a stored passkey. Writes carry `write_headers()`: Jess's test address (`https://jess.test`) as `Origin`, the CSRF header and an idempotency key. Passkey ceremonies use the virtual authenticator of `tests/authenticator.py`.
