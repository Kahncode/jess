# Backend, as built

Built from the owner's FastAPI template, without its Google Cloud, file storage and API-key parts. How to work on it:
[the backend guide](../guides/backend.md).

| Page | What it covers |
| --- | --- |
| [Routes](routes.md) | The API's routes, and the admin API for the host updater |
| [Tables](tables.md) | The tables of the database |
| [Items, commands and decision cards](commands.md) | The rules of items, the command layer with its commands, decision cards, and the time engine's cards in the Inbox |
| [The time engine](time-engine.md) | Routines and wakes, repeating series, reminders and conditions, automations |
| [Signing in and secrets](secrets.md) | Passkeys and setup codes, and the `secrets` container with its vault |
| [Accounts, calendars and places](calendars.md) | Connected accounts, the copy of their calendars, writing in them, and places |
| [Backups](backups.md) | Local backups, going back to a time, the restore test, the copy in your bucket, the outside heartbeat |

## Processes

`python -m jess api` and `python -m jess worker`, two processes of the image built from `jess/Dockerfile`. The image has
no user of its own and runs under any UID and GID; both processes set the umask to `002`.

## Database

- PostgreSQL 18 through psycopg 3, one transaction per request or job.
- Two accounts: `jess_owner` for the migrations, `jess_app` for the processes, which owns nothing and changes no schema.
- Every table with a `user_id` is under row-level security: `jess_app` reads and writes only the rows of the user its
  transaction acts for, set from the request's session or the job's queuing transaction.

## Jobs

- Declared with `@job`, queued with `defer`, or `defer_at` for a later time, in the caller's transaction.
- The worker imports `jess.commands`, where jobs are declared, such as `decisions.expire`, `runs.run` and
  `secrets.expiring`.
- The highest priority starts first: what you wait for, such as a replan, then a routine's, which is every job that
  names none, then the background's.

## Host tools

The `jess` command, with:

