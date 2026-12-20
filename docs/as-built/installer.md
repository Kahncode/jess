# Installer

What `jess install` does today. How to use it, and what it writes where: the [installing guide](../guides/installing.md). The target: [tech §1.9, §1.10, §1.13, §1.14](../spec/technical/01-backbone.md).

- **Built (M0):** the system check (Ubuntu LTS 22.04+, Debian 12 and 13; amd64, arm64; root), the review of the server with one fix offered at a time (Docker, Tailscale, cosign, ufw, unattended-upgrades, time sync, swap; warnings for memory and disk), Tailscale's sign-in, the `jess` user and group, the `/srv/jess/` folders and secret files, the image's pull and signature check, the Compose file and host tools copied out of the verified image, the host tools in `/opt/jess/<version>/`, the stack's start, `tailscale serve` of the app's port, the login user in the `jess` group, public SSH closed after confirmation, the updater's systemd service and timer ([updater](updater.md)), and `jess doctor --security` at the end.
- **Built (M1):** Jess's address, `https://<the server's tailnet name>`, written to `config/.env` as `JESS_ADDRESS`; and at the very end, under the address, a setup code from `jess setup-code`, printed by that command straight to the terminal. A second run prints a new code and leaves the passkeys as they are. `--dry-run`, `--yes`, `--decline-fixes`, `--auth-key-file`, `--image`.
- **The image carries** `deploy/`, `host/` and `.python-version` under `/app` ([Dockerfile](../../jess/Dockerfile)), so the Compose file and the host tools always match the app's version.
- **Not yet:** Syncthing, the vault and backups (later milestones). The updater deletes older host tools' folders after a healthy update.
- **Tested** with a fake machine in `host/tests/`, and for real in CI's `install` job (Tailscale and cosign faked).
