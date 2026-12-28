# Notifications, as built

How a notification reaches a device (M11). The target: [tech §3.12](../spec/technical/03-time.md), D13, D155. Nothing decides yet what is sent, nor is anything on screen: only the sending is built.

## Who does what

- **`secrets`** ([jess_secrets/push/](../../jess_secrets/push/__init__.py)) holds the key that signs every notification, encrypts each for its device and posts it.
- **`jess`** knows the devices, what waits to reach them, and when to try again ([jess/commands/push/](../../jess/commands/push/__init__.py)).
- The contract is [shared/push_contract.py](../../shared/push_contract.py).

## The key

- A VAPID key (RFC 8292), made by `secrets` the first time a device asks for it, and kept in the vault: so it is in the backups, and opens with the master key of the recovery kit. A new master key keeps it.
- `jess` gets only its public half (`GET /push/key`). It isn't told that the vault holds it: it is not in the inventory, as there is nothing you could give again. No request can use, replace or delete it.
- Its contact address, which Web Push asks for, is the project's.
- Lost with the vault, or damaged, a new one is made. A device subscribed with the old one can't be reached any more: it is removed at the next notification, and `GET /api/push` tells the app to subscribe again.

## A device

| Route | Does |
| --- | --- |
| `GET /api/push` | the key to subscribe with, and whether this device gets notifications |
| `PUT /api/push/device` | adds the asking device, with what its browser's subscription says. `409 push_key_changed`, `422 not_a_push_service` |
| `DELETE /api/push/device` | takes it off |

- One subscription for each signed-in device (`push_subscriptions`, migration 0081), tied to its session: signing it out or removing its passkey deletes it, in the database. One unused for 90 days is signed out, so gets nothing.
- Going back to a time leaves the devices as they are now, as it does the sessions, and drops what was on its way to them then ([updater](updater.md#going-back-to-a-time)).
- Adding and removing are commands. They are in Activity but can't be undone, so no undo brings back a device that left.

## Sending one

`notify_device(session, device, notification, until)` queues it for one of `push_devices(session)`.

- **Where:** HTTPS, on the hosts of Chrome's, Firefox's, Safari's and Edge's push services alone, listed in the contract. The command checks it, and `secrets` again before each send. No redirect is followed.
- **What the push service sees:** the device, the size, and until when it matters. The text is encrypted for the device (RFC 8291).
- **What waits** is in `push_messages`, not in the job's arguments, which the queue keeps and logs. It is deleted once sent or given up, and with its device.

| The push service | Then |
| --- | --- |
| takes it | done |
| says that the device is gone (404, 410) | the device is removed, with an entry in Activity |
| doesn't answer, is busy or fails; or the vault doesn't answer | tried again after 30 s, 1 min, 5 min and 15 min, then a failure in Activity |
| refuses it, or redirects | a failure in Activity |

Past its `until`, it isn't sent, and Activity says so. Each message has an id, for a device to show it once if a try was made twice.

## Self-check and tests

- `jess doctor --security` has `push-key` and `push-credentials` ([stack](stack.md#jess-doctor---security)).
- [tests/fake_push.py](../../tests/fake_push.py) is a push service with its devices: it checks the signature, and decrypts what it gets. The end-to-end stack runs it as `fake-push`; no journey uses it yet.
- [tests/test_push.py](../../tests/test_push.py) is the whole, with the security tests; [tests/test_secrets_push.py](../../tests/test_secrets_push.py) the key in the vault, and the encryption against the standard's own example.
