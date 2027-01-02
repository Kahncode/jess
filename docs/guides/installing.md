# Installing

How to turn a server into a running Jess, reachable only over your tailnet, with one command. The target design is in
the [technical spec](../spec/technical/01-backbone.md) (§1.9 access, §1.10 updates, §1.13 the disk,
[§1.14](../spec/technical/08-interface-and-checks.md) file ownership) and [D41](../spec/decisions/d001-d050.md) (signed
images only). The code is in [host/jess_host/install/](../../host/jess_host/install/).

## Before you start

- **A server** running Ubuntu LTS (22.04 or later) or Debian 12 or 13, on Intel/AMD (`amd64`) or ARM (`arm64`), fresh or
  already in use: other software and its containers can share it. About 4 vCPU, 8 GB of memory (4 GB is a tight minimum)
  and 40 GB of disk ([operating notes](../spec/technical/07-bootstrap-backlog-ops.md)). Anything else is refused before
  anything changes.
- **A Tailscale account**, with [MagicDNS and HTTPS certificates](https://login.tailscale.com/admin/dns) turned on: the
  app is served at `https://<server>.<tailnet>.ts.net`, with a certificate Tailscale issues. To sign the server in
  without a browser, create an [auth key](https://login.tailscale.com/admin/settings/keys) and save it in a file on the
  server.
- **A login with sudo**, over SSH.
- **uv and git** on the server. uv runs the installer; git fetches the release:

```sh
sudo apt-get install --yes git curl
curl -LsSf https://astral.sh/uv/install.sh | sudo env UV_INSTALL_DIR=/usr/local/bin sh
```

## Install

One command, naming the release (the version tags are on the
[releases page](https://github.com/Kahncode/jess/releases)):

```sh
sudo uvx --from 'git+https://github.com/Kahncode/jess@v0.2.0#subdirectory=host' jess install
```

To see first what it would do, add `--dry-run`: it changes nothing and asks nothing.

It goes in this order, and stops with the reason at the first step that fails:

1. **Checks the system:** Ubuntu LTS or Debian 12 or 13, amd64 or arm64, run as root. Anything else is refused here.
2. **Reviews the server** and prints one line per item, `ok`, `gap` or `warning` (below).
3. **Offers each fix, one at a time.** Each lists its changes and the commands it runs, then waits for your yes. No
   answer is a no, and a declined fix changes nothing.
4. **Signs in to Tailscale** if it isn't: through the login link Tailscale prints, or with an auth key, from
   `--auth-key-file` or typed at a hidden prompt.
5. **Stops if Jess's needs aren't met:** Docker that works, Tailscale signed in, and cosign 3.
6. **Installs Jess**, after listing the changes and asking once:
   - the `jess` system user and group, and the folders of `/srv/jess/` (below);
   - the two database passwords and the tokens Jess's containers and the updater call each other with, generated once
     into secret files;
   - where the server has AppArmor, as Ubuntu and Debian do, the sandbox's profile, `/etc/apparmor.d/jess-sandbox`,
     written and loaded;
   - the image `ghcr.io/kahncode/jess:<version>`, pulled, then **verified**: only an image signed by this repository's
     release workflow is accepted ([releasing](releasing.md#the-signature)). An image that fails is never started, nor
     anything copied out of it;
   - from the verified image, without starting it: `config/compose.yaml` and the files it mounts, and the host tools,
     installed into `/opt/jess/<version>/` with their locked dependencies and the repository's Python
     (`.python-version`). `/usr/local/bin/jess` points at them;
   - the image of the brain's search, `ghcr.io/kahncode/jess-brain`, which that Compose file names by digest, verified
     the same way, then pulled;
   - the image of the sandbox, `ghcr.io/kahncode/jess-sandbox`, in the same way;
   - `config/.env`, with the `jess` user's UID and GID, the image by digest, and Jess's address,
     `https://<server>.<tailnet>.ts.net`, to which passkeys are bound;
   - the stack, started with `docker compose up --wait` until healthy;
   - the app's port served over HTTPS on the tailnet: `tailscale serve --bg --https=443 http://127.0.0.1:8080`. Never
     Funnel, never the admin port. If Funnel is on for port 443, or something else is served there, the installer stops.
7. **Offers to add your login user** (the one who ran `sudo`) to the `jess` group, so you can read and edit the shared
   folders.
8. **Offers to close public SSH**, if ufw opens it to anyone (below).
9. **Turns on the updater:** the systemd service `jess-update.service`, run at every boot, and its timer
   `jess-update.timer`, nightly (below); and `jess-go-back.path`, which waits for a
   [time to go back to](#going-back-to-an-earlier-time); `jess-home-route.path`, which waits for
   [browsing from home](../as-built/home-route.md) to be turned on or off; and `jess-restore-test.timer`, the monthly
   [restore test](#the-monthly-restore-test).
10. **Runs `jess doctor --security`** and prints the app's address, with a setup code under it
    ([below](#signing-in-the-first-time)).

## Signing in the first time

The installer ends with the app's address and a setup code under it:

```text
Jess is at https://<server>.<tailnet>.ts.net, from your devices on the tailnet.
Setup code: 4F7K-29QM
It works once, for 15 minutes. Open https://<server>.<tailnet>.ts.net, choose Use a code, and type it to create a passkey.
```

Open the address on a device on your tailnet, choose **Use a code**, type the code, then **Create a passkey**: the
device saves a passkey for Jess and you are signed in. Another device signs in with that passkey: synced by your
password manager, or your phone's through **Use another**.

The code works once, for 15 minutes, and stops working after five wrong tries. For a new one, run on the server:

```sh
sudo jess setup-code
```

It replaces the last code. Any passkey, made with a code or added in Settings, Devices, signs in and confirms
[going back to an earlier time](#going-back-to-an-earlier-time) (D175). Adding one in Settings asks for one you already
have. The command is also the way back in after losing every passkey, or after the server's name on the tailnet changed,
which stops the existing passkeys from working (tech §1.9, D54). The code is printed only there: never logged, and
stored only as a hash.

## The recovery kit

If the server is lost, the recovery kit and your backups bring Jess back. Without it, your saved connections and keys
can't be opened again. On the server, run:

```sh
sudo jess recovery-kit
```

It prints the kit, and keeps it in `/srv/jess/recovery-kit.txt`, which only root can read. Save it in your password
manager, then type the check code from its last line in Jess: in the onboarding, on the Inbox card or in Settings,
Backups. The kit holds the vault's master key, so it never goes through the web app (D62). Run the command again to see
the same kit. If the file is gone, it makes a new version, to save again.

To give the vault a new key, for example if someone may have seen your kit:

```sh
sudo jess rotate-key
```

It encrypts every value again, which stops Jess's connections and keys for a few seconds, and prints the new kit. If it
fails or is interrupted, everything still opens: run it again. It doesn't run beside an update, and after an interrupted
one it asks you to run `sudo jess update` first, or `sudo jess go-back` after an interrupted
[going back](#going-back-to-an-earlier-time). A copy of the vault made before opens only with the kit of its time, so
keep the old kit as long as you keep such a backup.

## Without the vault

When the vault can't be opened (its key is lost or wrong, or its file is damaged), Jess starts with everything else.
Settings, Connections lists the keys to bring back, and what needs one waits.

- **You have the key**, in the recovery kit of that vault: put the kit's `Vault key` line, without its name, in
  `/srv/jess/config/vault-key/master.key` (owner `jess`, mode `400`), then run
  `sudo docker compose --env-file /srv/jess/config/.env -f /srv/jess/config/compose.yaml restart secrets`. Everything is
  back within seconds, with nothing to enter.
- **You don't**: start again without the old vault.

```sh
sudo jess new-vault
```

It makes an empty vault with a new key, and refuses while the vault opens. Nothing is deleted: the old vault stays in
`/srv/jess/vault/` and its key file, if there was one, in `config/vault-key/`, with the time in their names. Then enter
each key in Settings, Connections, and save the new recovery kit. Jess never starts a new vault by itself (D73).

## Going back to an earlier time

In Jess, under Settings, Backups: pick a time, then confirm with any of your passkeys. Within a minute Jess stops, for
about 5 minutes, and opens as it was then: tasks, settings and files. Your connections, keys and passkeys stay as they
are now. The last 7 days come from the server; an older time comes from your bucket, and takes longer.

What you left stays on the server for 7 days, in `/srv/jess/updates/left/`, and Undo brings it back, from the same page.
It needs free disk space for a second database.

- `sudo journalctl -t jess-go-back` shows what it did. If it fails, Jess returns to what you left.
- If it was interrupted, `sudo jess go-back` finishes it, or returns from it; so does the next `jess update`, which also
  runs at every boot.
- If you have no passkey left, run `sudo jess setup-code` and create one with that code.

## The monthly restore test

On the 1st of each month, the server restores the last backup of your bucket beside Jess, checks its rows against the
database in use and that its vault opens, then deletes it. Settings, Backups shows the last test; a card in the Inbox
says when one failed. It needs free disk space for twice the database.

- `sudo jess restore --test` runs it now, once you fixed what failed, for example.
- `sudo journalctl -t jess-restore-test` shows what each monthly one did. One you run by hand says it on the screen, and
  in the journal as `jess-update`.

## Restore on a new server

If the server is lost, one command brings Jess back from your bucket, with everything up to the last copy, at most an
hour old by default. You need the newest [recovery kit](#the-recovery-kit), made after you set up the bucket.

1. **Turn the old server off** if it still runs: two of them would mix their backups in the bucket.
2. **Remove it from your tailnet**, on Tailscale's [Machines page](https://login.tailscale.com/admin/machines), then
   give the new server its name, for example with `sudo hostnamectl hostname <server>` before signing in to Tailscale.
   Passkeys only work at the address they were made for.
3. **Prepare the new server** as in [Before you start](#before-you-start), then run, with the release that made the
   backups:

```sh
sudo uvx --from 'git+https://github.com/Kahncode/jess@v0.2.0#subdirectory=host' jess restore
```

It goes as [the installer](#install) does: the review, the fixes, Tailscale, then Jess's user, folders and verified
image. Then, before anything starts:

- it asks for the recovery kit: paste it whole, down to its check code. The lines `jess recovery-kit` prints before it
  may be there too. To read it from a file instead, `--kit PATH`; delete that file afterwards;
- it reads in the bucket which release made the backups. If it isn't this command's, it stops and prints the command to
  run, so any release will do for a first try;
- it brings back the vault with its key, the heartbeat's addresses, your files and the database, with new passwords for
  the database;
- it starts Jess, serves it on the tailnet, makes a full backup, and offers what the installer offers last: your login
  in the `jess` group, and closing public SSH.

Sign in with your passkey. If the server's name changed, a setup code is printed instead, for a new passkey. Lines you
had added to `config/.env` aren't in the backups: add them again.

If it stops, fix what it says and run it again: it starts over, or goes on once the database is in place. It refuses to
run where Jess already is. It takes the [installer's options](#options), but for `--dry-run`.

## The review

| Item | `ok` when | The fix offered |
| --- | --- | --- |
| `docker` | `docker version` and `docker compose version` answer | Docker Engine and the Compose plugin from [Docker's apt repository](https://docs.docker.com/engine/install/), and the `apparmor` package, without which Docker confines no container. A Docker that is installed but broken is left alone: fix it, then run again |
| `tailscale` | signed in | Tailscale from [Tailscale's apt repository](https://pkgs.tailscale.com/stable/), then the sign-in (step 4) |
| `cosign` | version 3 or later | Sigstore's `.deb` of cosign 3.1.7 from its GitHub release, checked against its SHA-256 pinned in the code |
| `firewall` | ufw on and refusing incoming connections by default, or firewalld on | ufw: deny incoming, allow outgoing, allow everything on `tailscale0`, allow Tailscale's `41641/udp`, keep SSH's port open, turn it on |
| `ssh` | SSH listens only on the server itself or the tailnet, or the firewall refuses it | none here: closing it comes last (below) |
| `security-updates` | unattended-upgrades installed and `APT::Periodic::Unattended-Upgrade "1"` | install unattended-upgrades, write `/etc/apt/apt.conf.d/20auto-upgrades` |
| `clock` | `timedatectl` says synchronised, or NTP on | `timedatectl set-ntp true`, installing systemd-timesyncd if no NTP service is there |
| `swap` | some swap is on | a 2 GB `/swapfile`, on now and in `/etc/fstab` |
| `memory` | 8 GB or more | none: a warning under 8 GB, and a stronger one under 4 GB |
| `disk` | 40 GB or more | none: a warning under 40 GB |

Sizes allow 10% for what the kernel and the file system keep for themselves: a 4 GB server reports a little less.

## Closing public SSH

The installer closes SSH to the internet only with ufw, and only after you confirm that you can log in over Tailscale.
It prints the command to try, `ssh <you>@<server>.<tailnet>.ts.net`, from a second terminal on a device on your tailnet,
and asks whether it worked. Only on a yes does it list the changes and ask again: it allows SSH's port on `tailscale0`,
then deletes the ufw rules that open it to anyone, IPv4 and IPv6. `--yes` never answers these two questions, and without
a person at the terminal they are a no. Keep your first session open until you have logged in again.

With firewalld, or another firewall, the review reports SSH and leaves it to you.

## What it writes

| Path | Owner:group | Mode | |
| --- | --- | --- | --- |
| `/srv/jess/` | `jess:jess` | `750` | |
| `data/`, `backups/`, `captures/`, `sources/`, `imports/`, `workspaces/` | `jess:jess` | `2770` | setgid: new files get the group (tech §1.14) |
| `backups/db/` | `999:jess` | `2750` | the database's backups, written by PostgreSQL's image user and read by the group (tech §2.8) |
| `backups/vault/` | `jess:jess` | `700` | the vault's nightly snapshots, still encrypted, and those of the heartbeat's addresses |
| `backups/data/` | `jess:jess` | `2770` | the nightly bundles of `data/`, and in `lfs/` a copy of each large file they only point at |
| `backups/sources/` | `jess:jess` | `2770` | a copy of each file of `sources/`, the files you added (tech §2.9) |
| `db/` | `999:999` | `700` | PostgreSQL's image user; created once, never changed after |
| `config/` | `root:jess` | `750` | |
| `config/.env` | `root:jess` | `640` | `JESS_ROOT`, `JESS_UID`, `JESS_GID`, `JESS_IMAGE`, `JESS_ADDRESS`, and `COMPOSE_PROFILES` once you set up browsing from home; other lines you add are kept |
| `config/compose.yaml`, `config/postgres/`, `config/sandbox/`, `config/egress/` | `root:root` | `644` | from the image |
| `config/secrets/` | `root:root` | `700` | |
| `config/secrets/db_owner_password`, `db_app_password` | `root:root` | `444` | read by PostgreSQL's user and by Jess's, inside the containers; the folder closes them to everyone else |
| `config/secrets/updater_token` | `jess:jess` | `400` | read by the API |
| `config/secrets/secrets_token` | `jess:jess` | `400` | Jess's credential to `secrets`: read by the API, the worker and `secrets` |
| `config/secrets/brain_token` | `jess:jess` | `400` | what Jess and the brain's search call each other with: read by the API, the worker and `brain` |
| `config/secrets/sandbox_token` | `root:root` | `444` | Jess's credential to the sandbox: read by the API, the worker and `sandbox`, which has a user of its own; the folder closes it to everyone else |
| `config/secrets/egress_token` | `jess:jess` | `400` | the credential of the sandbox's proxies to `secrets`: read by them and `secrets` |
| `config/egress-keys/`, `config/run-tokens/`; `config/sandbox-ca/`, a certificate | `jess:jess` | `700`; `755` | [the keys of the sandbox's way out](../as-built/egress.md#keys-of-the-proxy), made at the first start |
| `state/`, `state/home-exit/` | `jess:jess` | `750`, `700` | what makes Jess a device of your tailnet once you set up [browsing from home](../as-built/home-route.md). In no backup |
| `index/` | `jess:jess` | `700` | the brain's search index, written by `brain` alone. In no backup: it is made again from `data/` when it is missing (tech §6.2) |
| `vault/` | `jess:jess` | `700` | the vault's encrypted store and the heartbeat's addresses, mounted into `secrets`, read-only into its one-shot `secrets-key`, into `secrets-rotate` while `jess rotate-key` or `jess new-vault` runs, and into `secrets-fetch` while `jess go-back`, `jess restore` or its monthly test brings backups back from the bucket (tech §6.1) |
| `config/vault-key/` | `jess:jess` | `700` | the vault's master key, `master.key` (`400`), which the one-shot `secrets-key` writes on the first start, `jess rotate-key` and `jess new-vault` replace, and `secrets` reads at every start, mounted read-only |
| `recovery-kit.txt` | `root:root` | `600` | written by `jess recovery-kit` and `jess rotate-key`: [the recovery kit](#the-recovery-kit) |
| `/etc/apparmor.d/jess-sandbox` | `root:root` | `644` | the sandbox's AppArmor profile, where the server has AppArmor: loaded at every boot |
| `/opt/jess/<version>/` | `root:root` | `755` | the host tools: `source/` and `venv/`; uv's Pythons in `/opt/jess/python/` |
| `/usr/local/bin/jess` | | | a link to `/opt/jess/<version>/venv/bin/jess` |
| `updates/` | `root:root` | `700` | the updater's: its state, the staged releases and the snapshots, which hold the database and the secrets |
| `status.json` | `root:jess` | `640` | written by the updater: the release, the last update, the recent events and, after a failed rollback, how to recover |
| `backups/release.json` | `root:jess` | `640` | which release makes the backups, and Jess's address: `jess restore` reads it in the bucket |
| `updates/left/` | `root:root` | `700` | the database left by going back to a time, for 7 days |
| `/etc/systemd/system/jess-update.service`, `jess-update.timer` | `root:root` | `644` | the updater, at every boot and on its timer |
| `/etc/systemd/system/jess-go-back.service`, `jess-go-back.path` | `root:root` | `644` | going back to a time, once your passkey confirmed it |
| `/etc/systemd/system/jess-home-route.service`, `jess-home-route.path` | `root:root` | `644` | browsing from home turned on or off, once asked in Settings |
| `updates/restore-test/` | `root:root` | `700` | the backup being tested, only while the [restore test](#the-monthly-restore-test) runs |
| `/etc/systemd/system/jess-restore-test.service`, `jess-restore-test.timer` | `root:root` | `644` | the monthly restore test |

Backups also go to a bucket you own once you set it up in Settings, Backups, every hour; `JESS_BACKUP_EVERY_MINUTES` in
`config/.env` changes that, from 15 to 1440 minutes.

## Running it again

Run the same command again at any time: it reviews the server, offers the fixes still missing, and changes only what
differs from what it would install.

- It never replaces a secret (it may fix the secret's owner and mode) and never touches what is inside `db/`, `data/`,
  `vault/`, `config/vault-key/`, `config/egress-keys/`, `config/run-tokens/`, `config/sandbox-ca/`, `captures/`,
  `sources/`, `imports/`, `workspaces/` or the four folders of `backups/`.
- When there was nothing to change, it says so. It prints a new setup code, which replaces the last one; your passkeys
  keep working as long as the server's name on the tailnet stays the same.

## Updates

The instance updates itself: `jess-update.timer` runs `jess update --scheduled` nightly (03:00, within an hour), and the
service also runs at every boot, so an update a reboot interrupted is finished or rolled back.

- That run follows the mode chosen in Jess, under Settings, Updates: **Install it at night** (the default) installs the
  newest signed release; **Ask me first** offers it on a card in the Inbox, and installs it in a later run only after
  "Install it tonight" for that exact version and image.
- When Jess can't be reached, or its mode or answer can't be read, the timer installs nothing and records why.
- To check more often, set `JESS_UPDATE_EVERY` in `config/.env`, then run `sudo jess update` once to apply it:

| `JESS_UPDATE_EVERY` | The timer |
| --- | --- |
| `nightly`, or no line | nightly, the default |
| `30m`, `2h` | that long after each run; 5 minutes at least |

- `sudo jess update` installs the newest signed release at once, with the same checks, without asking, a skipped version
  included. Only one update runs at a time.
- `sudo jess update --check` runs the timer's check now and installs nothing: it looks for a newer release, pulls it and
  checks its signature, and in ask mode offers it on its card at once, so you can answer before the night. The next run
  of the timer installs it if you said yes.
- `sudo jess status` shows the release that runs, the previous one, the pause, the last update and the recent events.
  Its exit code is `1` while a failed rollback leaves Jess stopped, and it then lists the recovery steps; or while
  [going back to an earlier time](#going-back-to-an-earlier-time) isn't finished.
- `sudo journalctl -t jess-update` shows every update, rollback, repair and failure.
- After a failed rollback, fix what `jess status` and the journal show, then run `sudo jess update --rollback`.

An update also creates the folders and secrets the new release adds to [the list above](#what-it-writes), so there is
nothing to run by hand. How an update goes, and what it keeps: the [updater as built](../as-built/updater.md).

## Options

| Option | |
| --- | --- |
| `--release X.Y.Z` | the version to install; by default, the one `uvx --from …@vX.Y.Z` fetched the installer from |
| `--dry-run` | list the fixes it would offer and the changes it would make; change nothing, ask nothing |
| `--yes` | answer yes to every question, except the two before closing SSH |
| `--decline-fixes` | answer no to every fix of the review; Jess is still installed if the server has what it needs |
| `--auth-key-file PATH` | sign in to Tailscale with the auth key in this file. There is no option for the key itself: a command's arguments are visible to every user of the server |
| `--root PATH` | Jess's folder, `/srv/jess` by default |
| `--image REPOSITORY` | another registry's copy of the image, `ghcr.io/kahncode/jess` by default. Its signature must still be the release workflow's. The brain's and the sandbox's images still come from where the release names them |

Exit codes: `0` when Jess runs, its self-check passes and it printed a setup code; `1` when the installer stopped,
saying why, the self-check found a failure, or no setup code could be made; `2` for a usage error. `jess restore` has
the same ones, but needs a setup code only when Jess's address changed.

## Secrets

Generated passwords and tokens are written straight into their files, and an auth key reaches `tailscale up` as
`--auth-key=file:<path>`, from a file only root can read, deleted right after. None is printed, logged, or passed as a
command's argument; nor is the recovery kit, which `jess restore` hands to `secrets`' own one-shot on its standard
input. The setup code is printed by `jess setup-code` itself, straight to your terminal: the installer never holds it.

## How it is built and tested

The decisions are separate from the system calls. `server.py` reads the facts; `review.py`, `fixes.py`, `ssh.py`,
`layout.py`, `stack.py`, `tailnet.py` and `host_tools.py` turn them into actions (`actions.py`): plain data that
`--dry-run` lists and the run applies one at a time through a `Machine`. Only `system.py` touches the server. The tests
(`host/tests/test_install*.py`) run the installer against a fake machine, without Docker or root: the owners and modes,
a second run, `--dry-run`, declined fixes, SSH, a failed verification, unsupported systems and secrets.

CI's `install` job runs it for real on a disposable runner, with Tailscale and cosign faked
(`tests/host/fake_tailscale.py`, `fake_cosign.py`) and the image built from the change, served by a local registry that
also stands for an unrelated container: Jess becomes healthy, the folders match tech §1.14, the self-check passes, the
recovery kit holds the vault's key for root alone and a new key makes a new kit, a wrong key leaves Jess running until
`jess new-vault`, the unrelated container and Docker are untouched, and a second run and `--dry-run` change nothing.

- With the passkey made there, Jess goes back to a time and undoes it.
- The restore test passes, fails while the bucket is damaged, and leaves nothing.
- At the end the machine is emptied, and `jess restore` brings Jess back from a bucket (`tests/host/fake_s3.py`) with
  the kit: the last data and files, the same passkey, and the vault.
