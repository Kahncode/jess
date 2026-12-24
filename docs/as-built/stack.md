# Stack and security self-check, as built

The production Compose file and the first version of `jess doctor --security`. The target: [tech §1.2, §1.10, §1.13, §1.14, §1.18](../spec/technical/01-backbone.md).

## Compose stack

[deploy/compose.yaml](../../deploy/compose.yaml), with its variables in `config/.env` (`JESS_ROOT`, `JESS_UID`, `JESS_GID`, `JESS_IMAGE`, `JESS_ADDRESS`, optionally `JESS_APP_PORT`, `JESS_ADMIN_PORT` and `JESS_BACKUP_EVERY_MINUTES`, how often [backups go to your bucket](backend.md#the-copy-in-your-bucket)). `JESS_ADDRESS` reaches the API and `secrets` as `WEB__ADDRESS`: without it, the stack doesn't start.

| Service | What | Runs as |
| --- | --- | --- |
| `postgres` | PostgreSQL 18, the official image pinned by digest. Data in `db/` | the image's `postgres` user |
| `wal-g` | `python -m jess backups install-wal-g`, once per start, before PostgreSQL: copies wal-g from the image to the `wal-g` volume, which `postgres` mounts read-only. Its release is pinned by digest, one per platform, in the [Dockerfile](../../jess/Dockerfile); Dependabot doesn't propose its updates | root, with no capability and no network |
| `backups` | the database's nightly full backup ([backend](backend.md#local-backups)). No network: it reaches PostgreSQL through its socket, on the `postgres-socket` volume, and mounts `db/` read-only | `999` (the `postgres` user) and `JESS_GID` |
| `migrate` | `python -m jess migrate upgrade head`, once per start | `JESS_UID:JESS_GID` |
| `api` | the API, on `127.0.0.1:8080`; and the [admin API](backend.md) on `127.0.0.1:8081`, for the host updater | `JESS_UID:JESS_GID` |
| `worker` | the job worker | `JESS_UID:JESS_GID` |
| `secrets-key` | `python -m jess secrets create-key`, once per start: writes the vault's master key on the first start only ([backend](backend.md#secrets)) | `JESS_UID:JESS_GID` |
| `secrets-rotate` | `python -m jess secrets rotate-key`, only when `jess rotate-key` runs it (its Compose profile): a new master key; `jess new-vault` runs it with `secrets new-vault` ([backend](backend.md#secrets)) | `JESS_UID:JESS_GID` |
| `secrets-fetch` | `python -m jess secrets fetch`, only when `jess go-back` or `jess restore` runs it (the `restore` profile): backups back from the bucket, into a folder mounted for that run ([backend](backend.md#bringing-backups-back)). On `secrets-internet` alone | `JESS_UID:JESS_GID` |
| `postgres-restore` | the database restored to a moment ([restore.sh](../../deploy/postgres/restore.sh)), in PostgreSQL's image, only when the same two run it. No network | the image's `postgres` user |
| `secrets` | the vault, secure fields, the broker, the [backups' copy to your bucket](backend.md#the-copy-in-your-bucket) and the [heartbeat's pings](backend.md#the-outside-heartbeat), on the `secrets` network at `http://secrets:8082` ([backend](backend.md#secrets)) | `JESS_UID:JESS_GID` |

- The API and the worker start only once `migrate` exited successfully; a failed migration leaves them stopped. `secrets` starts once `secrets-key` did; the API and the worker don't wait for it, so Jess starts without its secrets.
- Every service has CPU and memory limits, a health check (for the one-shots `migrate`, `secrets-key`, `secrets-rotate`, `secrets-fetch`, `postgres-restore` and `wal-g`, their exit code; `backups` has none, so a failed backup never rolls an update back) and logs capped at 3 × 10 MB. The jess containers have a read-only file system with `/tmp` in memory, no capabilities and `no-new-privileges`.
- **Secrets** are files in `config/secrets/`, mounted under `/run/secrets/`: `db_owner_password` (postgres, postgres-restore, migrate), `db_app_password` (postgres, postgres-restore, api, worker), `updater_token` (api, the admin API's token), `secrets_token` (api, worker, secrets: Jess's credential to `secrets`). The configs in the image read them (`config.prod.yaml` and `config.prod.migrate.yaml` in `jess/config/`, `config.prod.yaml` in `jess_secrets/config/`). No environment variable holds one.
- **PostgreSQL's superuser** has no password and connects only over its socket, from its container and `backups` ([pg_hba.conf](../../deploy/postgres/pg_hba.conf)); Jess's two accounts connect to the `jess` database only. Their passwords are set from the secret files, on the first start and by `postgres-restore` in the database it restores, which must be 16 characters or more and URL-safe.
- **Folders:** `db/` is mounted into `postgres`, `data/` into `api` and `worker` (at `/srv/jess/data`), `vault/` into `secrets` (at `/srv/jess/vault`) and read-only into `secrets-key`, and `config/vault-key/`, the master key's folder, read-only into `secrets` and read-write into `secrets-key` (at `/run/jess/vault-key`), which has no network. `secrets-rotate`, without a network too, mounts both read-write, and `secrets-fetch` the vault, with the key read-only. No other container mounts either. Of `backups/`, `db/` is mounted into `postgres`, `postgres-restore` and `backups`, and read-only into `api` and `worker`; `vault/` into `secrets`, which also mounts the whole folder read-only for the copy; `data/` into `worker`. None is created by Docker: a missing folder stops the start.
- **Networks**, one per pair of containers that talk (tech §1.2): `database` (jess, postgres), `secrets`, `secrets-internet`, `egress-secrets`, `egress-internet`, `sandbox`, `jess-sandbox`, `brain`, all internal except the two `-internet` ones; and `app`, which carries the published ports and, without masquerading, no way to the internet. Only `database`, `app`, `secrets` (api, worker, secrets) and `secrets-internet` (secrets, secrets-fetch) have containers so far; Docker networks go both ways, so a container reached by `jess` can also open connections to it on their shared network.
- `uv run scripts/stack.py up` prepares a folder as the [installer](installer.md) does, builds the image and starts the stack. Its address is `http://localhost:8080` unless `--address` says otherwise, so the self-check fails there on `address`.

## `jess doctor --security`

In `host/jess_host/doctor/`. Each check is a function registered with `@check(id, group="security")` in `checks/`, which reads facts through `Host` and never calls Docker or the system itself; `SystemHost` does. Each result is a pass, a warning or a failure with what is wrong and how to fix it, under a stable id; `--json` prints them for the updater. Only failures make it exit 1. A check that can't read what it needs (Docker missing, Jess not running, no `config/.env`) fails, saying why.

| Check | Result ids | Fails when | Warns when |
| --- | --- | --- | --- |
| `shared-folders` | `shared-folders:data`, `:backups`, `:workspaces` | a folder is missing, isn't owned by `JESS_UID:JESS_GID`, has no setgid bit, isn't open to its group or is open to others (expected `2770`) | |
| `vault-folder` | `vault-folder` | `vault/` is missing, isn't owned by `JESS_UID`, isn't open to its owner or is open to its group or others (expected `700`) | |
| `vault-key` | `vault-key` | the master key's file, `config/vault-key/master.key`, is missing, is a symlink or anything but a regular file, isn't owned by `JESS_UID`, can't be read by its owner or is open to its group or others (expected `400`) | |
| `listeners` | `listeners:jess:<port>`, `listeners:other:<port>`, or `listeners` | a Jess container publishes a port beyond `127.0.0.1` | another program listens on an address other than loopback or the tailnet (TCP, from `/proc/net`) |
| `environment-secrets` | `environment-secrets:<container>` | a Jess container's environment, `secrets` included, holds the content of a file of `config/secrets/` or `config/vault-key/`, a URL with a password, or a variable named like a secret (`*PASSWORD*`, `*TOKEN*`, `*MASTER_KEY*`…, except names ending in `_FILE`, `_PATH` or `_DIR`) | |
| `address` | `address` | `JESS_ADDRESS` in `config/.env` is missing or isn't an `https://` address | |
| `api-sessions` | `api-sessions`, or `api-sessions:<method> <path>` | a route under `/api` answers anything but 401 without a session, called on the published port with a browser write's headers (the address as `Origin`, the CSRF header, an idempotency key) and an unknown id in its path; or a route is public beyond the five of signing in (with `GET /api/setup`, whether the instance is fresh) and the web app's manifest (`GET /api/manifest.webmanifest`). The routes come from the app (`python -m jess routes` in the `api` container) | |

Nothing checks the bucket's lock rule or its expiry rules (D74): the [setup guide](../../web/src/guides/bucket.ts) asks for the one and against the others.

CI starts the stack and checks: a failed migration keeps the API and the worker stopped; both become healthy; files they write belong to the configured user, group-writable; only the `database` network reaches PostgreSQL; no password in any environment and no owner password in the API or the worker; the vault's key is made on the first start, owned by the configured user, mode `400`, and `secrets` refuses the API without the service credential; every full backup of the last 7 days stays, and the database restores in a throwaway container to a moment a second before a change; the self-check passes, and fails once a Jess port is published on all interfaces, and once the address is plain HTTP.