- `jess doctor --security` ([self-check](self-check.md));
- `jess install` and `jess restore` ([installer](installer.md));
- `jess update`, `jess status` and `jess layout` ([updater](updater.md)), and `jess go-back`
  ([updater](updater.md#going-back-to-a-time));
- `jess setup-code` ([signing in](secrets.md#signing-in));
- `jess recovery-kit`, `jess rotate-key` and `jess new-vault` ([secrets](secrets.md#secrets)).

`jess_host.image_signature.verify_image` accepts an image digest only when cosign verifies the release workflow's
signature of it, and refuses on any doubt.

## Health checks

- `python -m jess healthcheck api` calls `/health`.
- `healthcheck worker` reads the heartbeat file the worker touches after each tick it records (`worker.heartbeat_path`,
  set in the image only).
- `secrets` is asked `/health` with the standard library alone, under its half CPU.
- Each check that starts Python has 30 seconds: on a busy server, starting it takes several.

## CI

All behind `ci-ok`:

- secret scan, ruff, import-linter, pyright, actionlint, the limit of 300 lines for a code file, the design checks, and
  pytest on PostgreSQL 18;
- the [web app's checks](frontend.md);
- the three images built and run as the [production stack](stack.md), serving the web app;
- `jess install` run on the runner with Tailscale and cosign faked ([installer](installer.md));
- the version and commit of Jess's image, in its labels and `/health`.

On a pull request, the `paths` job runs only the jobs its changed files need: docs alone run the secret scan, mockups
the lint and web jobs, the web app those and the production stack.

A push to `main` runs them all, except the `fact` job: it checks that fact can load `.fact/` (its config, prompts,
schedules and sandboxes for this project), against fact's `main`, only on a pull request that changes that folder or
`ci.yaml`, so that a change in fact never blocks a release.

## Releases

The manual Release workflow (`.github/workflows/release.yaml`), on `main` for a commit whose CI passed, after the
owner's approval ([releasing](../guides/releasing.md)):

- the version and notes from `scripts/release.py`;
- an amd64 and arm64 image on `ghcr.io/kahncode/jess` signed keylessly with cosign;
- then the tag and the GitHub release.

The notes are also in the image, `/app/release-notes.md`, for the updater.

## Onboarding

The wizard's steps are the app's ([front-end guide](../guides/frontend-screens.md#adding-an-onboarding-step)); Jess
keeps only what the data can't tell, in `jess/commands/onboarding/` (features §4b):

- **Progress:** `GET /api/onboarding` gives when you first finished, and a mark for each step or feature: `skipped`,
  `confirmed` (`POST /api/onboarding/confirm`, for a step whose data was there from the start, such as your windows, or
  that sets nothing up, Trust: it is done; migration 0037), or `met` (there when you finished, opened from its card, or,
  for mail, [chosen already](mail.md#what-you-allow)).
  - Whether any other step is done is read from what it sets up, never stored.
  - `POST /api/onboarding/skip` marks a step skipped; `POST /api/onboarding/finish`, with the key of every feature and
    of every step that is for you, records the first finish and marks each one not marked yet as met.
- **What to help with:** `PUT /api/onboarding/help` takes the whole choice of spaces and labels and, in one change set,
  adds what is new and removes what was left out, matching names whatever their case: the same choice again changes
  nothing. A space that holds something is refused (`space_not_empty`), and a label removed leaves its items as they
  are.
- **New after you finished:** `POST /api/onboarding/news` takes the release's steps not done and those of its features
  that are for you, with their cards' words. Before you finished it raises nothing; after, one choose card of the kind
  `onboarding.new` ("Set it up", "Skip for now", no decide-by time) for each key with no mark and no card yet, so each
  is raised once, whatever its answer. "Skip for now" marks it skipped, "Set it up" met. Cards wait in the Inbox only.

## Live updates

The app's stream of changes, `GET /api/events` (a run has [its own](chat.md#chats-and-turns); tech §1.16;
`jess/api/events.py`, `jess/db/events.py`).

- **Log:** a trigger on `change_sets` (`jess_record_event`) writes an event for each change set in its own transaction,
  whoever wrote it, the API or the worker: the tables it wrote, `change_sets` included, and the transaction's id.
  - `jess_app` only reads `events`, under row-level security; events are kept a day, removed by the same trigger.
  - A sync that changed the [calendar copy](calendars.md#the-calendar-copy) writes one itself, `["calendar_events"]`,
    through the function `jess_calendar_changed`, as do new [notes before a meeting](meeting-notes.md); so does the
    start or the end of a [planner's run](replanning.md#replanning), `["plan_runs"]`, through `jess_plan_changed`, and
    each change of a [chat](chat.md), `["chats"]`, through `jess_chat_changed`.
    - the table [`captures`](captures.md), which most of its writes reach without a command, has a trigger of its own,
      `["captures"]`;
    - so do [`imports`](imports.md), `["imports"]`, and [`found_connections`](services.md#finding-one),
      `["found_connections"]`;
    - so does the ledger, `cost_entries`, once what a call cost is known, `["cost_entries"]`;
    - so does `script_repairs`, as [a script that broke](learning.md#a-script-that-breaks) starts to be mended, at each
      try and at its end, `["script_repairs"]`;
    - so does `item_work`, as [Jess's work on a task](own-tasks.md#on-screen) starts and each time its state or what it
      is at is written, `["item_work"]`.
- **Order:** events are sent in the order (transaction id, event id), and only once every transaction that began before
  them has ended (`pg_snapshot_xmin`), so one that commits late is never skipped.
- **Stream:** Server-Sent Events. It opens with `ready`, or `reset` when the `Last-Event-ID` it came back with is no
  longer in the log (or more than 200 events behind); otherwise it sends what was missed. Then `changed` with the tables
  of each change set. A device with the app in front also gets `notice`,
  [a notification to show there](notifications.md#in-the-app-instead); no other device's stream has it. Each id is the
  cursor `<transaction id>:<event id>`.
- **Waking:** each stream listens on `jess_events` on a connection of its own: the trigger notifies it, and so does a
  sign-in session ending (`jess_session_ended`). It also wakes every 15 seconds, sending a comment to keep the
  connection open. Each time, it checks its session first: the stream ends with it.

## Data repository

The data folder as one git repository (tech §1.13, §2.8; [`jess/data_repo.py`](../../jess/data_repo.py)). Git is in the
image, with git-lfs, and both are needed in development.

- **Created** by the API at its start, when missing: an empty first commit (`data: start the history`) and the folders
  `brain/`, `skills/`, `files/`, `theme/` and `writing/`. An API that can't create it doesn't start.
- **Commits:** by area, `brain:`, `skill:`, `script:` (both in `skills/`), `files:`, `theme:`, `writing:`; `data:` for
  the whole repository. The author is always Jess, but of [a project's files](project-files.md#in-jess), where it is
  who made the version. Keep commits, and each change of the [brain](brain.md), of
  [how you write](writing.md), of the [script library](scripts.md) and of the [skills](skills.md), and Jess's writes to
  the [theme's draft](skills.md#those-that-come-with-jess).
- **Going back to a time:** every file becomes as it was at the last commit made by then (to the second), and later ones
  are removed, as a new `data:` commit: the history only grows. What no commit held yet is saved in a `data:` commit
  just before. A time before the first commit is refused.
  `python -m jess data save | go-back TIME | return-to COMMIT | restore BUNDLE [OBJECTS]`
  (`jess/data_command.py`) does it while
  Jess is stopped, for the [host tools](updater.md#going-back-to-a-time).
- **Bundle:** the whole history in one file, which `git clone` restores. It holds what is committed, so not a theme's
  draft changed since the last Keep. The [nightly backup](backups.md#local-backups) writes it.
- **Large files:** in `files/`, what isn't text is in git LFS: git holds a pointer, and the content is in
  `.git/lfs/objects/`, with no server ([a project's files](project-files.md#in-jess)). The bundle has only the pointers;
  the backup copies the contents beside it. git-lfs is in the image, pinned by its digest.
- **Exact files:** a `.gitignore` or `.gitattributes` among the files changes nothing: every file is stored, byte for
  byte. The repository's hooks and the machine's git settings are ignored.
- **One at a time:** a lock on `.git/jess.lock`, which the API and the worker share. Under it, lock files a killed git
  left are removed, the one beside a bundle included.

## Theme

The user's theme, as files (tech §1.19; `jess/theme.py`, `jess/api/theme.py`), in `theme/` of the data folder
(`data.root`: `/srv/jess/data` in the image, `.tmp/jess/data` in development; unset, every theme route answers 503
`no_data_folder`).

- **Folders:** `draft/`, which uploads and [Jess, in a chat](skills.md#those-that-come-with-jess), change, and `live/`,
  which Keep replaces.
  - Keep copies the draft to `.keeping/`, renames `live/` to `.previous/` and `.keeping/` to `live/`, then deletes
    `.previous/`: a failure at any step, the commit included, leaves the old theme live, and `.previous/` is served
    while `live/` is missing.
  - When it was kept is the newest file's time in `live/`.
  - Changes to the folder go one at a time.
  - Keep makes one `theme:` commit of both folders in the [data repository](#data-repository), none when nothing changed
    since the last; uploads make none, and each file Jess writes in the draft makes one.
- **Files:** one plain name each (letters, digits, `.`, `_`, `-`, not starting with a dot, up to 100 characters), so
  never a path; CSS (UTF-8), fonts (`woff2`, `woff`, `ttf`, `otf`), images (`png`, `jpg`, `gif`, `webp`, `avif`, `svg`)
  and `theme.json`, each checked from its first bytes. No HTML, script or other JSON. 5 MB a file, 20 MB in all.
  Refusals: 422 `theme_file_name`, 415 `theme_file_type`, 413 `theme_too_large`, 404 `theme_file_not_found`, 409
  `theme_css_missing` (Keep without a `theme.css`).
- **`theme.json`** (D61; `jess/theme_json.py`): `name`, `logo` and `icon`, each optional, as tech §1.19 says. Refused
  with 422 `theme_json` and why: at upload, when a file it names is replaced by one that no longer fits, and at Keep;
  removing a file it names is 409 `theme_file_in_use`. `GET /api/theme` gives the draft's (`draft_theme_json`) and the
  live one's (`live.theme_json`), with any field that no longer holds left out.
- **The assistant's name:** `jess.assistant.assistant_name(session, data)`, the live theme's name while the theme is on,
  else "Jess"; `live_theme_json` gives all three. Used by the manifest, the prompts, and the
  [notifications of a device that hides their details](notifications.md#settings).
- **Manifest:** `GET /api/manifest.webmanifest`, public, is the built app's `manifest.webmanifest` (`web.dist`; 404
  without one), with the live theme's name as `name` and `short_name` and its icon as the only icon
  (`/api/theme/live/<icon>?v=<when kept>`, with its size) when the request's session is signed in and the theme is on;
  Jess's own otherwise, and during an update. `private, no-cache`. `jess doctor --security` expects it among the public
  routes.
- **Copy:** the backend's own words that named Jess as the assistant (the update card's source, an update result, the
  item field "paused for me", a rule refused, "updating") speak in the first person instead.
- **Serving:** to a signed-in session only, as its own type, with `nosniff`, `no-cache` and a
  `default-src 'none'; sandbox` policy, so a file opened as a page runs nothing. The page's own policy stays
  `default-src 'self'`, so a theme loads nothing from another server.
- **Activity:** Keep turns the theme on (`theme.keep`, "Kept your theme and turned it on", whose undo turns it off
  again), or, with it on already, records "Kept your theme" with no changes. Turning it on or off is `settings.change`.
  Undo never brings older files back. Uploads and removals of the draft aren't recorded.
