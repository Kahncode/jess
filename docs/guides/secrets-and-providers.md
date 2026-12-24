# Secrets and providers

How code uses a secret, and how it reads and writes your accounts. Part of the [backend conventions](backend.md).

## Secrets

The `secrets` container is `jess_secrets/`; how its vault, key and service work: [as built](../as-built/backend.md#secrets). Its settings are its own (`jess_secrets/settings.py`, `jess_secrets/config/`): run it with `CONFIG_YAML_PATH` naming one of those files.

- No route answers with a value, and no log line or error holds one: `tests/test_secrets_api.py` and `tests/test_secret_inventory.py` check it. `jess` calls `secrets` through `jess/commands/secrets/client.py` only, with the types of the contracts in `shared/`; what each refusal becomes is in `refusals.py` beside it.
- A value reaches `secrets` only through a secure field. Its route, `POST /api/secure-fields/{token}`, is `@relayed` (`jess/api/guard.py`): the guard doesn't read its body, and it takes no idempotency key, because its path works once. Never mark another route with it, and never read that body in `jess`.
- A change to a secret is recorded from its event (`jess/commands/secrets/recording.py`), never where the request is made: a new kind of event is added to the contract, to the vault's events and there.
- A request of `jess` with a secret goes through `POST /forward`. Only it, the backup bucket's code (`jess_secrets/bucket.py`), the heartbeat's (`jess_secrets/heartbeat.py`) and the Google sign-ins' (`jess_secrets/google/`) decrypt one to use it (`Vault.use`); `Vault.bucket` is for the `fetch` one-shot, never a route. The bucket is reached only through `S3` in `jess_secrets/s3.py`, with calls every S3 provider has (D65): never name a provider or add its client there. Only `Cleaner` (`jess_secrets/cleanup.py`) deletes in it, after a yes to a card (D75): never call `S3.delete` from anywhere else.
- A Google account's request goes through `POST /forward` too, with its sign-in's secret: the broker puts an access token in its place, and sends only the reads `jess_secrets/google/allowlist.py` lists and the writes `jess_secrets/google/writes.py` lets through. A new request to Google is added there first, with its tests in `tests/test_google_broker.py`, or `tests/test_google_writes.py` for a write, whose rule also joins `jess_secrets/google/probe.py`.
- **The code that adds a secret registers its test call**, once, at import: `register_test("openrouter", test)`, or with a provider's name for all its accounts (`jess/commands/secrets/reconnect.py`). It is one request through `SecretsClient.forward` that says whether the service takes the key. A secret tested before it is saved, as the bucket's and the heartbeat's are, only checks that `secrets` holds it. The reconnect checklist ticks a lost secret off with it, and never without one.
- **What uses a secret waits for it:** a routine declares `needs=(needs_secret("openrouter", "the OpenRouter key"),)`, so it is blocked, saying so, while the secret is missing or not tested yet.
- The recovery kit and the master key leave `secrets` only as the output of `python -m jess secrets recovery-kit`, for root on the host (D62): never add a route that answers with either, nor one that calls `passkeys.expect`: only the host says which passkey may confirm going back to a time (D76). What the kit holds changes only through `Vault`, which then makes a new version (`kit.changed`).
- A `Kind`'s value is part of what each secret is encrypted with: never rename one (`shared/secrets_contract.py`).

## Providers

The rest of Jess reaches your accounts through its own typed interfaces (tech §5.1, D67; `jess/providers/`), never a provider's:

- **An interface** (`calendars.py`) has Jess's own types and names nothing of a provider's. It gives the whole answer or raises a `ProviderError` (`problems.py`), one class for each way to fail: never part of a list, never a provider's words. Two other errors aren't the account's: `TokenRefusedError` (`events.py`), read the calendar whole; and `WriteError` (`writing.py`), a write that was refused, so nothing was written. After `UnreachableError`, a write may have been made: only reading the event tells.
- **An adapter** (`google/`) is the only code that knows its provider's addresses, fields and errors. It gets a `Link` and calls nothing else. Only `registry.py` imports it: `uv run lint-imports` fails otherwise.
- **To read an account**, go through `jess/commands/connections/`: `calendars_through(client, account)` gives the interface, and a `ProviderError` is recorded with `RecordProblem`, which marks the connection broken only for a problem that lasts.
- **Your calendars' events** are read from Jess's copy, never from the provider. For planning, use `busy_time` of `jess/commands/calendars/busy.py` and nothing else: it syncs first, and refuses when a calendar can't be read. An event with `untrusted` set holds someone else's words (tech §1.3).
- **To write events**, use `write_events` of `jess/commands/calendars/writing.py` and nothing else: it takes the events, each with the version Jess read (`EventWrite`), and the command that records them, which must change a row, such as `LinkBlocks` for the blocks' events. All are written or none: it raises `CalendarWriteFailedError`, with what is `left`. `jess_calendar` and `main_calendar` (`jess_calendar.py`) say where. Call it before the transaction writes anything.
- **Tests:** an adapter subclasses the contract of its interface (`tests/calendar_contract.py`) on recorded answers (`tests/recordings/`). Recordings hold invented accounts only.
