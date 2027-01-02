# Notifications, as built

What may interrupt you, when, and why (features §22), and how it reaches a device (M11). The target:
[tech §3.12](../spec/technical/03-time.md), D13, D154, D155, D157, D161, D162. What shows them, and Settings,
Notifications: [the front end](web-today.md#notifications).

## What notifies

No code asks for a notification. Each comes from what is already there (`jess/commands/notifications/candidates.py`), as
a row of `notifications` with its kind, state, reason and devices:

| Kind | From |
| --- | --- |
| `decision` | an open card with a time to decide by |
| `failure` | a card of something you depend on: a routine that keeps failing (the copy to your bucket is one) or can't run as something it needs is missing, an account or calendar that can't be read, a [connected server](services.md#health) whose sign-in or key ended, [a page or an app](watching.md#what-is-never-news) that Jess watches and can't tell from any more, the restore test, the [self-check](updater.md), or [a script Jess couldn't mend](learning.md#a-script-that-breaks) |
| `asked` | a reminder's card, at a time or on a condition |
| `check_in` | a [routine](routines.md) that has something to show; the brief and the wrap [say what they found](brief-and-wrap.md#what-they-say) |
| `together` | the start of [a task you do together](own-tasks.md#a-task-you-do-together). It has no card: it opens the task's chat |

- The kinds are an enum, and the database refuses another. An import contract keeps the sending to this code, and no run
  can call its commands.
- **A time to decide by, or why not:** each kind of card has one, or says why it has none (`undated`); a card with
  neither is refused. One without a time never notifies.
- **Once:** a card is a candidate again only when its matter's state (`material`) changed. A failure is one per
  incident: neither a retry nor the daily reminder is another.
- **Settled meanwhile:** a card answered, dismissed or expired while it was held sends nothing. Reopened by Undo, it is
  a candidate again, from then on: a check-in while it was closed didn't have it. A pass locks the cards before their
  notifications, as an answer does, so an answer on its way is waited for. A task you do together is settled once it is
  closed, no longer done together, moved, taken out of the plan, or past its end (`settling.py`).

## The gate

`judge` (`gate.py`) is pure, and goes in this order. The job `notifications.look` passes what waits through it, a minute
after it came (a reminder, a check-in or a task you do together at once), at each time something is held until, and when
what decides changes, such as your windows or settings.

1. **Off, or "Less of this":** refused. It stays in the Inbox; a task you do together has its chat in Chats, here and
   wherever else it is refused.
2. **[Time off](time-off.md#what-waits-while-you-are-off):** held until you are back, when every space it is about is
   off, or everything is for one about no space. Failures and reminders come through, or what your confirmed rules say.
3. **Quiet hours** (`quiet.py`): outside all your windows, in the zone you are in. Held until they end. A reminder and a
   check-in come through. Without any window, no time is quiet.
4. **Your daily limit**, if you set one: over it, refused. It counts what went out since midnight, in the app too, a
   group as one, but not reminders and check-ins. The last one says how many wait in the Inbox and the first time to
   decide by.
5. **The next check-in,** for a decision only: held while the check-in comes before its time to decide by, and refused
   as told once a check-in that had something to show began after it was raised or reopened. If none comes before, it
   goes out now.

All that passes together is one notification, with what is due within 5 minutes. One of a single card opens it, one of a
task you do together opens its chat, any other opens the Inbox. When no device is in front or takes notifications, it is
refused (`no_device`) and waits in the Inbox.

## "Less of this"

`POST /api/notifications/less`, with the ids of the notifications one message told you of (20 at most), decisions,
failures or tasks you do together: each one's kind of card, its routine or connection, or all the tasks you do together,
waits for your next check-in from then on. It is one command with undo, and answers in words what they now wait for.
`GET /api/notifications/less` lists them and `DELETE /api/notifications/less/{id}` ends one. On a reminder or a
check-in: `409 less_not_offered`. What is sent carries in `less` the ids that offer it, so the device can say it.

## Why it came

`GET /api/notifications` lists each one, sent or not, with `why` in words; `?decision_id=` gives those of one card. In
Activity, the entry of a notification has it in `notified`, with the devices.

## Settings

- In `GET`/`PATCH /api/settings`: `notify_decisions`, `notify_failures`, `notify_asked`, `notify_check_ins` and
  `notify_together` (all on), and `notify_limit` (none). In a chat, Jess reads them and proposes a change on a card, as
  any other setting.
- **Quiet hours** aren't a setting: `GET /api/notifications/quiet` gives those of the week from now, as your windows
  leave them.
- **Hidden details,** for each device: `PUT /api/push/devices/{id}/details`. What is sent then has the assistant's name
  as its title and "Something needs you." as its text, before it is encrypted; the last one your daily limit allows also
  says how many wait and by when.

## In the app instead

- The app says every 30 seconds that it is open and focused (`PUT /api/push/in-front`), which holds for 75 seconds, and
  says when it no longer is. A closing browser may not say it, so the end of the device's last live stream says it too.
  The API counts the streams in its memory (`LiveStream`, `jess/api/events.py`), which holds because one process serves
  it.
- While a device is in front, a notification goes to its [live stream](backend.md#live-updates) as `notice`
  (`app_notices`), and no device is pushed.

## Who does what

- **`secrets`** ([jess_secrets/push/](../../jess_secrets/push/__init__.py)) holds the key that signs every notification,
  encrypts each for its device and posts it.
- **`jess`** knows the devices, what waits to reach them, and when to try again
  ([jess/commands/push/](../../jess/commands/push/__init__.py)).
- The contract is [shared/push_contract.py](../../shared/push_contract.py).

## The key

- A VAPID key (RFC 8292), made by `secrets` the first time a device asks for it, and kept in the vault: so it is in the
  backups, and opens with the master key of the recovery kit. A new master key keeps it.
- `jess` gets only its public half (`GET /push/key`). It isn't told that the vault holds it: it is not in the inventory,
  as there is nothing you could give again. No request can use, replace or delete it.
- Its contact address, which Web Push asks for, is the project's.
- Lost with the vault, or damaged, a new one is made. A device subscribed with the old one can't be reached any more: it
  is removed at the next notification, and `GET /api/push` tells the app to subscribe again. The app does so by itself
  when it opens or comes back into view, but only while Jess still has the device: turned off from another one, or
  removed already, it stays off until you turn it on there.

## A device

| Route | Does |
| --- | --- |
| `GET /api/push` | the key to subscribe with, and whether this device gets notifications |
| `PUT /api/push/device` | adds the asking device, with what its browser's subscription says. `409 push_key_changed`, `422 not_a_push_service` |
| `GET /api/push/devices` | each signed-in device: whether it gets notifications, and whether it hides their details |
| `DELETE /api/push/devices/{id}` | takes one off, this one or another |
| `PUT /api/push/devices/{id}/details` | hides the details on one, or shows them |

- One subscription for each signed-in device (`push_subscriptions`, migration 0081), tied to its session: signing it out
  or removing its passkey deletes it, in the database. One unused for 90 days is signed out, so gets nothing.
- Going back to a time leaves the devices as they are now, as it does the sessions, and drops what was on its way to
  them then ([updater](updater.md#going-back-to-a-time)).
- Adding and removing are commands. They are in Activity but can't be undone, so no undo brings back a device that left.

## Sending one

`notify_device(session, device, notification, until)` queues it for one of `push_devices(session)`.

- **Where:** HTTPS, on the hosts of Chrome's, Firefox's, Safari's and Edge's push services alone, listed in the
  contract. The command checks it, and `secrets` again before each send. No redirect is followed.
- **What the push service sees:** the device, the size, and until when it matters. The text is encrypted for the device
  (RFC 8291).
- **What waits** is in `push_messages`, not in the job's arguments, which the queue keeps and logs. It is deleted once
  sent or given up, and with its device.

| The push service | Then |
| --- | --- |
| takes it | done |
| says that the device is gone (404, 410) | the device is removed, with an entry in Activity |
| doesn't answer, is busy or fails; or the vault doesn't answer | tried again after 30 s, 1 min, 5 min and 15 min, then a failure in Activity |
| refuses it, or redirects | a failure in Activity |

Past its `until`, it isn't sent, and Activity says so. Each message has an id, for a device to show it once if a try was
made twice.

## Self-check and tests

- `jess doctor --security` has `push-key` and `push-credentials` ([stack](self-check.md#jess-doctor---security)).
- [tests/fake_push.py](../../tests/fake_push.py) is a push service with its devices: it checks the signature, and
  decrypts what it gets. The end-to-end stack runs it as `fake-push`, for the journey of a reminder
  ([web/e2e/notification.spec.ts](../../web/e2e/notification.spec.ts)).
- [tests/test_notification_gate.py](../../tests/test_notification_gate.py) is the gate and the quiet hours, on a
  midnight, a clock change and days without windows; [tests/test_notifications.py](../../tests/test_notifications.py)
  goes from a card to the phone, with the security test of hidden details;
  [tests/test_run_invariants.py](../../tests/test_run_invariants.py) what no run can do.
- [tests/test_push.py](../../tests/test_push.py) is the sending, with the security tests;
  [tests/test_secrets_push.py](../../tests/test_secrets_push.py) the key in the vault, and the encryption against the
  standard's own example.
