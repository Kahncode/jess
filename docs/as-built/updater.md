# Updater

What `jess update`, `jess go-back`, `jess restore --test`, `jess status` and `jess layout` do today. The target:
[tech §1.10](../spec/technical/01-backbone.md), [§1.14, §1.18](../spec/technical/08-interface-and-checks.md),
[D40 and D41](../spec/decisions/d001-d050.md). How to use them: the [installing guide](../guides/installing.md#updates).
The code is in [host/jess_host/update/](../../host/jess_host/update/).

## When it runs

- `jess-update.service` runs `jess update --scheduled --root /srv/jess`, at every boot and from `jess-update.timer`:
  nightly by default, or every `JESS_UPDATE_EVERY` (`30m`, `2h`; 5 minutes at least) from `config/.env`. The installer
  writes and turns on both units; each run of `jess update` rewrites them when the setting changed
  ([timer.py](../../host/jess_host/update/timer.py)), and those of [going back to a time](#going-back-to-a-time), of
  [browsing from home](home-route.md#starting-and-removing-them) and of the [restore test](#the-restore-test) when they
  differ.
- One update at a time: a lock on `updates/lock`, released however the process ends. A second run says so and exits 1.
  `jess rotate-key` and `jess new-vault` take the same lock ([secrets](secrets.md#secrets)); so do `jess go-back`,
  `jess home-route` and `jess restore --test`, which wait for it.
- Three ways to run it: by hand, `jess update` installs the newest release at once, without asking, a skipped version
  included; `--scheduled`, the timer's, follows the update mode set in Jess ([Asking first](#asking-first)); `--check`
  does what the timer would up to the install, offering the release in ask mode, and installs nothing. `--check` neither
  repairs the folders, recovers an update nor runs the self-check: while an update is under way it says so and exits 1.

## A run, in order

Each slow step is announced before it starts, on the terminal and in the journal, so a run never sits silent.

Every run, `--check` included, first finishes or returns from an interrupted
[going back to a time](#going-back-to-a-time), unless an update is under way; while it can't, the run stops there and
exits 1.

1. **Repair the folders.** Each folder of the installer's layout gets back its owner, group and mode, and the
   [sandbox's AppArmor profile](#folders-and-secrets) is loaded if it isn't; each repair is recorded (tech §1.14). While
   a new release is in place but not yet confirmed (`switching`, `finishing`), it is that release's layout, applied as
   in step 8.
2. **Recover.** If the state file names an update under way, the interrupted run is finished or rolled back (below), and
   this run ends there; only an update stopped before its snapshot was complete goes on to the next steps.
3. **Self-check.** `jess doctor --security --json` of the current host tools. Its failures are recorded, and kept as the
   baseline: after the update, only a failure not among them counts. Jess is told at once what fails, with the messages,
   or that nothing does: `POST /admin/self-check/results`, at each run, while Jess isn't paused yet. If Jess can't take
   it, the journal says so and the update goes on: the next run tells it again. Jess keeps
   [one card](#the-self-checks-card) for it. A self-check that can't run stops the update, and nothing is told.
4. **Find a newer release.** By the timer and `--check`, the update mode first, from the admin API; when it can't be
   read, nothing is installed and the failure is recorded. The tags of the image's repository (from `JESS_IMAGE`), read
   from the registry's API, anonymously. Only the highest stable version (`X.Y.Z`, never a pre-release) above the
   running one is a candidate; if it failed here before, or, by the timer, you skipped it, nothing is installed until a
   newer one appears.
5. **Before anything changes:** free disk space (2 GB for Docker; the database's size plus 2 GB for the snapshot), the
   image pulled and its signature verified (D41), and its release notes read from it (`/app/release-notes.md`, as plain
   text).
   - In ask mode, only now is it offered and its answer read ([Asking first](#asking-first)). Then its Compose file is
     copied out to `updates/releases/<version>/`,
     [the brain's and the sandbox's images](#the-brains-and-the-sandboxs-images) it names are verified and pulled, and
     its host tools installed in `/opt/jess/<version>/`.
   - A failure here stops the update; Jess was never paused.
6. **Pause.** `POST /admin/drain`, then `GET /admin/drain-status` every 5 seconds until no job runs. After 10 minutes,
   `POST /admin/interrupt`, and 2 more minutes for the jobs to end. Then `POST /admin/read-only`.
7. **Snapshot**, in `updates/snapshots/<time>-<from>-to-<to>/`:
   - `database.dump` (`pg_dump --format custom --create`, run inside the PostgreSQL container as its superuser, then
     listed back with `pg_restore --list`, which must show Jess's tables),
   - `config/` copied with its owners and modes but without `vault-key/`, the vault's master key,
   - `vault/vault.db`, the vault still encrypted ([vault_file.py](../../host/jess_host/update/vault_file.py): SQLite's
     backup, so it is whole even while `secrets` writes; a damaged vault is copied as it is, and a link in its place
     stops the update),
   - `manifest.json` last, naming the release that ran by digest and its host tools.
   - A snapshot without its manifest is incomplete and never restored.
   - A failure here deletes the partial snapshot and lifts the pause.
8. **Switch.**
   - First the new release's layout: its own host tools, already in `/opt/jess/<version>/`, run `jess layout`, which
     creates the folders and secrets that are missing and fixes the owners and modes that differ, and loads its
     sandbox's AppArmor profile ([Folders and secrets](#folders-and-secrets)).
   - Then the staged Compose file into `config/`, the new image into `config/.env`, the new version into
     `backups/release.json` ([backups](backups.md#local-backups)), then `docker compose up --wait`.
   - Healthy means, within 5 minutes: `/health` answers with the new version, `/ready` answers 200 with a worker tick
     newer than the start, and the new host tools' self-check has no failure missing from the baseline, `mail-sending`
     and `home-route:rules` apart: what a Google sign-in may do, and what your rule in Tailscale lets through, is no
     release's doing.
   - The pause stays all along (D40).
9. **Finish.** `/usr/local/bin/jess` points at the new host tools, `POST /admin/resume` lifts the pause, then the
   cleanup.
10. **Or roll back.** `docker compose down` (or, when the Compose file doesn't work, every container of the `jess`
    project removed), `config/` replaced by the snapshot's (`vault-key/` is moved over from the replaced one, never
    deleted), the folders repaired to the previous release's layout, the vault's file replaced by the snapshot's,
    PostgreSQL started alone, the database dropped and created again from the dump, the stack started and checked as
    above against the previous version, the previous host tools linked, the pause lifted. The release is added to the
    failed ones and never tried again.
11. **If the rollback fails too,** the stack is taken down and stays down, the snapshot is kept, and the state records
    the recovery steps. Every later run does nothing but say so, until a person runs `jess update --rollback`, which
    tries the rollback again.

The data repository and `state/` aren't in the snapshot; no snapshot holds the vault's master key. `COMPOSE_PROFILES` in
`config/.env` is kept, so the [home route's containers](home-route.md) are updated and rolled back with the rest.
PostgreSQL's major upgrades are never automatic.

## The self-check's card

What fails in the self-check is one card in the Inbox, under Today, however many runs find it
(`jess/commands/updates/self_check.py`, tech §1.18). It names the first five failures and the command that shows them
all.

- It is raised, or takes new words, only when the checks that fail aren't the same as before, with one failure in
  Activity each time.
- A check that couldn't be made (`made` is false in the doctor's JSON) is told apart: the card says that it couldn't be
  made, not that your server may be less protected. When others really fail, the card is about those, and lists after
  them what couldn't be checked, up to five of each. Once made, if it fails, that is another failure, which asks again
  even if you had closed the card. For an update, both count as failures.
- "Leave it until it changes", or a dismissal, keeps it closed while the same checks fail. "I fixed it" closes it too,
  but the next run that still finds a failure asks again.
- It is a [notification](notifications.md) of a failure, once for the same checks: others that fail are another.
- A run whose self-check passes closes it. A failure after that is a new card, even of the same checks, and even if you
  had closed the last one.

## Folders and secrets

What an instance's folder needs is one list, `layout.changes` in [layout.py](../../host/jess_host/install/layout.py):
the `jess` account, `FOLDERS`, `SECRETS` and the sandbox's AppArmor profile.

- `jess install` applies it, and so does `jess layout`, which an update runs from the new release's host tools: the
  running ones don't know what the new release adds. So a folder or a secret added to that list reaches new and existing
  servers alike.
- The development stack has its own list, in [scripts/stack.py](../../scripts/stack.py), to change with it.
- `tests/test_compose.py` fails when `deploy/compose.yaml` mounts a folder or a secret of the instance that isn't in it.
- **The sandbox's AppArmor profile** ([apparmor.py](../../host/jess_host/install/apparmor.py)) is written to
  `/etc/apparmor.d/jess-sandbox` and loaded, so an update brings the new one before the container starts. At boot,
  AppArmor's own service loads it before Docker starts; the repair of each run loads it again if it isn't. Without
  AppArmor nothing is done; with it but no `apparmor_parser`, which would have Docker confine nothing, the installation
  or update stops and says what to install.
- `jess layout [--root /srv/jess]` prints one line per change and exits 0, or 1 with the reason. The previous release's
  updater calls it, so its name, `--root` and exit codes don't change.
- An existing secret keeps its value, and what is inside a folder is never touched. A secret appears whole or not at
  all, so an interruption never leaves an empty one. Running it again changes nothing more.
- It runs after the snapshot. A rollback therefore removes the secrets the failed release added to `config/`; the
  folders it added elsewhere stay, unused, and `config/vault-key/` is kept. The next release that needs them creates
  what is missing.
- If it fails, the update is rolled back.

## Asking first

In ask mode (Settings, Updates, "Ask me first"; `auto` is the default), the timer's run offers the verified release to
Jess, by its exact image (`repository@sha256:…`), with its notes: `POST /admin/updates/offers`. Jess raises one approval
card, written by code from the offer: "Install it tonight" or "Skip this version". Then the run reads the answer to that
offer, `GET /admin/updates/offers/<version>?image=…`:

| Answer | The run |
| --- | --- |
| none yet | installs nothing, exit 0: the version waits, at every run, until it is answered or a newer one replaces it |
| `install` | installs that image now, as above |
| `skip` | adds it to `skipped` in the state, installs nothing, and never offers it again; the next version is offered |
| can't be read, Jess down | installs nothing, exit 1, and records why |

A yes is for one offer: a version and one image. When the tag points to another image, that image is a new offer, asked
about again; a newer version takes the open card's place, and an earlier yes stays with its own offer. Undoing the yes
in Activity before the window clears it. A card that expires (after a year) answers nothing, so the version still waits.
The routes are in [jess/api/admin_updates.py](../../jess/api/admin_updates.py), the card in
[jess/commands/updates/](../../jess/commands/updates/).

## Results for Jess

Each outcome (`updated`, `rolled_back`, `rollback_failed`, `stopped`) and each release that couldn't be installed before
any pause (`failed`, once per release) is a result for Jess: an id, the versions, the target's release notes as plain
text, the reason and when. The results wait in the state (the last 50) and are sent at the end of each run,
`POST /admin/updates/results`, until Jess has them; Jess records each once, by its id, as one line in Activity and a row
of the Updates history. A run after a failed rollback sends nothing, as it does nothing else; the next run after the
recovery does.

## Interruptions

The state file names the phase before its first change, so a crash or reboot at any step resumes there at the next
start:

| Phase | At the next start |
| --- | --- |
| `pausing`, `snapshot` | once the previous release is healthy again, the partial snapshot deleted and the pause lifted; the update is tried again |
| `switching` | the new release's layout applied, then the release installed and started again, then checked: finished if healthy, rolled back otherwise |
| `finishing` | once the new release is healthy again, the host tools linked and the pause lifted |
| `rolling_back` | the rollback run again from its start |
| `rollback_failed` | nothing: Jess stays stopped until `jess update --rollback` |

`host/tests/test_update.py` kills the updater at every call it makes, for a healthy release and for one whose migration
breaks the previous image, and checks that the next start leaves Jess running one of the two, whole, with its data and
unpaused, even when, as after a reboot, Docker is still starting the stack.

After a reboot the service runs while Docker restarts the containers, so before lifting the pause without restarting the
stack (`pausing`, `snapshot`, `finishing`) the updater waits up to 5 minutes for the running release to be healthy. If
it isn't, the phase stays and the next run tries again.

## Going back to a time

`jess go-back` carries out what you [confirmed with your passkey](backups.md#going-back-to-a-time) (tech §2.8, D175).
The code is in [host/jess_host/go_back/](../../host/jess_host/go_back/).

- **When it runs:** `jess-go-back.path`, a systemd path unit, waits for `vault/go-back.json`, which only `secrets` can
  write, and starts `jess-go-back.service`. The file is read as root without following a link, must be under 15 minutes
  old, and is deleted whatever comes of it; an id is used once. It takes the updater's lock, and waits up to 15 minutes
  for an update under way.
- **In order:**
  1. *Preparing.* The database of that moment is restored into `updates/going-back/<id>/`, by the one-shot
     `postgres-restore` ([restore.sh](../../deploy/postgres/restore.sh)), from the last full backup before it, while
     Jess runs.
     - For a moment before the oldest one here, `secrets-fetch` first brings the backups from the bucket, with the
       [files you added](sources.md) that `backups/sources/` no longer has.
     - Then Jess is drained and made read-only as for an update, the passkeys, sessions,
       [devices that take notifications](notifications.md#a-device) and secret inventory are copied out
       ([kept.py](../../host/jess_host/go_back/kept.py)), and the data repository commits what it holds.
     - A failure so far changes nothing.
  2. *Swapping.* The stack stops, the two databases change places, the data repository goes back, PostgreSQL starts
     alone, the migrations run, the copy is loaded in place of the old rows, then the stack starts and must be healthy.
     The worker puts back in `sources/`, from `backups/sources/`, each file the database names and that is missing: the
     host tools never write there.
  3. *Finishing.* The pause is lifted and the database left moves to `updates/left/<id>/`, for 7 days. A full backup
     follows.
- **Undo** is the same without a restore: the database left takes its place again, with its data repository commit, and
  the other one is deleted. Only the newest can be undone.
- **A failure from the swap on** returns to the database and the files that were left (*returning*).
- **Interrupted**, it is finished or returned from at the next `jess go-back`, or by `jess update`, which does it first,
  at every boot too. The stage is in `updates/go-back.json`; `jess status` says when one isn't finished, and exits 1. A
  database left more than 7 days ago is deleted at the next run of either.
- **Tests:** `host/tests/test_go_back.py`, on a fake server whose databases are folders: going back, undo, each failure,
  a kill at every call, an approval that is old, false or a link. CI's `install` job does both for real.

## The restore test

`jess restore --test` proves that the bucket's last backup restores (tech §2.8, D64). The code is in
[host/jess_host/restore_test/](../../host/jess_host/restore_test/). Jess runs all along, and nothing of it changes.

- **When it runs:** `jess-restore-test.timer`, on the 1st of each month at 05:00, within an hour, or at the next boot if
  the server was off; or by hand. The installer and each `jess update` write its units. It holds the updater's lock
  while it runs, so an update waits for the next night; it waits up to an hour for one under way.
- **In order:**
  1. `secrets-fetch` brings the newest full backup and the changes after it to `updates/restore-test/`. The newest vault
     snapshot in the bucket must open with this server's key; it never leaves that container. Each file you added must
     be whole there, by its hash; none is kept. So must each large file that the
     [data folder's bundle](backups.md#local-backups) points at, which `python -m jess data objects` reads from it in
     the `worker`'s image.
  2. `postgres-restore-test` restores the database, by the same [restore.sh](../../deploy/postgres/restore.sh) as going
     back, without a network, a password or the backups on this server. It must have read into the last change in the
     bucket: recovery alone stops at a missing or damaged one without an error. Then it reads every table whole, so
     every page's checksum is verified, and counts its rows. The files you added over a day ago that it names must be
     among those found whole in the bucket.
  3. The counts are compared with the database in use, which has changed since: each table must have at least the rows
     that nothing wrote since the backup. After going back to a time, until a full backup of the new timeline is in the
     bucket, there is nothing to compare, and only the restore counts.
- **It leaves nothing:** its containers, found by their Compose labels, and its folder are removed before and after,
  whatever came of it. What a killed one left goes at the next run of `jess update`, which also runs at every boot.
- **The result** waits in `updates/restore-test.json` until [Jess has it](backups.md#the-restore-test), sent again at
  each run of `jess update`.
- **Exit codes:** `0` when it passed, or no bucket is set up; `1` when it failed; `75` when it couldn't be made now
  (Jess doesn't answer, an update isn't finished), which says nothing of the backups: Jess isn't told, and systemd tries
  again an hour later.
- **It needs** free disk space for twice the database and the data folder's bundle, plus 2 GB: too little fails it.
- **Tests:** `host/tests/test_restore_test.py`, on a fake server. CI's `install` job does it for real: it passes, fails
  while the bucket gives other bytes for the changes, passes again, and leaves no container, volume or file.

## Cleanup

After each healthy update: the images of Jess's repository other than the current and previous releases (listed with
`docker image ls <repository>`, so no other image is ever seen), the host tools' folders of other versions, the staged
releases, and all but the last 3 snapshots. What can't be deleted is recorded; the update stands.

The brain's and the sandbox's images go the same way: those that neither release's own Compose file names, read from
each release's image. When one can't be read, all of them stay.

## The brain's and the sandbox's images

The `brain` and `sandbox` containers have their own images. The release's Compose file, inside Jess's verified image,
names each by digest: `${JESS_BRAIN_IMAGE:-ghcr.io/kahncode/jess-brain@sha256:…}`,
`${JESS_SANDBOX_IMAGE:-ghcr.io/kahncode/jess-sandbox@sha256:…}`. So nothing else needs setting, and a rollback, which
puts the previous Compose file back, brings back the previous ones, or none.

- **The installer and the updater** ([part_images.py](../../host/jess_host/install/part_images.py)) read those names,
  check that the release workflow signed every image, as they do Jess's, and only then pull them, before anything is
  paused or started. A name without a digest is refused, except `jess-brain:local` and `jess-sandbox:local`, built from
  the sources.
- **An updater older than one of them** doesn't know this: Compose pulls the image as it starts the stack, by the digest
  in the Compose file it verified.

## Status and journal

- `updates/state.json` (root's alone) holds the phase, the update under way, the releases, the failed and skipped ones,
  the results Jess hasn't had and the last 50 events. `status.json`, at the instance's root (`root:jess`, `640`), is the
  part that people read: the phase, the current and previous releases, the release being installed, the failed and
  skipped ones, the last update with its outcome (`updated`, `rolled_back`, `rollback_failed`, `stopped`) and reason,
  the recovery steps and the events (`update`, `rollback`, `repair`, `failure`, `info`).
- Every line goes to the system journal, failures at the error priority: under systemd through the service's output, as
  `jess-update`, `jess-go-back`, `jess-home-route` or `jess-restore-test`; run by hand, through syslog, always as
  `jess-update`.
- Neither holds a secret: the updater's token is read from its file for each call to the admin API and sent only as a
  header.
- `jess status` shows the running release (from `config/.env` and the image's label), the previous one, the pause (from
  the admin API, or why it can't be read), the last update, the failed releases and the last 5 events; after a failed
  rollback, the recovery steps, with exit code 1.

## How it is built and tested

The decisions (the order, what counts as healthy, what to keep) are in `flow.py`, `switch.py`, `pause.py`,
`snapshot.py`, `health.py`, `cleanup.py` and `versions.py`; they call only the `Instance` of `ports.py`; `asking.py`
reads the mode and the answer, `results.py` sends the results.

- `system.py` is the real one, with `api.py` (the admin API and health), `registry.py` (the tags), `database.py` (dump,
  check, restore), `config_folder.py` and `vault_file.py` (`config/` and the vault in and out of a snapshot),
  `images.py` (the images here, and the brain's and the sandbox's that are unused) and `folders.py` (repairs, and the
  layout of a new release).
- The tests run the flow against a stateful fake (`host/tests/update_fakes.py`): each acceptance case, each failure, and
  the kill at every step; `test_update_asking.py` the modes, the answers and the results.
- The adapters' HTTP calls are tested against a local fake server.

CI's `update` job runs it for real: releases built from the change (`tests/host/publish_release.py`), published one at a
time to a local registry with faked signatures.

- 0.1.0 is installed with data; 0.2.0, which needs one more folder and one more secret, is installed with them, its
  Compose file and host tools, and the data and the other secrets kept; 0.3.0, which adds others and whose migration
  breaks it and the previous image, is rolled back with the snapshot, the vault's master key kept, and not tried again;
  an unsigned 0.4.0 is refused before Jess is paused; after 0.5.0, only the 0.2.0 and 0.5.0 images and host tools remain
  and the unrelated container is untouched; `jess status`, the status file and the journal say what happened, without a
  secret.
