# Tables, as built

The tables of Jess's database, by area. How to add one: [the database](../guides/database.md). The accounts and the
row-level security they are under: [the backend](backend.md).

- procrastinate's own tables (version 3.12) are beside these.
- `worker_ticks`, `update_pause` and `engine_rests` are the instance's. All others are the user's.
- `change_sets` and `changes` are append-only for `jess_app`.
- The list is not complete: every table is in `jess/db/`, and for a feature with a page of its own, see
  [that page](README.md) too, as for [mail](mail.md).

## The instance and the user

| Table | Notes |
| --- | --- |
| `worker_ticks` | the worker's tick, read by `/ready` |
| `update_pause` | one row: the update pause |
| `engine_rests` | [the search engines left alone](web-research.md#searching) |
| `users` | one per instance |
| `spaces` | |
| `settings` | one row, written by the first change: [what it holds](#what-settings-holds) |
| `shortcuts` | |
| `idempotency_keys` | |
| `change_sets` | |
| `changes` | |
| `events` | [the log of the live updates](backend.md#live-updates) |
| `decisions` | |
| `onboarding` | one row, when you first finished |
| `onboarding_marks` | each step or feature you skipped, confirmed or met |
| `update_offers` | each verified version the updater offered, by image, with its notes and its answer |
| `update_results` | what each update did, once per result, append-only for `jess_app` |

## Signing in, secrets, accounts and backups

| Table | Notes |
| --- | --- |
| `passkeys` | |
| `sessions` | |
| `setup_codes` | one row; for signing in |
| `passkey_challenges` | for signing in |
| `secrets` | [secrets](secrets.md#secrets) |
| `secret_uses` | [secrets](secrets.md#secrets) |
| `connections` | [connected accounts](calendars.md#connected-accounts) |
| `calendars` | [connected accounts](calendars.md#connected-accounts) |
| `connection_reads` | [connected accounts](calendars.md#connected-accounts) |
| `calendar_events` | [the calendar copy](calendars.md#the-calendar-copy) |
| `calendar_syncs` | [the calendar copy](calendars.md#the-calendar-copy) |
| `jess_calendars` | [writing in the calendars](calendars.md#writing-in-the-calendars) |
| `calendar_writes` | [writing in the calendars](calendars.md#writing-in-the-calendars) |
| `event_changes` | [your own events](effects.md#your-own-events) |
| `places` | [places](calendars.md#places) |
| `backup_cleanups` | [the cleanup](backups.md#the-copy-in-your-bucket) of the bucket |
| `go_backs` | [going back to a time](backups.md#going-back-to-a-time) |
| `restore_tests` | [the restore test](backups.md#the-restore-test) |
| `found_connections` | [what was found to connect](services.md#finding-one) |
| `agent_keys` | [keys for your other agents](agent-keys.md) |
| `agent_tokens` | [keys for your other agents](agent-keys.md) |
| `agent_notes` | [keys for your other agents](agent-keys.md) |

## Items

| Table | Notes |
| --- | --- |
| `items` | every facet of tech §2.2 as a typed column |
| `item_links` | |
| `waiting_on` | |
| `labels` | |
| `item_labels` | |
| `item_events` | |
| `kept_views` | [the views you keep](views.md#the-views-you-keep) |
| `body_revisions` | |
| `proposal_answers` | [what Jess learns](captures.md#usual-lengths) |
| `item_areas` | [what Jess learns](captures.md#usual-lengths) |
| `captures` | [captures](captures.md) |
| `capture_things` | [captures](captures.md) |
| `sources` | [files and threads of emails](sources.md) |
| `source_segments` | [files and threads of emails](sources.md) |
| `source_reviews` | [files and threads of emails](sources.md) |
| `source_links` | [files and threads of emails](sources.md) |
| `project_files` | [the files of a project](project-files.md) |
| `file_places` | [the files of a project](project-files.md#places) |
| `drive_folders` | [the files of a project](project-files.md#in-drive) |
| `drive_versions` | [the files of a project](project-files.md#in-drive) |
| `imports` | [imports](imports.md) |
| `import_apps` | [imports](imports.md) |
| `import_files` | [imports](imports.md) |
| `import_pieces` | [imports](imports.md) |
| `measures` | [goals](goals.md) |
| `measure_readings` | [goals](goals.md) |
| `measure_looks` | [goals](goals.md) |
| `measure_proposals` | [goals](goals.md) |
| `week_objectives` | [weekly objectives](weekly-objectives.md) |
| `slow_burn` | [what you never get to](slow-burn.md) |

## Time and the plan

| Table | Notes |
| --- | --- |
| `routines` | [time engine](time-engine.md#time-engine) |
| `wakes` | [time engine](time-engine.md#time-engine) |
| `runs` | [time engine](time-engine.md#time-engine) |
| `series` | [repeating series](time-engine.md#repeating-series) |
| `occurrences` | [repeating series](time-engine.md#repeating-series) |
| `conditions` | [reminders and conditions](time-engine.md#reminders-and-conditions) |
| `condition_states` | [reminders and conditions](time-engine.md#reminders-and-conditions) |
| `reminders` | [reminders and conditions](time-engine.md#reminders-and-conditions) |
| `made_routines` | [routines](routines.md) |
| `routine_parts` | [routines](routines.md) |
| `routine_runs` | [routines](routines.md) |
| `routine_run_parts` | [routines](routines.md) |
| `routine_watches` | [routines](routines.md) |
| `routine_events` | [routines](routines.md) |
| `send_list_left` | [the send list](brief-and-wrap.md#the-send-list) |
| `reviews` | [the weekly review](weekly-review.md) and [the goals review](goals-review.md) |
| `review_goals` | [the weekly review](weekly-review.md) and [the goals review](goals-review.md) |
| `review_questions` | [the weekly review](weekly-review.md) and [the goals review](goals-review.md) |
| `review_left_out` | [the weekly review](weekly-review.md) and [the goals review](goals-review.md) |
| `review_times` | [the weekly review](weekly-review.md) and [the goals review](goals-review.md) |
| `windows` | [windows and scheduling rules](scheduling.md) |
| `opening_hours` | [windows and scheduling rules](scheduling.md) |
| `time_ranges` | [windows and scheduling rules](scheduling.md) |
| `rules` | [windows and scheduling rules](scheduling.md) |
| `rule_windows` | [windows and scheduling rules](scheduling.md) |
| `rule_answers` | [windows and scheduling rules](scheduling.md) |
| `blocks` | [the plan](replanning.md#replanning) |
| `plan_runs` | [the plan](replanning.md#replanning); append and update only |
| `plan_exceptions` | [the plan](replanning.md#replanning) |
| `avoided_times` | [the plan](replanning.md#replanning) |
| `kept_days` | [days kept to your limit](scheduling.md#days-longer-than-your-limit) |
| `new_tasks` | [between replans](replanning.md#between-replans) |
| `seen_conflicts` | [between replans](replanning.md#between-replans) |
| `passed_times` | [between replans](replanning.md#between-replans) |
| `block_changes` | [what is learned](scheduling.md#what-is-learned) |
| `finished_tasks` | [what is learned](scheduling.md#what-is-learned) |
| `day_times` | [what is learned](scheduling.md#what-is-learned) |
| `learned_ratios` | [what is learned](scheduling.md#what-is-learned) |
| `learned_capacities` | [what is learned](scheduling.md#what-is-learned) |
| `time_off` | [time off](time-off.md) |
| `time_off_looks` | [time off](time-off.md) |
| `time_off_yeses` | [time off](time-off.md#what-may-ask) |
| `time_off_offers` | [time off](time-off.md#what-is-still-fine) |
| `time_off_asks` | [time off](time-off.md#what-may-ask) |
| `holiday_calendars` | [public holidays](time-off.md#public-holidays) |
| `holidays_left_out` | [public holidays](time-off.md#public-holidays) |
| `holidays_worked` | [public holidays](time-off.md#public-holidays) |
| `trips` | [trips](trips.md) |
| `trip_events` | [trips](trips.md) |
| `trip_looks` | [trips](trips.md) |
| `trip_items` | [trips](trips.md) |
| `trip_asks` | [trips](trips.md) |

## Runs, models and effects

| Table | Notes |
| --- | --- |
| `run_events` | [runs of models and agents](runs.md) |
| `tool_calls` | [runs of models and agents](runs.md) |
| `run_sources` | [runs of models and agents](runs.md) |
| `run_reached` | [what runs reached from the sandbox](egress.md#what-was-reached) |
| `workspaces` | [code and files](workspaces.md) |
| `workspace_rooms` | [code and files](workspaces.md) |
| `code_hosts` | [code and files](workspaces.md) |
| `kept_files` | [code and files](workspaces.md) |
| `chats` | [chat](chat.md#chats-and-turns) |
| `messages` | [chat](chat.md#chats-and-turns) |
| `chat_items` | [chat](chat.md#chats-and-turns) |
| `chat_cards` | [chat](chat.md#chats-and-turns) |
| `model_prices` | [models and costs](models.md#models-and-costs) |
| `model_choices` | [models and costs](models.md#models-and-costs) |
| `model_rests` | [what rests](models.md#models-and-costs) |
| `cost_entries` | [models and costs](models.md#models-and-costs) |
| `allowances` | [models and costs](models.md#models-and-costs) |
| `trust_rules` | [effects](effects.md) |
| `approval_grants` | [effects](effects.md) |
| `declines` | [effects](effects.md) |
| `effects` | [effects](effects.md) |
| `auto_replies` | [the automatic reply](effects.md#the-automatic-reply) |
| `auto_reply_ties` | [the automatic reply](effects.md#the-automatic-reply) |
| `notifications` | [notifications](notifications.md) |
| `less_of_this` | [notifications](notifications.md) |
| `app_notices` | [notifications](notifications.md) |
| `push_subscriptions` | [notifications](notifications.md) |
| `push_messages` | [notifications](notifications.md) |
| `item_work` | [Jess's own tasks](own-tasks.md) |
| `task_research` | [research before a task](task-research.md) |
| `work_kinds` | [work Jess offers](work-offers.md) |
| `work_offers` | [work Jess offers](work-offers.md) |
| `work_looks` | [work Jess offers](work-offers.md) |

## What Jess knows and knows how to do

| Table | Notes |
| --- | --- |
| `people` | [people and companies](people.md) |
| `organisations` | [people and companies](people.md) |
| `contact_addresses` | [people and companies](people.md) |
| `item_people` | [people and companies](people.md) |
| `contacts_made` | [people and companies](people.md) |
| `people_lookbacks` | [people and companies](people.md) |
| `keep_in_touch` | [people and companies](people.md) |
| `agreement_docs` | [how to work with you, and the soul file](agreement.md) |
| `agreement_revisions` | [how to work with you, and the soul file](agreement.md) |
| `brain_pages` | [the brain](brain.md) |
| `fact_sources` | [the brain](brain.md) |
| `fact_conflicts` | [the brain](brain.md) |
| `tidied_pages` | [the brain](brain.md) |
| `library_files` | [the script library](scripts.md) |
| `library_checks` | [the script library](scripts.md) |
| `library_reads` | [the script library](scripts.md) |
| `library_drafts` | [the script library](scripts.md) |
| `library_draft_files` | [the script library](scripts.md) |
| `library_changes` | [the script library](scripts.md) |
| `script_repairs` | [a script that broke](learning.md#a-script-that-breaks) |
| `library_looks` | [the upkeep](upkeep.md) |
| `skills` | [skills](skills.md) |
| `skill_checks` | [skills](skills.md) |
| `skill_uses` | [skills](skills.md) |

## What `settings` holds

- your name
- home place
- home time zone
- the locale and time zone the app last reported
- region override
- theme on or off
- update mode
- keys shown on buttons
- how many weeks a replan plans
- how much of [what you never get to](slow-burn.md) is brought up
- [what may notify you](notifications.md#settings)
- [what searches the web](web-research.md#searching)
- how often [scripts and skills are kept in order](upkeep.md#when)
- whether Jess [looks back on its work](learning.md#looking-back)
