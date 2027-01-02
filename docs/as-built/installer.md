# Installer

What `jess install` and `jess restore` do today. How to use it, and what it writes where: the
[installing guide](../guides/installing.md). The target: [tech §1.9, §1.10, §1.13](../spec/technical/01-backbone.md),
[§1.14](../spec/technical/08-interface-and-checks.md).

- **Built (M0):**
  - the system check (Ubuntu LTS 22.04+, Debian 12 and 13; amd64, arm64; root),
  - the review of the server with one fix offered at a time (Docker, Tailscale, cosign, ufw, unattended-upgrades, time
    sync, swap; warnings for memory and disk),
  - Tailscale's sign-in,
  - the `jess` user and group,
  - the `/srv/jess/` folders and secret files,
  - the image's pull and signature check,
  - the Compose file and host tools copied out of the verified image,
  - the host tools in `/opt/jess/<version>/`,
  - the stack's start,
  - `tailscale serve` of the app's port,
  - the login user in the `jess` group,
  - public SSH closed after confirmation,
  - the updater's systemd service and timer ([updater](updater.md)),
  - `jess doctor --security` at the end.
- **Built (M1):** Jess's address, `https://<the server's tailnet name>`, written to `config/.env` as `JESS_ADDRESS`; and
  at the very end, under the address, a setup code from `jess setup-code`, printed by that command straight to the
  terminal. A second run prints a new code and leaves the passkeys as they are. `--dry-run`, `--yes`, `--decline-fixes`,
  `--auth-key-file`, `--image`.
- **The image carries** `deploy/`, `host/` and `.python-version` under `/app` ([Dockerfile](../../jess/Dockerfile)), so
  the Compose file and the host tools always match the app's version. That Compose file names the
  [brain's and the sandbox's images](updater.md#the-brains-and-the-sandboxs-images) by digest, which the installer
  verifies and pulls too.
- **The sandbox's AppArmor profile** is written and loaded with the folders and secrets, on a server with AppArmor
  ([updater](updater.md#folders-and-secrets)). The fix that installs Docker installs the `apparmor` package too, whose
  parser loads it.
- **`jess restore`** (M3; tech §2.8, level 3; [host/jess_host/restore/](../../host/jess_host/restore/)): the installer's
  own steps up to a server with everything in place and nothing started, then the bucket's last backups, by the
  one-shots of [going back to a time](updater.md#going-back-to-a-time).
  - `release.json` first: another release than the command's stops it. Then the vault and its key, the heartbeat's
    addresses if there are any, the files, and the database last, each moved whole from `updates/restoring/`, so once
    the database is there all of it is, and a run after a failure goes on from there. Then the start, the pause lifted,
    the tailnet, the units and a full backup.
  - A setup code only when the address isn't the one the passkeys were made for.
- **The home route** ([as built](home-route.md)): the folder `state/home-exit/` and the path unit that runs
  `jess home-route`, on every server. Its containers start only once you set it up, and `jess restore` doesn't bring
  them back.
- The updater deletes older host tools' folders after a healthy update.
- **Tested** with a fake machine in `host/tests/`, and for real in CI's `install` job (Tailscale, cosign and the bucket
  faked).
