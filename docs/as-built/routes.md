# Routes, as built

The API's routes, by area and sorted by path. How a route is written: [the API](../guides/api.md).

- Under `/api`, every route is behind the [guard](../guides/api.md#the-apis-guard): sign-in session, CSRF header,
  idempotency keys.
- Every write, but a chat's, answers the change set it recorded and its summary, for the undo line.
- In the image, the API also serves the built [web app](frontend.md) at every other address, except under `/api`.
- The API docs are served in development.
- A row that starts with "Under" stands for every route under that path.
- The list is not complete: for a feature with a page of its own, see [that page](README.md) too, as for
  [the brain](brain.md), [people](people.md), [services](services.md) and [how you write](writing.md).

## Health, spaces and settings

| Route | Notes |
| --- | --- |
| `GET /api/agreement/soul` | [the soul file](agreement.md) |
| `PUT /api/agreement/soul` | [the soul file](agreement.md) |
| `GET /api/agreement/working` | [how to work with you](agreement.md) |
| `PUT /api/agreement/working` | [how to work with you](agreement.md) |
| `GET /api/manifest.webmanifest` | public: [the theme](backend.md#theme) |
| `GET /api/onboarding` | [the onboarding](backend.md#onboarding) |
| `POST /api/onboarding/confirm` | [the onboarding](backend.md#onboarding) |
| `POST /api/onboarding/finish` | [the onboarding](backend.md#onboarding) |
| `PUT /api/onboarding/help` | [the onboarding](backend.md#onboarding) |
| `POST /api/onboarding/news` | [the onboarding](backend.md#onboarding) |
| `POST /api/onboarding/skip` | [the onboarding](backend.md#onboarding) |
| `GET /api/settings` | |
| `PATCH /api/settings` | |
| `PUT /api/settings/device` | the app's language and time zone, recorded only when they change |
| `GET /api/spaces` | each space listed with how many tasks, projects, goals, objectives and follow-ups it holds, and while it is paused, until when |
| `POST /api/spaces` | |
| `PATCH /api/spaces/{id}` | |
| `DELETE /api/spaces/{id}` | refused while the space isn't empty, and for the only one; with `move_to`, everything in it moves to that space first, in the same change set, so one undo brings both back |
| `POST /api/spaces/{id}/move-everything` | every item to another space, finished and dropped ones included |
| `POST /api/spaces/{id}/pause` | [automations](time-engine.md#automations) |
| `POST /api/spaces/{id}/resume` | [automations](time-engine.md#automations) |
| `GET /api/theme` | [the theme](backend.md#theme) |
| `PUT /api/theme/draft/{name}` | [the theme](backend.md#theme) |
| `DELETE /api/theme/draft/{name}` | [the theme](backend.md#theme) |
| `POST /api/theme/keep` | [the theme](backend.md#theme) |
| `GET /api/theme/{draft\|live}/{name}` | [the theme](backend.md#theme) |
| `GET /api/updates` | the Updates page: the running version and when the updater installed it, the update mode, the newer version waiting and its notes, and the history, results and skipped versions, newest first |
| `GET /health` | with the image's version and commit |
| `HEAD /health` | with the image's version and commit |
| `GET /ready` | |

## Items

| Route | Notes |
| --- | --- |
| Under `/api/goals` | [the goals' numbers](goals.md#in-chats-and-the-api) |
| `GET /api/items` | filtered by [the filter of every view](views.md#the-filter) and due dates; sorted by creation, due date, priority or title; paged with `offset` and `limit`, up to 2,000, in nine queries a page; each with its labels, its progress, its [next step](next-step.md), when it is planned next, while it waits, its open wait, and while it repeats, its oldest open occurrence |
| `POST /api/items` | |
| `GET /api/items/{id}` | the item with its labels, parent, children, links, waits, update log, progress and [next step](next-step.md), whether you want it [left alone](slow-burn.md), and how it repeats with its 50 oldest late occurrences, the 50 soonest to come and its last 50 others |
| `PATCH /api/items/{id}` | |
| `PUT /api/items/{id}/body` | refused with both versions when the body changed since the revision it started from |
| `POST /api/items/{id}/bring-back` | |
| `POST /api/items/{id}/complete` | |
| `POST /api/items/{id}/drop` | |
| `POST /api/items/{id}/labels` | |
| `DELETE /api/items/{id}/labels/{label_id}` | |
| `POST /api/items/{id}/log` | a note or comment |
| `PUT /api/items/{id}/parent` | |
| `PUT /api/items/{id}/place` | [places](calendars.md#places) |
| `GET /api/items/{id}/reminders` | [reminders](time-engine.md#reminders-and-conditions) |
| `POST /api/items/{id}/reminders` | [reminders](time-engine.md#reminders-and-conditions) |
| `PUT /api/items/{id}/repeat` | [repeating](time-engine.md#repeating-series) |
| `DELETE /api/items/{id}/repeat` | [repeating](time-engine.md#repeating-series) |
| `GET /api/items/{id}/repeat/times` | [repeating](time-engine.md#repeating-series) |
| `POST /api/items/{id}/set-aside` | |
| `PUT /api/items/{id}/space` | out of its parent, if it has one, in the same change set |
| `POST /api/items/{id}/wait` | |
| `GET /api/labels` | each with how many items carry it |
| `POST /api/labels` | |
| `PATCH /api/labels/{id}` | |
| `DELETE /api/labels/{id}` | |
| `POST /api/labels/{id}/merge` | |
| `GET /api/views` | [the views you keep](views.md#the-views-you-keep), in their order |
| `POST /api/views` | |
| `PATCH /api/views/{id}` | its name or its filter |
| `DELETE /api/views/{id}` | |
| `POST /api/views/{id}/move` | to a place among the others |
| `POST /api/links` | |
| `DELETE /api/links/{id}` | |
| `POST /api/occurrences/{id}/move` | [repeating](time-engine.md#repeating-series) |
| `POST /api/occurrences/{id}/skip` | [repeating](time-engine.md#repeating-series) |
| `PUT /api/occurrences/{id}/window` | [repeating](time-engine.md#repeating-series) |
| `PUT /api/reminders/{id}` | [reminders](time-engine.md#reminders-and-conditions) |
| `DELETE /api/reminders/{id}` | [reminders](time-engine.md#reminders-and-conditions) |
| Under `/api/slow-burn` | [what you never get to](slow-burn.md) |
| Under `/api/weeks/{week}` | the [weekly objectives](weekly-objectives.md) |

## The Inbox, Activity and automations

| Route | Notes |
| --- | --- |
| `GET /api/activity` | newest first, paged with `before` and `limit`, filtered by `actor`, given once or more, `space_id`, `agent_key_id`, `failed`, searched with `q`; each entry says whether it can be undone, or what changed since, and names each row it touched |
| `POST /api/activity/{id}/undo` | |
| `GET /api/automations` | [automations](time-engine.md#automations) |
| `POST /api/automations/conditions/{id}/pause` | [automations](time-engine.md#automations) |
| `POST /api/automations/conditions/{id}/resume` | [automations](time-engine.md#automations) |
| `POST /api/automations/routines/{name}/move-next` | [automations](time-engine.md#automations) |
| `POST /api/automations/routines/{name}/pause` | [automations](time-engine.md#automations) |
| `POST /api/automations/routines/{name}/resume` | [automations](time-engine.md#automations) |
| `POST /api/automations/routines/{name}/run-now` | [automations](time-engine.md#automations) |
| `POST /api/automations/routines/{name}/skip-next` | [automations](time-engine.md#automations) |
| `PUT /api/automations/routines/{name}/space` | [automations](time-engine.md#automations) |
| `GET /api/decisions` | the open cards in the Inbox's groups: `today`, `this_week`, which ends on Sunday or three days after today, whichever is later, and `no_rush`, each with what sits beside it, `beside`, for the kinds that have one: [the time engine's cards](commands.md#the-time-engines-cards-in-the-inbox) |
| `GET /api/decisions/{id}` | |
| `POST /api/decisions/{id}/answer` | with the card's `version` |
| `POST /api/decisions/{id}/chat` | the chat [about a card](chat.md#about-an-inbox-card) |
| `POST /api/decisions/{id}/dismiss` | with the card's `version` |
| `GET /api/events` | [the live stream](backend.md#live-updates) |
| Under `/api/goals-reviews` | [the goals review](goals-review.md#what-is-in-it) |
| Under `/api/notifications` | [the notifications](notifications.md) |
| Under `/api/push` | [the notifications](notifications.md) |
| Under `/api/reviews` | [the weekly review](weekly-review.md#what-is-in-it) |
| Under `/api/routines` | [routines](routines.md#api) |
| Under `/api/send-list` | [the send list](brief-and-wrap.md#the-send-list) |

## Windows, rules and the plan

| Route | Notes |
| --- | --- |
| `POST /api/blocks/{id}/move` | [the plan](replanning.md#replanning) |
| `GET /api/blocks/{id}/place` | [the plan](replanning.md#replanning) |
| `POST /api/blocks/{id}/unpin` | [the plan](replanning.md#replanning) |
| `GET /api/days/{day}` | [a day](days-and-week.md#a-day) |
| `POST /api/days/{day}/tasks` | [a day](days-and-week.md#a-day) |
| `GET /api/items/{id}/can-happen` | [when things may happen](scheduling.md) |
| `POST /api/items/{id}/can-happen` | [when things may happen](scheduling.md) |
| `PUT /api/items/{id}/hours` | [when things may happen](scheduling.md) |
| `PUT /api/modes/{mode}/opening-hours` | [when things may happen](scheduling.md) |
| `DELETE /api/modes/{mode}/opening-hours` | [when things may happen](scheduling.md) |
| `GET /api/opening-hours` | [when things may happen](scheduling.md) |
| `PUT /api/places/{id}/opening-hours` | [when things may happen](scheduling.md) |
| `DELETE /api/places/{id}/opening-hours` | [when things may happen](scheduling.md) |
| `GET /api/plan` | [the plan](replanning.md#replanning) |
| `GET /api/plan/days` | [the plan](replanning.md#replanning) |
| `POST /api/plan/days/{day}/keep-to-limit` | [days longer than your limit](scheduling.md#days-longer-than-your-limit) |
| `POST /api/plan/exceptions` | [the plan](replanning.md#replanning) |
| `GET /api/plan/first` | [the first plan](replanning.md#the-first-plan) |
| `POST /api/plan/first` | [the first plan](replanning.md#the-first-plan) |
| `POST /api/plan/first/{run_id}/keep` | [the first plan](replanning.md#the-first-plan) |
| `POST /api/plan/items/{id}/next-week` | [the plan](replanning.md#replanning) |
| `GET /api/plan/learned` | [what is learned](scheduling.md#what-is-learned) |
| `POST /api/plan/replan` | [the plan](replanning.md#replanning) |
| `GET /api/plan/runs/{id}` | [the plan](replanning.md#replanning) |
| `GET /api/plan/slipped/{day}` | [what slipped](replanning.md#what-slipped) |
| `GET /api/plan/timeline` | [the timeline](scheduling.md#the-timeline) |
| `GET /api/rules` | [when things may happen](scheduling.md) |
| `POST /api/rules` | [when things may happen](scheduling.md) |
| `PATCH /api/rules/{id}` | [when things may happen](scheduling.md) |
| `DELETE /api/rules/{id}` | [when things may happen](scheduling.md) |
| `GET /api/time-off/holidays` | [public holidays](time-off.md#api) |
| `PUT /api/time-off/holidays/calendars` | [public holidays](time-off.md#api) |
| `PUT /api/time-off/holidays/days/{day}` | [public holidays](time-off.md#api) |
| `PUT /api/time-off/holidays/names` | [public holidays](time-off.md#api) |
| `GET /api/travel` | [travel blocks](travel.md#travel-blocks) |
| `POST /api/travel/{id}/mode` | [travel blocks](travel.md#travel-blocks) |
| `GET /api/travel/{id}/ways` | [travel blocks](travel.md#travel-blocks) |
| `GET /api/travel-rules` | [travel times](travel.md#travel-times) |
| `PATCH /api/travel-rules` | [travel times](travel.md#travel-times) |
| Under `/api/trips` | [your trips](trips.md#on-screen) |
| `GET /api/windows` | [when things may happen](scheduling.md) |
| `POST /api/windows` | [when things may happen](scheduling.md) |
| `PUT /api/windows/{id}` | [when things may happen](scheduling.md) |
| `DELETE /api/windows/{id}` | [when things may happen](scheduling.md) |

## Accounts, calendars and places

| Route | Notes |
| --- | --- |
| `GET /api/calendar/ahead` | [the accounts' events](calendars.md#the-calendar-copy) |
| `GET /api/calendar/events` | [the accounts' events](calendars.md#the-calendar-copy) |
| `GET /api/connections` | [the connected accounts](calendars.md#connected-accounts) |
| `POST /api/connections` | [the connected accounts](calendars.md#connected-accounts) |
| `PATCH /api/connections/{id}` | [the connected accounts](calendars.md#connected-accounts) |
| `DELETE /api/connections/{id}` | [the connected accounts](calendars.md#connected-accounts) |
| `POST /api/connections/{id}/catch-up` | [the connected accounts](calendars.md#connected-accounts) |
| `POST /api/connections/{id}/client/fields` | [the connected accounts](calendars.md#connected-accounts) |
| `POST /api/connections/{id}/jess-calendar` | for [writing](calendars.md#writing-in-the-calendars) |
| `PUT /api/connections/{id}/mail` | [mail](mail.md#what-you-allow) |
| `PUT /api/connections/{id}/people` | [who you wrote to](people.md#those-you-wrote-to) |
| `POST /api/connections/{id}/sign-in` | [the connected accounts](calendars.md#connected-accounts) |
| `POST /api/connections/{id}/test` | [the connected accounts](calendars.md#connected-accounts) |
| `POST /api/connections/{id}/test-writes` | for [writing](calendars.md#writing-in-the-calendars) |
| Under `/api/mail/sorted` | [what came of each email](mail-sorting.md#api) |
| `GET /api/places` | [places](calendars.md#places) |
| `GET /api/places/contacts` | [places](calendars.md#places) |
| `GET /api/places/found` | [places](calendars.md#places) |
| `POST /api/places/maps-key/fields` | [places](calendars.md#places) |
| `GET /api/places/{id}/now` | [places](calendars.md#places) |
| `GET /oauth/google/callback` | beside `/api`: [the connected accounts](calendars.md#connected-accounts) |

## Chats, runs, models and costs

| Route | Notes |
| --- | --- |
| Under `/api/agent` | what those keys open: [the keys of your other agents](agent-keys.md) |
| Under `/api/agents` | [the keys of your other agents](agent-keys.md) |
| `GET /api/chats` | [the chats](chat.md#chats-and-turns) |
| `POST /api/chats` | [the chats](chat.md#chats-and-turns) |
| `GET /api/chats/{id}` | [the chats](chat.md#chats-and-turns) |
| `PATCH /api/chats/{id}` | [the chats](chat.md#chats-and-turns) |
| `DELETE /api/chats/{id}` | [the chats](chat.md#chats-and-turns) |
| `POST /api/chats/{id}/messages` | [the chats](chat.md#chats-and-turns) |
| `DELETE /api/chats/{id}/messages/{message_id}` | [the chats](chat.md#chats-and-turns) |
| `GET /api/costs` | [the models' costs](models.md#models-and-costs) |
| `GET /api/costs/breakdown` | [the models' costs](models.md#models-and-costs) |
| `GET /api/costs/limits` | [the models' costs](models.md#models-and-costs) |
| `PUT /api/costs/limits` | [the models' costs](models.md#models-and-costs) |
| `GET /api/models` | [the models](models.md#models-and-costs) |
| `GET /api/models/places` | [the models](models.md#models-and-costs) |
| `POST /api/models/places/{place}/fields` | [the models](models.md#models-and-costs) |
| `POST /api/models/places/{place}/test` | [the models](models.md#models-and-costs) |
| `POST /api/models/lists/{slot}` | [the models](models.md#models-and-costs) |
| `PUT /api/models/lists/{slot}` | [the models](models.md#models-and-costs) |
| `POST /api/models/lists/{slot}/remove` | [the models](models.md#models-and-costs) |
| `GET /api/models/roles` | [the models](models.md#models-and-costs) |
| `PATCH /api/models/roles` | [the models](models.md#models-and-costs) |
| `PUT /api/models/roles/{role}` | [the models](models.md#models-and-costs) |
| `GET /api/models/speech` | [the models](models.md#models-and-costs) |
| `GET /api/runs/{id}/events` | a run's stream: [the chats](chat.md#chats-and-turns) |
| `POST /api/runs/{id}/stop` | [Stop](runs.md) |
| Under `/mcp` | what those keys open: [the keys of your other agents](agent-keys.md) |

## What you add, and the script library

| Route | Notes |
| --- | --- |
| `GET /api/captures` | [what you add](captures.md) |
| `POST /api/captures` | [what you add](captures.md) |
| `GET /api/captures/{id}` | [what you add](captures.md) |
| `DELETE /api/captures/{id}` | [what you add](captures.md) |
| `POST /api/captures/{id}/accept` | [its review](captures.md#reviewing-one) |
| `POST /api/captures/{id}/file` | [what you add](captures.md) |
| `GET /api/captures/{id}/review` | [its review](captures.md#reviewing-one) |
| `POST /api/captures/{id}/skip` | [its review](captures.md#reviewing-one) |
| `PUT /api/captures/{id}/text` | [what you add](captures.md) |
| `PATCH /api/captures/{id}/things/{thing_id}` | [its review](captures.md#reviewing-one) |
| `POST /api/captures/{id}/try` | [what you add](captures.md) |
| `POST /api/captures/{id}/undo` | [its review](captures.md#reviewing-one) |
| Under `/api/imports` | [what you import](imports.md) |
| Under `/api/library/drafts` | [the script library](scripts.md#changes-that-wait) |
| `POST /api/library/services/take-back` | [taking back a service of scripts](scripts.md#services) |
| Under `/api/project-files` | [the files of a project](project-files.md#the-api) |
| `GET /api/sources` | [the files you add](sources.md#the-api) |
| `GET /api/sources/{id}` | [the files you add](sources.md#the-api) |
| `DELETE /api/sources/{id}` | [the files you add](sources.md#the-api) |
| `GET /api/sources/{id}/file` | [the files you add](sources.md#the-api) |
| `POST /api/sources/{id}/try` | [the files you add](sources.md#the-api) |

## Signing in, secrets and backups

| Route | Notes |
| --- | --- |
| `GET /api/backups` | [the backups](backups.md#local-backups) |
| `POST /api/backups/bucket/fields` | [the bucket](backups.md#the-copy-in-your-bucket) |
| `POST /api/backups/cleanup/{decision_id}/keep` | [the bucket](backups.md#the-copy-in-your-bucket) |
| `POST /api/backups/going-back` | [going back to a time](backups.md#going-back-to-a-time) |
| `POST /api/backups/going-back/{id}` | [going back to a time](backups.md#going-back-to-a-time) |
| `PUT /api/backups/heartbeat` | [the heartbeat](backups.md#the-outside-heartbeat) |
| `GET /api/devices` | [signing in](secrets.md#signing-in) |
| `DELETE /api/devices/{id}` | [signing in](secrets.md#signing-in) |
| `GET /api/passkeys` | [signing in](secrets.md#signing-in) |
| `POST /api/passkeys` | [signing in](secrets.md#signing-in) |
| `POST /api/passkeys/confirm/options` | [signing in](secrets.md#signing-in) |
| `POST /api/passkeys/options` | [signing in](secrets.md#signing-in) |
| `DELETE /api/passkeys/{id}` | [signing in](secrets.md#signing-in) |
| `GET /api/recovery-kit` | [the recovery kit](secrets.md#secrets) |
| `POST /api/recovery-kit/check` | [the recovery kit](secrets.md#secrets) |
| `GET /api/secrets` | [the secrets](secrets.md#secrets) |
| `POST /api/secrets/fields` | [the secrets](secrets.md#secrets) |
| `DELETE /api/secrets/{id}` | [the secrets](secrets.md#secrets) |
| `POST /api/secrets/{id}/fields` | [the secrets](secrets.md#secrets) |
| `POST /api/secrets/{id}/try` | [the secrets](secrets.md#secrets) |
| `POST /api/secure-fields/{token}` | [the secrets](secrets.md#secrets) |
| `GET /api/session` | [signing in](secrets.md#signing-in) |
| `PUT /api/session` | [signing in](secrets.md#signing-in) |
| `GET /api/setup` | public: [signing in](secrets.md#signing-in) |
| `POST /api/setup` | public: [signing in](secrets.md#signing-in) |
| `POST /api/setup/options` | public: [signing in](secrets.md#signing-in) |
| `POST /api/sign-in` | public: [signing in](secrets.md#signing-in) |
| `POST /api/sign-in/options` | public: [signing in](secrets.md#signing-in) |
| `POST /api/sign-out` | [signing in](secrets.md#signing-in) |
| `GET /api/vault` | [the secrets](secrets.md#secrets) |

## The admin API

For the [host updater](updater.md) (tech §1.10), in `jess/api/admin.py` and `jess/api/admin_updates.py`.

- It is a second app the API process serves on its own port (`admin.port`, 8081), never on the app's, and only with the
  updater's token (`admin.token_file`, the `updater_token` secret in the image); without one, it refuses every request.
- Those of updates, of going back, of the restore test and of the self-check act for the instance's one user, through
  the database function `jess_instance_user()`, the app account's only way to it without a session; before it exists,
  the mode is `auto` and the others answer 409.

| Route | Notes |
| --- | --- |
| `GET /admin/drain-status` | [update pause](../guides/jobs-and-wakes.md#update-pause) |
| `POST /admin/drain` | [update pause](../guides/jobs-and-wakes.md#update-pause) |
| `POST /admin/going-back/results` | what [going back](backups.md#going-back-to-a-time) did |
| `POST /admin/interrupt` | [update pause](../guides/jobs-and-wakes.md#update-pause) |
| `POST /admin/read-only` | [update pause](../guides/jobs-and-wakes.md#update-pause) |
| `POST /admin/restore-tests/results` | what the [restore test](backups.md#the-restore-test) did |
| `POST /admin/resume` | [update pause](../guides/jobs-and-wakes.md#update-pause) |
| `POST /admin/self-check/results` | what the [self-check](updater.md#the-self-checks-card) found |
| `GET /admin/updates/mode` | for [updates that ask first](updater.md#asking-first) |
| `POST /admin/updates/offers` | for [updates that ask first](updater.md#asking-first) |
| `GET /admin/updates/offers/{version}?image=…` | for [updates that ask first](updater.md#asking-first) |
| `POST /admin/updates/results` | for [updates that ask first](updater.md#asking-first) |
