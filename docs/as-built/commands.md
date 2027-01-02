# Items, commands and decision cards, as built

How to write a command or a card: [commands and decision cards](../guides/commands.md).

## Items

- **Presets** (task, project, goal, objective) only fill in default facets, and behaviour reads facets: finishing is
  refused while anything under the item is open, whatever its preset.
- **Rules that span rows** are kept by the database, checked when each command ends:
  - no item inside itself, and no loop of `blocks` links (both under a lock per user, so two requests can't build one
    together);
  - an item in its parent's space (a deferred key);
  - an open wait exactly while an item waits.
- **History:** the app account can't change an item's origin (`origin_kind`, `origin_ref`, `tainted`), nor update or
  delete a row of the update log, `item_events`, where the database writes every status change, an undo's included.
- **Nothing is deleted:** dropping marks the open items under the item with one `drop_id`, and bringing it back restores
  exactly those, waits included.

### What blocks an item

A link of kind `blocks` (D220, `jess/commands/items/links.py`): one item has to be done before another.

- **Which count:** those neither done nor dropped. A dropped or finished one stays as a link, and counts again once it
  is brought back.
- **What is in a blocked item** waits with it, but never for its neighbor: when a project waits for one of its own
  tasks, its other tasks don't.
- **On its page:** `GET /api/items/{id}` gives each link's other item with its state, its next planned time, when it was
  done and whom it waits on; and in `waits_above`, what the item waits for by what it is in.
- **Changed** by `POST /api/links` and `DELETE /api/links/{id}`, each with Undo.
- **Nothing waits for itself** (`jess/commands/items/circles.py`), through links or through what an item is in: it waits
  for what blocks what it is in, and ends after all that is in it. Refused, with the items' names:
  - `blocks_loop`: `chain` has each item that waits for the next, or is in it (`is_in_next`). A key of another agent's
    gets only those it can see;
  - `blocks_what_is_in_it`, when the one that would wait is in the other.
- **Checked** as a link is made, done and dropped items included, as they may be opened again; and as an item moves into
  a parent or out of one, for it and all that is in it, among what is open.
