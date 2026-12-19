# Backend, as built

Built from the owner's FastAPI template, without its Google Cloud, file storage and API-key parts. How to work on it: [the backend guide](../guides/backend.md).

- **Processes:** `python -m jess api` and `python -m jess worker`, two processes of the image built from `jess/Dockerfile`. The image has no user of its own and runs under any UID and GID; both processes set the umask to `002`.
- **Routes:** `GET`/`HEAD /health` (with the image's version and commit) and `GET /ready` only, with the API docs in development. No sign-in yet (M1). In the image, the API also serves the built [web app](frontend.md) at every other address, except under `/api`.
- **Database:** PostgreSQL 18 through psycopg 3, one transaction per request or job. Two accounts: `jess_owner` for the migrations, `jess_app` for the processes, which owns nothing and changes no schema. No row-level security yet: it comes with the `users` table (M1).
- **Tables:** `worker_ticks` (the worker's tick, read by `/ready`) and procrastinate's own tables (version 3.12).
- **Jobs:** declared with `@job`, queued with `defer` in the caller's transaction. No job is declared yet.
- **Host tools:** the `jess` command, with `jess doctor --security` ([stack](stack.md)) and `jess install` ([installer](installer.md)), and `jess_host.image_signature.verify_image`, which accepts an image digest only when cosign verifies the release workflow's signature of it, and refuses on any doubt.
- **Health checks:** `python -m jess healthcheck api` calls `/health`; `healthcheck worker` reads the heartbeat file the worker touches after each tick it records (`worker.heartbeat_path`, set in the image only).
- **CI:** secret scan, ruff, import-linter, pyright, actionlint, the design checks, pytest on PostgreSQL 18, the [web app's checks](frontend.md), the image built and run as the [production stack](stack.md), serving the web app, and `jess install` run on the runner with Tailscale and cosign faked ([installer](installer.md)), all behind `ci-ok`; it also checks the image's version and commit, in its labels and `/health`.
- **Releases:** the manual Release workflow (`.github/workflows/release.yaml`), on `main` for a commit whose CI passed, after the owner's approval: the version and notes from `scripts/release.py`, an amd64 and arm64 image on `ghcr.io/kahncode/jess` signed keylessly with cosign, then the tag and the GitHub release ([releasing](../guides/releasing.md)).
