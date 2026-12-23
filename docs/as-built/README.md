# As built

What exists in the code today, separate from the [spec](../spec/README.md), which describes the target. When the two differ, the [plan](../plan/00-implementation-plan.md) says whether the difference is a later milestone.

| Part | Built |
| --- | --- |
| [Backend](backend.md) | The API and the worker on PostgreSQL, with health, migrations and the job queue (M0); the user with row-level security, sign-in sessions, idempotency keys, the command layer with undo and Activity, spaces and settings, decision cards, passkeys and setup codes, the live stream of changes, the user's theme files (M1); the time engine's routines, wakes, the worker's loop over them and runs, repeating series and their occurrences, conditions, reminders and follow-ups, and the automations with run now, skip, move and pause (M2); the `secrets` container with its encrypted vault, secure fields, the secret inventory, the broker, the recovery kit and the master key's rotation, and the data folder as one git repository, with a commit per kept theme (M3) |
| [Stack](stack.md) | The production Compose file with its network layout, and the security self-check, `jess doctor --security` (M0; Jess's address and the API's sessions, M1; `secrets`, M3) |
| [Installer](installer.md) | `jess install`: the review of the server, then Jess installed, started and served on the tailnet (M0) |
| [Updater](updater.md) | `jess update` and `jess status`: newer releases installed nightly, or offered on a card first in ask mode, held until healthy, rolled back with a snapshot otherwise (M0) |
| [Front end](frontend.md) | The installable web app: design tokens, fonts, modes, the component library and its gallery, served by the API (M0); Sign in, the app's frame with live data, formats, shortcuts and the undo line, Activity, the Inbox with answers given offline, and Settings: You, Spaces, Keys and formats, Theme with the user's own theme, Devices (M1); Repeat and Remind me on the item page, its times moved or skipped one by one, and Automations (M2); the recovery kit's check code in the onboarding, the Inbox and Settings, Backups (M3) |