- **In chats and runs:** `items_read` reads them and `items_set_blockers` adds and removes them
  (`jess/tools/blockers.py`), found by name with `items_search`. `items_split` links the steps it adds. Another agent's
  key changes them with `after` ([agents' keys](agent-keys.md)); in a chat it started, `items_set_blockers` isn't given.
- **Followed by** [the plan](replanning.md#replanning), [the next step](next-step.md) and
  [Jess's own tasks](own-tasks.md#what-holds-it).
- **On screen:** [the item's page](web-plan.md#what-blocks-it).
- **Tests:** `tests/test_blockers.py`, `tests/test_circles.py`, `tests/test_items.py`,
  `tests/test_next_step.py`.

## The command layer

In `jess/commands/`. Every write goes through a command.

- Notes and comments go to the update log with a change set that has no changes, so Activity shows them and they are
  never undone.
- A database trigger records each value before and after in the command's change set and refuses a write outside a
  command; undo follows D53.
- `change_sets` and `changes` are append-only for `jess_app`.
- In a [run](runs.md) of a model or an agent, a command is refused once the run's fence token isn't current, or when it
  isn't one the run may use (403 `not_for_runs`).

### Spaces, settings and the instance

| Command | Notes |
| --- | --- |
| `spaces.create` | |
| `spaces.rename` | |
| `spaces.remove` | |
| `settings.change` | |
| `settings.report_device` | |
| `theme.keep` | |
| `decisions.raise` | |
| `decisions.raise_approval` | |
| `decisions.answer` | |
| `decisions.dismiss` | |
| `decisions.expire` | |
| `onboarding.skip` | |
| `onboarding.confirm` | |
| `onboarding.meet` | |
| `onboarding.finish` | |
| `onboarding.raise_news` | |
| `onboarding.choose_help` | |
| `updates.offer` | |
| `updates.install` | the update card's yes |
| `updates.skip` | the update card's no |
| `updates.pass_self_check` | actor system: [the self-check's card](updater.md#the-self-checks-card) closed |
| `backups.delete_old` | [the cleanup](backups.md#the-copy-in-your-bucket) of the bucket |
| `recovery_kit.close_card` | the current kit is saved |
| `agreement.save_soul` | |
| `agreement.save_working` | |
| `agreement.make_rule` | its card's yes |
| `models.pick` | |
| `models.set_role` | |
| `costs.set_limit` | |
| `costs.raise_limit` | its card's yes |
| `notifications.less` | [notifications](notifications.md) |
| `notifications.tell_again` | [notifications](notifications.md) |
| `push.*` | [notifications](notifications.md) |
| `agents.*` | [keys for your other agents](agent-keys.md) |

### Items and what you add

| Command | Notes |
| --- | --- |
| `items.create` | |
| `items.change` | |
| `items.save_body` | |
| `items.complete` | |
| `items.drop` | |
| `items.bring_back` | |
| `items.set_aside` | |
| `items.wait` | |
| `items.change_parent` | |
| `items.move_to_space` | |
| `items.move_space_contents` | |
| `items.link` | [what blocks an item](#what-blocks-an-item), and what serves a goal |
| `items.unlink` | |
| `items.set_people` | [who it is with](people.md) |
| `people.*` | [people and companies](people.md) |
| `items.split` | [a big task's steps](captures.md#splitting-a-big-task) |
| `items.work` | [work on a task](own-tasks.md#what-starts-it) |
| `items.took` | [the brief and the wrap](brief-and-wrap.md) |
| `items.note_area` | |
| `labels.create` | |
| `labels.add_to_item` | |
| `labels.remove_from_item` | |
| `labels.rename` | |
| `labels.merge` | |
| `labels.remove` | |
| `labels.suggest` | actor Jess: [a new label](captures.md#suggesting-a-label) |
| `labels.add_suggested` | its card's answer: [a new label](captures.md#suggesting-a-label) |
| `labels.decline` | its card's answer: [a new label](captures.md#suggesting-a-label) |
| `views.keep` | [the views you keep](views.md#the-views-you-keep) |
| `views.change` | [the views you keep](views.md#the-views-you-keep) |
| `views.move` | [the views you keep](views.md#the-views-you-keep) |
| `views.delete` | [the views you keep](views.md#the-views-you-keep) |
| `captures.add_line` | [what a capture became](captures.md#sorting) |
| `captures.sort` | actor Jess: [what a capture became](captures.md#sorting) |
| `captures.propose` | actor Jess: [what a capture became](captures.md#sorting) |
| `captures.answer` | [what a capture became](captures.md#sorting) |
| `captures.accept` | [what a capture became](captures.md#sorting) |
| `captures.skip` | [what a capture became](captures.md#sorting) |
| `captures.change_thing` | [what a capture became](captures.md#sorting) |
| `work.offer` | actor Jess: [work Jess offers](work-offers.md) |
| `work.catch_up` | actor Jess: [work Jess offers](work-offers.md) |
| `work.answer` | its card's answer: [work Jess offers](work-offers.md) |
| `objectives.choose` | |
| `objectives.keep` | |
| `objectives.add` | |
| `objectives.remove` | |
| `objectives.dismiss` | |
| `measures.set` | [how a goal is measured](goals.md) |
| `measures.remove` | [how a goal is measured](goals.md) |
| `measures.add_reading` | [how a goal is measured](goals.md) |
| `measures.choose` | its card's answer: [how a goal is measured](goals.md) |
| `measures.keep_read` | actor Jess, what a script read: [how a goal is measured](goals.md) |

### Time and the plan

| Command | Notes |
| --- | --- |
| `routines.turn_on` | |
| `routines.run_now` | |
| `routines.close_cards` | |
| `routines.run_missed` | [late wakes](time-engine.md#time-engine) |
| `routines.set_late_limit` | [late wakes](time-engine.md#time-engine) |
| `routines.skip_next` | [automations](time-engine.md#automations) |
| `routines.move_next` | [automations](time-engine.md#automations) |
| `routines.pause` | [automations](time-engine.md#automations) |
| `routines.resume` | [automations](time-engine.md#automations) |
| `routines.set_space` | [automations](time-engine.md#automations) |
| `conditions.pause` | [automations](time-engine.md#automations) |
| `conditions.resume` | [automations](time-engine.md#automations) |
| `spaces.pause` | [automations](time-engine.md#automations) |
| `spaces.resume` | [automations](time-engine.md#automations) |
| `series.set` | |
| `series.stop` | |
| `series.advance` | the engine's pass, actor system |
| `occurrences.move` | |
| `occurrences.skip` | |
| `occurrences.change` | |
| `reminders.add` | |
| `reminders.change` | |
| `reminders.remove` | |
| `reminders.deliver` | a reminder's card raised, actor Jess |
| `reminders.done` | its card's answer |
| `reminders.snooze` | its card's answer |
| `conditions.fire` | actor system |
| `conditions.move_deadline` | actor system |
| `routines.add` | [routines](routines.md) |
| `routines.change` | [routines](routines.md) |
| `routines.remove` | [routines](routines.md) |
| `routines.keep` | [routines](routines.md) |
| `routines.ship` | actor Jess: [routines](routines.md) |
| `routines.keep_shipped` | [the brief and the wrap](brief-and-wrap.md) |
| `send_list.leave` | [the brief and the wrap](brief-and-wrap.md) |
| `send_list.set_time` | [the brief and the wrap](brief-and-wrap.md) |
| `reviews.*` | [the weekly review](weekly-review.md), [the goals review](goals-review.md) |
| `scheduling.start` | actor system |
| `windows.add` | |
| `windows.change` | |
| `windows.remove` | |
| `opening_hours.set` | |
| `opening_hours.remove` | |
| `rules.add` | |
| `rules.change` | |
| `rules.remove` | |
| `rules.keep_own_words` | your yes to [one in your own words](scheduling.md#rules-in-your-own-words) |
| `rules.follow_mended` | actor Jess |
| `items.set_hours` | |
| `travel.change_rules` | |
| `travel.write` | actor Jess |
| `travel.change_mode` | |
| `travel.follow_google` | what you changed in Google, actor you |
| `plan.write` | actor Jess |
| `plan.next_week` | [cards about the plan](replanning.md#between-replans) |
| `plan.answer` | [cards about the plan](replanning.md#between-replans) |
| `plan.way_out` | [cards about the plan](replanning.md#between-replans) |
| `plan.close_cards` | [cards about the plan](replanning.md#between-replans) |
| `blocks.move` | |
| `blocks.unpin` | |
| `blocks.follow_google` | what you changed in Google, actor you |
| `day.add` | |
| `trips.add` | [trips](trips.md) |
| `trips.change` | [trips](trips.md) |
| `trips.remove` | [trips](trips.md) |
| `trips.follow` | actor Jess: [trips](trips.md) |
| `trips.hold` | actor Jess: [trips](trips.md) |
| `trips.close_cards` | actor Jess: [trips](trips.md) |
| `trips.answer` | its card's answer: [trips](trips.md) |
| `trips.answer_waits` | its card's answer: [trips](trips.md) |
| `trips.set_wait` | a tick on the trip's page: [trips](trips.md#on-screen) |
| `trips.follow_device` | its card's answer: [trips](trips.md) |
| `time_off.record` | [time off a run added](effects.md#time-off) |
| `time_off.follow` | actor Jess: [time off](time-off.md) |
| `time_off.close_found` | actor Jess: [time off](time-off.md) |
| `time_off.answer` | its card's answer: [time off](time-off.md) |
| `time_off.keep_rules` | its card's yes: [time off](time-off.md#what-is-still-fine) |
| `holidays.*` | [public holidays](time-off.md#public-holidays) |

### Accounts, effects, runs and skills

| Command | Notes |
| --- | --- |
| `connections.add` | |
| `connections.save_app` | |
| `connections.change_account` | |
| `connections.choose_mail` | |
| `connections.look_back` | |
| `connections.save_sign_in` | |
| `connections.save_calendars` | actor Jess |
| `connections.record_problem` | actor Jess |
| `connections.remove` | |
| `connections.close_cards` | |
| `calendars.keep_jess_calendar` | |
| `calendars.move_jess_calendar` | |
| `calendars.link_blocks` | |
| `items.set_place` | |
| `trust.set_rule` | [effects](effects.md) |
| `trust.remove_rule` | [effects](effects.md) |
| `effects.request` | actor Jess: [effects](effects.md) |
| `effects.start` | actor Jess: [effects](effects.md) |
| `effects.end` | actor Jess: [effects](effects.md) |
| `effects.ask_again` | actor Jess: [effects](effects.md) |
| `effects.approve` | its card's answer: [effects](effects.md) |
| `effects.decline` | its card's answer: [effects](effects.md) |
| `effects.settle` | its card's answer: [effects](effects.md) |
| `effects.show_as_it_is` | its card's answer: [effects](effects.md) |
| `own_events.record` | what an effect did to [your own events](effects.md#your-own-events), actor Jess |
| `own_events.record_told` | what an effect did to [your own events](effects.md#your-own-events), actor Jess |
| `injection.answer` | the answer to a [prompt injection warning](outside-words.md) |
| `injection.warn_of_stranger` | actor Jess: a [warning](outside-words.md) of a stranger's email |
| `injection.carry_over` | actor Jess: a [warning](outside-words.md) of a stranger's email |
| `injection.answer_strangers` | the answer to the [warnings](outside-words.md) of strangers' emails |
| `mail.propose` | actor Jess: [the sorting of new mail](mail-sorting.md) |
| `mail.correct` | [the sorting of new mail](mail-sorting.md) |
| `mail.read_anyway` | [the sorting of new mail](mail-sorting.md) |
| `auto_reply.record` | actor Jess: [the automatic reply](effects.md#the-automatic-reply) an effect set |
| `auto_reply.close_cards` | actor Jess: [questions about it](effects.md#the-automatic-reply) that no longer fit |
| `mail.record_move` | actor Jess: the emails an effect [archived or labelled](effects.md#archiving-and-labelling-emails) |
| `mail.close_cards` | actor Jess: the cards of a [draft](mail-replies.md#in-your-mailbox) settled in the mailbox |
| `mail.end_wait` | actor Jess: [what an answer ends](mail-follow-ups.md#what-ends-by-itself) |
| `mail.close_answered` | actor Jess: [what an answer ends](mail-follow-ups.md#what-ends-by-itself) |
| `proposals.change_settings` | your yes to a [change a run proposed](runs.md) |
| `proposals.change_rule` | your yes to a [change a run proposed](runs.md) |
| `proposals.change_routine` | your yes to a [change a run proposed](runs.md) |
| `proposals.set_person_hours` | your yes to a [change a run proposed](runs.md) |
| `proposals.change_fact` | your yes to a [change a run proposed](runs.md) |
| `proposals.change_trip` | your yes to a change a run proposed: [trips](trips.md) |
| `runs.use_answer` | a run goes on with [your answer](chat.md#questions), actor system |
| `code.take_back_host` | [the script library](scripts.md) |
| `library.keep` | [the script library](scripts.md) |
| `library.mend` | [the fix of one that broke](learning.md#a-script-that-breaks) |
| `library.keep_draft` | [the script library](scripts.md) |
| `library.use_draft` | [the script library](scripts.md) |
| `library.drop_draft` | [the script library](scripts.md) |
| `library.edit` | [the script library](scripts.md) |
| `library.pin` | [the script library](scripts.md) |
| `library.lock` | [the script library](scripts.md) |
| `library.limit` | [the script library](scripts.md) |
| `skills.write` | [skills](skills.md) |
| `skills.merge` | [skills](skills.md) |
| `skills.use_draft` | [skills](skills.md) |
| `skills.edit` | [skills](skills.md) |
| `skills.go_back` | [skills](skills.md) |
| `skills.pin` | [skills](skills.md) |
| `skills.lock` | [skills](skills.md) |
| `skills.limit` | [skills](skills.md) |
| `skills.bring_back` | [skills](skills.md) |
| `skills.take_back_fixes` | [skills](skills.md) |

## Decision cards

In `jess/commands/decisions/`.

- **Templates:** four (choose, approve, confirm, fill in), each with its own payload and answer schema in the OpenAPI
  document; a payload holds plain text and Markdown without HTML, and an unknown field is refused.
- **Kinds:** code registers each kind of card (`register_kind`) with its template and the command each answer runs; a
  kind nothing registered is refused, when raised and when answered.
- **Approvals:** one is raised with `approval(kind, action, ...)`: its kind writes the card from the action, and a yes
  runs exactly that action.
- **Answers:** an answer locks the card and names its version: a card that changed, expired or was closed refuses it
  with 409 `stale_decision`, its `reason` and the `current` card. The answer and what it runs are one change set, so
  Undo reopens the card with its effect undone, under D53.
- **Answers that write in a calendar** (a kind's `carry_out`) are refused with 409 `calendar_unread` or
  `calendar_write_failed`; one that came too late may succeed with no change set, its card still open with new words.
- **Expiry:** a card past its expiry reads as expired at once, and an approval or confirmation as a no; the job
  `decisions.expire`, queued for its expiry, then marks it.
- **One open card for a matter** (`matter_key`): raising it again with the same `material` changes nothing, with another
  it updates the open card as a new version, or raises a new one once the last was closed.
- **The update card:** the kind `updates.install` (`jess/commands/updates/`), whose yes is for one offer, a version and
  its image, and whose expiry answers nothing.
- **A run's:** a card of a [run's question](chat.md#questions) lets the run go on. An [effect](effects.md)'s card is
  raised by its own code alone, after its decision; dismissing it is a no.
- An open card that can't wait [reaches your devices](notifications.md).

## The time engine's cards in the Inbox

- **Beside a card** (`jess/commands/decisions/beside.py`, `inbox.py`): `GET /api/decisions` gives each card the data its
  kind keeps elsewhere, `beside`, typed by its `kind` and never text: the app writes the words, and the device keeps it
  with the Inbox, so it reads offline. A kind gives it with `DecisionKind.beside`, [below](#what-sits-beside-each-card).
- **An answer's line:** `DecisionKind.said` gives the line an answer shows, with Undo, in place of its command's
  summary, also for an answer that runs no command (Stop reminding me, Skip them).

### What sits beside each card

| `kind` | Cards | What it gives |
| --- | --- | --- |
| `reminder` | `reminders.due` | the task's project (the nearest up its parents; none: on its own), its estimate, when the reminder was set, the time it was for, and `late_until` when it came late |
| `missed` | `runs.missed` | each thing missed with the time it was for, and the times of the reminder cards raised late within 10 minutes of the card, which came when Jess was back |
| `failure` | `runs.failed` | since when the failure of its signature goes on, how many tries, the last one and its output, when the routine last worked, and the next try; none once it ended |
| `failure` | `backups.restore_test` (the [restore test's](backups.md#the-restore-test)) | the same, counted since the last test that passed, with no next try: the server's timer makes it, and the app says "On the 1st of the month" |
| `cleanup` | `backups.delete_old` | the size of the backups in the bucket and the limit, the size at which a no is asked about again, by how much they grow in a week, and how many months it keeps |
| `connection` | `connections.ended`, and `secrets.expiring` for an account's sign-in | [the account](calendars.md#connected-accounts), its problem and since when, when its sign-in ends, its last read and the other accounts still read |
| `rule` | `agreement.rule` | the scheduling rule [a strict line of yours](agreement.md) would be, what it applies to, and the one it takes the place of |
| `injection` | `injection.warning` | [the text that seems to give orders](outside-words.md), where it was found, and your answer |
| `effect` | `effects.approve` | [what an effect's cards need](effects.md) |
| `uncertain` | `effects.uncertain` | [what an effect's cards need](effects.md) |
| `model` | `models.better` and `models.ending` | [your model and the one suggested](models.md#models-and-costs), each with its score, its prices and last month's cost where they are known, the pick they are for, and when yours ends |
| `time_off_rules` | `time_off.rules` | the spaces that are off, the first and the last day, and [three days](time-off.md#what-is-still-fine), each with its events, what is planned, and the hours that are off and open |
| `trip` | `trips.found` | [the trip](trips.md#on-screen) as it would be: its place, times and time zone with home's, its events, the days you travel, where you stay, and the project you have for it, if any |
| `trip_waits` | `trips.waits` | the trip's id, and each task that still waits for home, with its project or its space |
| `device_zone` | `trips.device` | the device's time zone and home's |
| `home_route` | `home_route.suggest` | nothing more, as what [browsing from home](home-route.md#the-card) changes is the same for everyone |
| `found_connection` | `mcp.found` | the id of [what was found to connect](services.md#finding-one), and of the chat it was found in |
