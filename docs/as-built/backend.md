# Backend, as built

Built from the owner's FastAPI template, without its Google Cloud, file storage and API-key parts. How to work on it: [the backend guide](../guides/backend.md).

- **Processes:** `python -m jess api` and `python -m jess worker`, two processes of the image built from `jess/Dockerfile`. The image has no user of its own and runs under any UID and GID; both processes set the umask to `002`.
- **Routes:** `GET`/`HEAD /health` and `GET /ready` only, with the API docs in development. No sign-in yet (M1). In the image, the API also serves the built [web app](frontend.md) at every other address, except under `/api`.
- **Admin API:** for the host updater, which isn't built yet (tech §1.10). A second app the API process serves on its own port (`admin.port`, 8081), never on the app's, and only with the updater's token (`admin.token_file`, the `updater_token` secret in the image); without one, it refuses every request. `POST /admin/drain`, `GET /admin/drain-status`, `POST /admin/interrupt`, `POST /admin/read-only` and `POST /admin/resume` ([update pause](../guides/backend.md#update-pause)).
- **Database:** PostgreSQL 18 through psycopg 3, one transaction per request or job. Two accounts: `jess_owner` for the migrations, `jess_app` for the processes, which owns nothing and changes no schema. No row-level security yet: it comes with the `users` table (M1).
- **Tables:** `worker_ticks` (the worker's tick, read by `/ready`), `update_pause` (one row: the update pause) and procrastinate's own tables (version 3.12).
- **Jobs:** declared with `@job`, queued with `defer` in the caller's transaction. No job is declared yet.
- **Host tools:** the `jess` command, with `jess doctor --security` only ([stack](stack.md)).
- **Health checks:** `python -m jess healthcheck api` calls `/health`; `healthcheck worker` reads the heartbeat file the worker touches after each tick it records (`worker.heartbeat_path`, set in the image only).
- **CI:** secret scan, ruff, import-linter, pyright, actionlint, the design checks, pytest on PostgreSQL 18, the [web app's checks](frontend.md), and the image built and run as the [production stack](stack.md), serving the web app, all behind `ci-ok`.
