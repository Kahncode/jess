# Backups, as built

The backups on the server and in your bucket, how they come back, and how you know that the server is up.

## Local backups

Everything of the last 7 nights, on the server's own disk (tech §2.8, D63), in `backups/`. Each part is written by the
one that may read it.

| Folder | What | Written by |
| --- | --- | --- |
| `backups/db/` | the database, by [wal-g](https://github.com/wal-g/wal-g): full backups in `basebackups_005/`, the changes between them in `wal_005/` | PostgreSQL, and `backups` ([`jess_backups/`](../../jess_backups/nightly.py)) |
| `backups/vault/` | `vault-<day>.db`: the vault, still encrypted, mode `600`; once a heartbeat is set up, `heartbeat-<day>.json`: [its file](#the-outside-heartbeat) | `secrets` |
| `backups/data/` | `data-<day>.bundle`: the [data repository](backend.md#data-repository), with the large files it only points at in `lfs/` | the worker |
| `backups/sources/` | a copy of each [file you added](sources.md), named by its hash. They never change, so each is copied once; one stays 15 days after you delete it, so going back to a time finds it | the worker |

- **The database's changes:** PostgreSQL's `archive_command` saves each segment of its log as it is finished, and tries
  again until it could.
  - One is finished when it is full, before each [copy to your bucket](#the-copy-in-your-bucket), and 65 minutes after
    the last one at most (`archive_timeout`), so an idle Jess makes about one an hour (D186). So the database can go
    back to any moment since the oldest full backup.
  - While PostgreSQL still runs, `pg_switch_wal()` saves the last changes too: going back to a time does it first.
  - `backups` gives Jess's account the right to it at its start (`jess_backups/closing.py`).
  - A saved change is never overwritten with another (`WALG_PREVENT_WAL_OVERWRITE`): a new, empty `db/` beside old
    backups fails to save, and says so, until `backups/db/` is moved away.
- **The full backup:** the `backups` container makes one at 02:00 UTC, or at its start when last night's is missing,
  then keeps every one of the last 7 days, the last 7 at least, and the changes since the oldest
  (`wal-g delete retain FULL 7 --after <7 days ago>`). A failure is logged and tried again after 5 minutes.
  `python -m jess backups now` makes one at once; so does going back to a time. The container runs with umask `027`, so
  the `jess` group reads the backups and only PostgreSQL's user writes them.
- **The rest, and the check:** the routine `backups.nightly`, at 03:00 UTC (`jess/commands/backups/nightly.py`), commits
  what you changed in the [brain](brain.md), [how you write](writing.md), the
  [script library](scripts.md#changes-by-hand), the [skills](skills.md#a-skill) and the
  [files of projects](project-files.md#in-jess) by hand, writes the bundle with the large files beside it, copies the
  [files you added](sources.md#backups) that have no copy yet, has `secrets` write the vault's snapshot
  (`POST /backup`), and checks that the database's changes are being saved and that its last full backup is less than 36
  hours old.
  - Each part is tried whatever became of the others; one that fails fails the run, with why, so it is retried and
    raises a card as any routine's failure.
  - The worker tries it by itself, every 5 minutes, until one worked, which turns it on (`jess/worker/first_backup.py`);
    turned off or paused after that, it stays so.
- **The data folder's large files** (tech §4.9): a bundle holds only their pointers. Once it is written, and before
  it takes its name, the worker copies each object of git LFS that has no copy yet to `backups/data/lfs/`, named by its
  SHA-256 and checked against it. So a bundle in the backups finds there all it points at, whatever was saved meanwhile.
  - One over 4 GB is kept in parts, `<sha256>.<n>-<count>`: S3 takes 5 GB in one request.
  - None is ever deleted: the repository's history needs them all.
  - One that is damaged before it was ever copied is left out, and fails the run: the others and the bundle are kept.
- **One file a night** (`nightly_file` of `shared/backups.py`), named by the day in UTC: a second run in a day replaces
  it. It is written aside and takes its place whole, then all but the last 7 are deleted, so a night that fails deletes
  none.
- **The vault's snapshot** is SQLite's backup, one moment of the file even while a value is written, and is opened with
  the key before it counts. A vault that can't be opened is never snapshotted, so the good ones stay.
- **Settings:** `GET /api/backups` gives `on_server_at`, when the last change was saved on this server; none before the
  first full backup.
- **In development** there are none: `backups` is set in `jess/config/config.prod.yaml` only.
- **Tests:** `tests/test_backups.py` (the 7 nights, a snapshot while values are written, a night whose parts fail, the
  routine turning itself on), and CI's `stack` job for wal-g itself ([stack](stack.md)) and for a Jess left alone 90
  seconds, which writes to its database but saves no file of changes.
- **Which release made them:** `backups/release.json`, written by the host tools at each install and update, before the
  release starts, and again after a rollback: the version, Jess's address and since when. It goes to the bucket with the
  rest, for `jess restore`.

## Going back to a time

You pick a time in Settings, Backups and confirm it with any of your passkeys (tech §2.8, D175). The
[updater](updater.md#going-back-to-a-time) does it.

- **The routes** (`jess/api/going_back.py`): `POST /api/backups/going-back` with `{"action": "go_back", "at": …}` or
  `{"action": "undo", "undoes": <id>}` answers with a question, the options of `navigator.credentials.get()`;
  `POST /api/backups/going-back/{id}` takes the credential, `202`. Refused: `422 no_such_moment` (before the oldest full
  backup, here or in the bucket, or later than now), `409 nothing_to_undo`, `403 passkey_refused`. `GET /api/backups`
  has `going_back`: the earliest moment, the last result, and the one that can be undone, until when.
- **The check** (`jess/access/confirming.py`) is the one of [signing in](secrets.md#signing-in): any passkey Jess still
  has when it answers, user-verified, for Jess's address. The question is a challenge of `passkey_challenges` that holds
  the change (`go_back_at` or `undoes`, migration 0082), good for 5 minutes and one answer, right or wrong: it is taken
  in a transaction of its own, which a refusal doesn't roll back.
- **The approval** (`jess_secrets/approvals.py`): `POST /approvals` of the service then writes `vault/go-back.json`: the
  id, the change and when. It takes `jess`'s word for it: a compromised `jess` can start a going back, which can be
  undone for 7 days (D175).
- **The result** comes back on the admin API, `POST /admin/going-back/results`, and is recorded once, by its id: one
  entry in Activity and a row of `go_backs` (migration 0023), whichever database Jess then runs on.
- **Tests:** `tests/test_going_back.py` (the approval only for a passkey's answer to that question),
  `tests/test_going_back_kept.py` (what stays as it is now, on a real database) and CI's `install` job.

## Bringing backups back

`python -m jess secrets fetch` (`jess_secrets/fetch.py`), in the one-shot `secrets-fetch`, reads from the bucket what
the host tools ask for as JSON on its standard input:

- the full backup before a moment, the changes after it and the [files you added](sources.md) that the server doesn't
  name as its own (`sources_here`), with the vault's bucket;
- or, with a recovery kit, the newest of everything, every file you added, every large file of the data folder,
  the vault checked against the kit's key, and the heartbeat's file if there is one;
- or, for the [restore test](#the-restore-test), the newest full backup and the changes after it, once the newest vault
  in the bucket opened with this server's key, in the container's memory, and each file you added was found whole by its
  hash: `sources` names them, and none is kept. The same for the data folder's large files, in `objects`, read as they
  come and never written to the disk; its newest bundle stays, for the host tools to ask which of them it points at.

- Full backups go by when they ended, which the last file of each says, never by when they reached the bucket: a first
  copy sends many in the same second. It only reads the bucket.
- `tests/test_fetch.py`.

## The restore test

Every month the server restores your bucket's last backup, checks it and throws it away (tech §2.8, D64). The
[host tools](updater.md#the-restore-test) do it; Jess hears what came of it.

- **The result** comes on the admin API, `POST /admin/restore-tests/results` (`passed`, or `failed` with why), and is
  recorded once, by its id: one entry in Activity and a row of `restore_tests` (migration 0024)
  (`jess/commands/backups/restore_test.py`).
- **A failed test raises one card,** `backups.restore_test`, under Today, asked again at each failure. See your backups
  opens Settings and leaves it open; Leave it closes it until the next failure; a test that passes closes it. Beside it:
  since when it fails, and why, behind Show work.
- **Settings:** `GET /api/backups` gives `last_test`, its outcome and when.
- **Tests:** `tests/test_restore_test.py`, `tests/test_fetch.py`, and the
  [host tools' own](updater.md#the-restore-test).
- **Told:** the card is a [notification](notifications.md) of a failure, once until a test passes.

## The copy in your bucket

What changed in `backups/`, sent by `secrets` to a bucket you own (tech §2.8, D63, D65). `secrets` alone holds the
bucket's key; it mounts `backups/` read-only, but for `backups/vault/`, where it writes its snapshots.

- **S3 and nothing else** (`jess_secrets/s3.py`): five calls (put, get, head, list, delete), signed by hand (AWS
  Signature V4), over HTTPS, without a provider's SDK. Only the cleanup below deletes. `tests/test_bucket_setup.py`
  fails on a provider's name or client in the backup code or the dependencies.
- **Setup:** the address, the bucket's name, the key's ID and the key go through one secure field as one value (`Bucket`
  in `shared/secrets_contract.py`), which `jess` relays unread: `POST /api/backups/bucket/fields`, then
  `POST /api/secure-fields/<token>`.
  - Its address is the host alone, with a port if it has one: the web app takes `https://` and the bucket's name out of
    a provider's address (`readAddress`, `web/src/routes/settings/bucket-setup-data.ts`).
  - `secrets` tests the bucket before it saves (`jess_secrets/bucket_test.py`): it writes an object under
    `jess/setup-test/` and reads it back.
  - Nothing checks the lock rule or expiry rules (D74): the guide asks for the one and against the other.
  - A bucket that fails isn't saved: `422 bucket_refused`, with `test`, the problem it found.
  - Saving it makes a new version of the recovery kit.
  - The test's object stays in the bucket.
- **The copy** (`jess_secrets/off_site.py`): each file goes to `jess/<its path in backups/>`, the oldest first, and the
  copy stops at the first that fails.
  - A file changed in the last minute waits for the next copy, but for the database's changes up to the segment Jess
    names as saved (`saved_to`).
  - The copy never deletes or writes over anything: a file that changed after it was sent goes beside the first, under
    its name and its content's MD5. One object per file, so up to the 5 GB S3 takes in one request.
  - It doesn't go through the broker, but keeps its rules: the bucket's own host only, no redirect, and a copy that has
    something to send writes the key's use down first.
- **Nothing changed, nothing sent:** what was sent is remembered in `vault/off-site.db` (paths, sizes and times, nothing
  secret), and a file it doesn't know is looked for in the bucket first. With no new file, no request leaves.
- **When:** the routine `backups.off_site` (`jess/commands/backups/off_site.py`) asks `secrets` for it
  (`POST /bucket/copy`) every hour, once PostgreSQL has saved the last changes (`saving.py`, 20 seconds at most; if it
  can't, the rest is copied and the run fails), or as often as `backups.off_site_every_minutes` says, 15 minutes to a
  day (`JESS_BACKUP_EVERY_MINUTES` in `config/.env`).
  - It waits 25 seconds; a longer copy goes on by itself.
  - A failed copy fails the run, and so does one that has sent nothing since the last failure.
  - Two in a row raise one card, whatever stopped each (`failure_card`), with Try it now and Replace the key; it closes
    when a copy works.
  - The worker turns it on by itself once there is a bucket.
- **Settings:** `GET /api/backups` also gives `bucket`: its address and name, when the last copy ended, the size of what
  is there, how far back its full backups go (`since`), whether a copy is under way and why the last one stopped; and
  `vault_answers`, false when `secrets` can't say. The size limit is the user's setting `backup_limit_gb` (5 by default,
  migration 0021).
- **Tests:** `tests/test_bucket_setup.py` (the signature, each bucket that passes or is refused, S3 only),
  `tests/test_off_site.py` (what is sent and what isn't, setting up through the API, and the bucket's key never outside
  `secrets`) and `tests/test_saved_changes.py` (the last changes saved first), against an invented bucket in memory
  (`tests/fake_bucket.py`).
- **Size watch** (`jess/commands/backups/size_watch.py`): after each copy that worked, from nine tenths of the limit, it
  asks `secrets` what is old (`POST /bucket/old`) and raises one approval, `backups.delete_old`: what goes, what that
  frees, what stays.
  - It asks to keep the last month; Change it (`POST /api/backups/cleanup/{decision_id}/keep`) makes it up to twelve.
    After a no it asks again at the next tenth of the limit, or once the limit or the bucket changes; after a yes, also
    30 days later if the size is still near the limit.
  - The card is under This week (`this_week`). It closes when the size is back under, and there is none while nothing is
    old enough.
- **The cleanup** (D75; `jess/commands/backups/cleanup.py`, table `backup_cleanups`, migration 0022): a yes writes a
  row, which Undo removes for 10 seconds; then the job `backups.delete_old` has `secrets` delete
  (`POST /bucket/cleanup`, `jess_secrets/cleanup.py`).
  - `secrets` refuses a date in the last 30 days (`too_recent`) or another bucket, and keeps the last whole full backup
    before the date with its change files, the last nightly of the vault, the heartbeat's file and the data folder
    before it, and any file it doesn't know.
  - It never deletes a [file you added](sources.md) (`sources/`), nor a large file of the data folder
    (`data/lfs/`), however old, as it may still be in use: those count in the size, and nothing proposes them.
  - A full backup's sentinel goes first, so a cleanup that stops never leaves one that looks whole, and how far back the
    bucket goes (`since`) follows what is left.
  - The next size watch goes on with a long one; one that fails raises the card again, saying why.
  - `tests/test_backup_cleanup.py`.
- **Told:** a copy that keeps failing raises the routine's failure card, a [notification](notifications.md) once per
  incident.

## The outside heartbeat

Two pings to a service of yours, such as healthchecks.io, which alerts you by itself once one stops (tech §1.15, D63,
D82). `secrets` alone keeps the two addresses and sends both pings (`jess_secrets/heartbeat.py`), each a `GET`,
following no redirect. It is optional.

- **"I am running":** every 5 minutes, a loop of the worker (`jess/worker/heartbeat.py`) reads its own last tick in
  PostgreSQL, no older than `worker.stale_after_seconds`, then asks `secrets` to ping (`POST /heartbeat/alive`, which
  takes nothing, so no caller says where a ping goes). A stale tick, a database or a `secrets` that doesn't answer, or a
  vault that can't be opened sends nothing: the silence is the alert. A sign that wasn't sent is tried again a minute
  later. It goes on during an update.
- **"Backups reach the bucket":** `secrets` pings by itself after each [copy](#the-copy-in-your-bucket) that worked, one
  with nothing new to send included. No route asks for it. A ping that fails doesn't fail the copy.
- **Setup:** `PUT /api/backups/heartbeat` with both addresses (`Heartbeat` in `shared/heartbeat_contract.py`), an
  ordinary write with one entry in Activity and no undo, which `jess` passes on (`PUT /heartbeat`). `secrets` pings both
  addresses, and saves them only when both answered: otherwise `422 heartbeat_refused`, with `test`, the problem of each
  (`no_answer`, `no_check`, or `same` when both are one check). healthchecks.io answers 200 for a check it doesn't have,
  with "not found" in the body, which counts as `no_check`. An address that isn't HTTPS is an `invalid_value`.
- **The file:** `vault/heartbeat.json`, mode `600`, not encrypted: the two addresses and when each sign last arrived. It
  is written aside and takes its place whole. The [nightly snapshot](#local-backups) copies it, the bucket gets it with
  the rest, and `jess restore` puts it back beside the vault. `jess new-vault` leaves it in place. A damaged one counts
  as none: the addresses are to type again.
- **The addresses aren't secrets** (D82): no inventory, reconnect checklist or record of uses has them, and no ping is
  in Activity.
- **Settings:** `GET /api/backups` also gives `heartbeat`: the addresses, and when each sign last arrived.
- **Tests:** `tests/test_heartbeat.py`, with `tests/heartbeat_bench.py` (no sign while a check fails, what the setup
  refuses, nothing in Activity, a request for a ping that can't choose where it goes, and the pings going on after a
  restore).
