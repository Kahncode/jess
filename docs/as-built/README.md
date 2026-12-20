# As built

What exists in the code today, separate from the [spec](../spec/README.md), which describes the target. When the two differ, the [plan](../plan/00-implementation-plan.md) says whether the difference is a later milestone.

| Part | Built |
| --- | --- |
| [Backend](backend.md) | The API and the worker on PostgreSQL, with health, migrations and the job queue (M0) |
| [Stack](stack.md) | The production Compose file with its network layout, and the first security self-check, `jess doctor --security` (M0) |
| [Installer](installer.md) | `jess install`: the review of the server, then Jess installed, started and served on the tailnet (M0) |
| [Updater](updater.md) | `jess update` and `jess status`: newer releases installed nightly, held until healthy, rolled back with a snapshot otherwise (M0) |
| [Front end](frontend.md) | The installable web app: design tokens, fonts, modes, the component library and its gallery, one screen, served by the API (M0) |
