# Stack, as built

The production Compose file, and the end-to-end stack. What checks a running one:
[the security self-check](self-check.md). The target: [tech §1.2, §1.10, §1.13](../spec/technical/01-backbone.md),
[§1.14, §1.18](../spec/technical/08-interface-and-checks.md).

## Compose stack

[deploy/compose.yaml](../../deploy/compose.yaml), with its variables in `config/.env` (`JESS_ROOT`, `JESS_UID`,
`JESS_GID`, `JESS_IMAGE`, `JESS_ADDRESS`, optionally `JESS_APP_PORT`, `JESS_ADMIN_PORT`, `JESS_BRAIN_IMAGE`,
`JESS_SANDBOX_IMAGE`, `JESS_SANDBOX_RUNS`, how many programs [run at once](sandbox.md#places),
`JESS_BACKUP_EVERY_MINUTES`, how often [backups go to your bucket](backups.md#the-copy-in-your-bucket), and
`COMPOSE_PROFILES`, `home-route` while [browsing from home](home-route.md) is on, which `jess home-route` writes).

- `JESS_ADDRESS` reaches the API and `secrets` as `WEB__ADDRESS`: without it, the stack doesn't start.

| Service | What | Runs as |
| --- | --- | --- |
| `postgres` | PostgreSQL 18, the official image pinned by digest. Data in `db/` | the image's `postgres` user |
| `wal-g` | `python -m jess backups install-wal-g`, once per start, before PostgreSQL: copies wal-g from the image to the `wal-g` volume, which `postgres` mounts read-only. Its release is pinned by digest, one per platform, in the [Dockerfile](../../jess/Dockerfile); Dependabot doesn't propose its updates | root, with no capability and no network |
| `backups` | the database's nightly full backup, and Jess's right to close PostgreSQL's file of changes ([backups](backups.md#local-backups)). No network: it reaches PostgreSQL through its socket, on the `postgres-socket` volume, and mounts `db/` read-only | `999` (the `postgres` user) and `JESS_GID` |
| `migrate` | `python -m jess migrate upgrade head`, once per start | `JESS_UID:JESS_GID` |
| `api` | the API, on `127.0.0.1:8080`; and the [admin API](routes.md#the-admin-api) on `127.0.0.1:8081`, for the host updater | `JESS_UID:JESS_GID` |
| `worker` | the job worker | `JESS_UID:JESS_GID` |
| `secrets-key` | `python -m jess secrets create-key`, once per start: writes the vault's master key on the first start only ([secrets](secrets.md#secrets)) | `JESS_UID:JESS_GID` |
| `secrets-rotate` | `python -m jess secrets rotate-key`, only when `jess rotate-key` runs it (its Compose profile): a new master key; `jess new-vault` runs it with `secrets new-vault` ([secrets](secrets.md#secrets)) | `JESS_UID:JESS_GID` |
| `secrets-fetch` | `python -m jess secrets fetch`, only when `jess go-back`, `jess restore` or its monthly test runs it (the `restore` profile): backups back from the bucket, into a folder mounted for that run ([backups](backups.md#bringing-backups-back)). On `secrets-internet` alone | `JESS_UID:JESS_GID` |
| `postgres-restore` | the database restored to a moment ([restore.sh](../../deploy/postgres/restore.sh)), in PostgreSQL's image, only when the first two run it. No network | the image's `postgres` user |
| `postgres-restore-test` | the same, for the [restore test](updater.md#the-restore-test) alone: from the bucket's backups, into a folder deleted after. No network, no password, and none of `backups/` | the image's `postgres` user |
| `secrets` | the vault, secure fields, the broker, the only way to the [servers you connect](services.md#requests), the [backups' copy to your bucket](backups.md#the-copy-in-your-bucket), the [heartbeat's pings](backups.md#the-outside-heartbeat) and the sending of [notifications](notifications.md), on the `secrets` network at `http://secrets:8082` ([secrets](secrets.md#secrets)) | `JESS_UID:JESS_GID` |
| `brain-index` | makes `index/` again if it was deleted, for `JESS_UID:JESS_GID` alone, before `brain` at every start of the stack, from Jess's image. No network | root, with only the capabilities to give the folder away (`CHOWN`, `FOWNER`) |
| `brain` | the brain's search: GBrain over `data/`, read-only, run by `python -m jess_brain`, on the `brain` network alone. Its own image, [jess_brain/Dockerfile](../../jess_brain/Dockerfile), with Bun and GBrain pinned by digest and commit. The Compose file names `jess-brain:local`; a release's names its own image [by digest](updater.md#the-brains-and-the-sandboxs-images) | `JESS_UID:JESS_GID` |
| `sandbox` | where programs run for Jess, each apart from the others: [as built](sandbox.md). Its own image, [jess_sandbox/Dockerfile](../../jess_sandbox/Dockerfile), named as `brain`'s is. On `sandbox` and `jess-sandbox`, with `config/sandbox-ca/` alone mounted, read-only: the proxy's public certificate | `47610:47610`, a user of its own |
| `egress-keys` | `python -m jess secrets create-egress-keys`, once per start: makes the [keys of the sandbox's way out](egress.md#keys-of-the-proxy) that are missing. No network | `JESS_UID:JESS_GID` |
| `egress` | [the sandbox's way out](egress.md): iron-proxy, the official image pinned by digest, on `sandbox`, `egress-secrets` and `egress-internet` | `JESS_UID:JESS_GID` |
| `egress-home` | [the same proxy](egress.md#the-second-proxy) for what goes out from your home, on `sandbox`, `egress-secrets` and `home-exit`. With `home-exit`, only while the [home route](home-route.md) is set up (the `home-route` profile) | `JESS_UID:JESS_GID` |
| `home-exit` | [Tailscale](home-route.md#the-containers-and-their-networks), the official image pinned by digest, in your tailnet as a device of its own, on `home-exit` and `home-exit-internet` | `JESS_UID:JESS_GID` |

- The API and the worker start only once `migrate` exited successfully; a failed migration leaves them stopped.
  `secrets` starts once `secrets-key` and `egress-keys` did, and `egress` once `egress-keys` did; the API and the worker
  don't wait for it, so Jess starts without its secrets. Nothing waits for `brain` or `sandbox` either: without the
  first, Jess searches the files; without the second, it runs no program.
- Every service has CPU and memory limits, a health check (for the one-shots `migrate`, `secrets-key`, `secrets-rotate`,
  `secrets-fetch`, `postgres-restore`, `postgres-restore-test`, `wal-g`, `brain-index` and `egress-keys`, their exit
  code; `backups` has none, so a failed backup never rolls an update back) and logs capped at 3 × 10 MB. The jess
  containers have a read-only file system with `/tmp` in memory, no capabilities (but `brain-index`'s two) and
  `no-new-privileges`.
- **Secrets** are files in `config/secrets/`, mounted under `/run/secrets/`: `db_owner_password` (postgres,
  postgres-restore, migrate), `db_app_password` (postgres, postgres-restore, api, worker), `updater_token` (api, the
  admin API's token), `secrets_token` (api, worker, secrets: Jess's credential to `secrets`), `brain_token` (api,
  worker, brain: what they call each other with, and all that `brain` holds), `sandbox_token` (api, worker, sandbox:
  Jess's credential to it, and all that it holds), `egress_token` (egress, egress-home, secrets: the proxies' credential
  to `secrets`).
  - The configs in the image read them (`config.prod.yaml` and `config.prod.migrate.yaml` in `jess/config/`,
    `config.prod.yaml` in `jess_secrets/config/`).
  - No environment variable holds one.
- **PostgreSQL's superuser** has no password and connects only over its socket, from its container and `backups`
  ([pg_hba.conf](../../deploy/postgres/pg_hba.conf)); Jess's two accounts connect to the `jess` database only. Their
  passwords are set from the secret files, on the first start and by `postgres-restore` in the database it restores,
  which must be 16 characters or more and URL-safe.
- **Folders:** `db/` is mounted into `postgres`, `data/`, `captures/`, `sources/`, the [files you add](sources.md), and
  `workspaces/`, the [files of tasks](workspaces.md), into `api` and `worker` (at `/srv/jess/data`,
  `/srv/jess/captures`, `/srv/jess/sources` and `/srv/jess/workspaces`), as is `imports/`,
  [what you import](imports.md), which is in no backup, `vault/` into `secrets` (at `/srv/jess/vault`) and read-only
  into `secrets-key`, and `config/vault-key/`, the master key's folder, read-only into `secrets` and read-write into
  `secrets-key` (at `/run/jess/vault-key`), which has no network.
  - `secrets-rotate`, without a network too, mounts both read-write, and `secrets-fetch` the vault, with the key
    read-only.
  - No other container mounts either.
  - Of `backups/`, `db/` is mounted into `postgres`, `postgres-restore` and `backups`, and read-only into `api` and
    `worker`; `vault/` into `secrets`, which also mounts the whole folder read-only for the copy; `data/` and `sources/`
    into `worker`.
  - `brain` mounts `data/` read-only and `index/`, its search index, which only `brain-index` mounts too: it is in no
    backup and no snapshot, and is made again when it is missing.
  - `state/home-exit/`, `home-exit`'s place in your tailnet, is mounted by it alone and is in none either.
  - `secrets` and `home-exit` also share a volume in memory, [`home-exit-desk`](home-route.md#the-folder-in-memory).
  - A missing folder stops the start, except `index/`, which `brain-index` makes again.
- **The brain's index** (`jess_brain/keeper.py`) is built when it is missing, when another model is picked for Brain
  search, when GBrain's release changes, and when GBrain can't run on it. With a few pages it takes about 25 seconds,
  during which Jess searches the files. On a new server it waits, healthy, for the first committed page: GBrain refuses
  a folder of which no commit holds a file. A model that can't be called, as at the spending limit, leaves the index as
  it is; without an index yet, one of words is built first. Tests: `tests/test_brain_container.py`, with a stand-in for
  GBrain.
- **GBrain's release** is in two places, to change together: its commit in
  [jess_brain/Dockerfile](../../jess_brain/Dockerfile), and `RELEASE` in `jess_brain/keeper.py`, which has servers build
  their index again. Dependabot proposes no update of GBrain or Bun: the Dockerfile fetches them from GitHub, by commit
  and checksum. Try again what [the trial](../research/gbrain-trial.md) checked before taking a new one.
- **GBrain sees each commit itself**, within seconds, on the read-only mount: nothing asks it to
  ([how it was checked](../research/gbrain-trial.md#read-only-commits-and-embeddings-together-261226)).
  - It listens inside its container only.
  - `jess_brain/door.py` passes on `POST /mcp` with the shared token, and answers nothing else but its health. Its
    embeddings are asked of the API ([models](models.md)).
  - To make the index again, stop `brain`, delete `index/` or what is in it, and start the stack with
    `docker compose … up --detach --wait`.
  - A `docker restart` alone doesn't run `brain-index`, so it is enough only while the folder is there.
- **Networks**, one per pair of containers that talk (tech §1.2): `database` (jess, postgres), `secrets`,
  `secrets-internet`, `egress-secrets`, `egress-internet`, `sandbox`, `jess-sandbox`, `brain`, `home-exit`,
  `home-exit-internet`, all internal except the three `-internet` ones; and `app`, which carries the published ports
  and, without masquerading, no way to the internet.
  - `jess-sandbox` has the API, the worker and `sandbox`, `sandbox` has `sandbox` and the proxies; `egress-secrets` has
    the proxies and `secrets`, `egress-internet` has `egress` alone, `home-exit` has `egress-home` and `home-exit`,
    `home-exit-internet` has `home-exit` alone, `secrets` the API, the worker and `secrets`, `secrets-internet`
    `secrets` and `secrets-fetch`, `brain` the API, the worker and `brain`.
  - On `brain`, the API also answers as `embeddings`.
  - On `brain`, `jess-sandbox`, `sandbox` and `home-exit`, the host has no address (`inhibit_ipv4`), so nothing the
    server listens on is reached from there.
  - Docker networks go both ways, so a container reached by `jess` can also open connections to it on their shared
    network.
- `uv run scripts/stack.py up` prepares a folder as the [installer](installer.md) does, builds the three images and
  starts the stack. Its address is `http://localhost:8080` unless `--address` says otherwise, so the self-check fails
  there on `address`.

## End-to-end stack

`uv run scripts/e2e.py` starts the same Compose file with [tests/e2e/compose.yaml](../../tests/e2e/compose.yaml) over
it, as the project `jess-e2e` in `.tmp/e2e`, on ports 18080, 18081, 18090, 18091 and 18092 of `127.0.0.1`, so it runs
beside a development stack. It is emptied before each run and removed after.

- **The fake Google** ([tests/fake_google](../../tests/fake_google/__init__.py)) is one more container, `fake-google`,
  on `secrets-internet`: Jess's image for its Python packages, with `tests/` mounted. The image holds none of it
  (`.dockerignore`), which CI's `stack` job checks.
- **The fake OpenRouter** ([tests/fake_openrouter_server.py](../../tests/fake_openrouter_server.py)) is another,
  `fake-openrouter`, made the same way. A journey tells it what the models answer, and hear in a recording, next, and
  asks it what they were given to read.
- **The fake push service** ([tests/fake_push_server.py](../../tests/fake_push_server.py)) is another, `fake-push`: a
  test makes a device there, and reads what reached it. A journey tells the browser to subscribe with it
  ([how](../guides/end-to-end.md#the-fake-push-service)).
- **`secrets` reaches them** through its settings `google`, `openrouter` and `push`.
  - `openrouter` has only an `address`, which answers for the hosts of every place models come from
    (`PLACE_HOSTS`), and `push` one for the browsers' push services.
  - `google` has two: `address`, which then answers for `oauth2.googleapis.com`, `www.googleapis.com`,
    `people.googleapis.com`, `gmail.googleapis.com`, `places.googleapis.com` and `routes.googleapis.com`, and `sign_in`,
    the page the browser opens.
  - `address` also stands for `dns.google` and `data.iana.org`, for which the fake Google has no answer: a
    [domain](effects.md#is-it-really-them) couldn't be checked, and no journey asks the internet.
  - The broker's allowlist, the tokens and the records are those of production.
  - `secrets` doesn't start with any of these settings unless `app_environment` is `test`, no variable of `config/.env`
    reaches them, and `jess doctor --security` fails on each.
- **The journeys** (`web/e2e/`, Playwright, Chromium as a desktop and as a phone, with a virtual passkey): the
  onboarding then signing in again, a task added and finished, a card answered, two Google accounts connected, one in
  the onboarding with its mail, the other without mail and with contacts switched off in its app, then fixed, and a week
  with the events of three accounts, then one calendar that can't be read; a sign-in that ends and is made again from
  the Inbox, and an account removed and connected again, with an event, a task and the one Jess calendar kept.
  - Of the plan (M5): the hours drawn and the first plan kept, a full week like user C's with every rule checked on what
    Google holds, a replan after an appointment and a block moved in Google, with its travel and its undo, a replan
    refused while a calendar can't be read, what doesn't fit settled in the Week with its Inbox cards closed, and
    unfinished objectives suggested in a new week.
  - Of chat (M6): the week planned by asking for it, the app opened again in the middle of the reply, and all of it
    undone.
  - Of adding things (M7): ten lines typed with no network, each arriving once and in order after a reload; and a note
    said out loud, whose review has its question answered in one tap and its task for this week placed.
  - Of approvals (M8): an event of yours moved by asking for it, then put back by one undo; one with guests moved after
    your yes, ticked not to ask again, and the next one moved without a card; and an event edited in Google after your
    yes, left alone and asked again.
  - Of the Brain and people (M9): a page edited in the app and recalled in a chat, then a fact Jess worked out
    confirmed; and a task with two people planned in the hours they share, then left out once they share none, and
    planned anyway.
  - Of mail (M10):
    - sending allowed on an account, left unticked at Google, then granted and taken back;
    - the Inbox card for an account without mail, skipped once and not raised again;
    - the interview about how you write, left halfway, taken up again and saved by one yes, then its page changed by
      hand;
    - a reply written after your yes, changed on its card, then sent after another and in the fake Gmail's Sent;
    - a whole thread: it arrives, is sorted, is answered with your yes and followed, and when the days pass with no
      answer its follow-up comes, sent with another yes;
    - a document added, part of what it holds kept, and its passage opened from the task.
  - Of notifications (M11): a reminder that comes to the device with the app closed, pressed to open its card, opened
    again signed out, then once it is answered.
  - Of the routines (M11): a slipped task's new time in the evening wrap, taken back with its Undo; and the weekly
    review from its card to a planned week.
  - Of scripts and routines (M11b, M12), run in the sandbox: a task asked for twice that becomes a script, which does it
    the third time; a routine made by hand on a task being done, whose script breaks at its first run and is mended; and
    a change that waits after someone else's words, used, then undone.
  - Of the work Jess takes (M15): an offer said yes to with its tick, what it made on the task's page, the choice left
    answered in the Inbox, and the permission taken back in Settings.
  - Of trips (M17): flights in the calendar that raise one card, and after its yes the week in the time there.
  - Of Jess's menu: Chats and Settings opened by pressing the android, whose size is checked in the header and in the
    phone's top bar: only a browser that lays the page out can tell that a button has one.
  - Before each, the user's rows are deleted from the database, and the Brain's pages, the scripts, the skills and the
    page of how you write from the data folder, so each starts from a fresh instance; the vault stays, with nothing of
    the new user.
- **Each night**, and by hand, the [Nightly workflow](../../.github/workflows/nightly.yaml) runs them, split over four
  jobs with a stack each: one Jess has one user, so the journeys of a stack take turns. When a job nears its limit of 20
  minutes, add a shard. A failure keeps traces, screenshots, the report and the containers' logs for 14 days. Not yet: a
  fake MCP server (M14).
