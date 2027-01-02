# Secrets and providers

How code uses a secret, and how it reads and writes your accounts. Part of the [backend conventions](backend.md).

## Secrets

The `secrets` container is `jess_secrets/`; how its vault, key and service work:
[as built](../as-built/secrets.md#secrets). Its settings are its own (`jess_secrets/settings.py`,
`jess_secrets/config/`): run it with `CONFIG_YAML_PATH` naming one of those files.

- No route answers `jess` with a value, and no log line or error holds one: `tests/test_secrets_api.py` and
  `tests/test_secret_inventory.py` check it. `jess` calls `secrets` through `jess/commands/secrets/client.py` only, with
  the types of the contracts in `shared/`; what each refusal becomes is in `refusals.py` beside it.
- A value reaches `secrets` only through a secure field.
  - Its route, `POST /api/secure-fields/{token}`, is `@relayed` (`jess/api/guard.py`): the guard doesn't read its body,
    and it takes no idempotency key, because its path works once.
  - Never read that body in `jess`. One other route is `@relayed`, `POST /api/mcp/configurations`, for
    [a pasted configuration](../as-built/services.md#in-the-sandbox): `jess` reads that one, in code, to take the keys
    out and save each through a secure field.
  - What you write in a chat may hold one too: `take_configurations` takes it out before anything else reads the text.
    It never logs, keeps or answers the text, and its error never quotes it.
  - Mark no other route.
- A change to a secret is recorded from its event (`jess/commands/secrets/recording.py`), never where the request is
  made: a new kind of event is added to the contract, to the vault's events and there. A use is in Activity only with
  its run (`ForwardRequest.run`): name it whenever there is one. The others only move "last used" (D82).
- **The heartbeat's addresses aren't secrets** (D82): `jess_secrets/heartbeat.py` keeps them in a file beside the vault.
  No route may take the address of a ping, but the one that saves them after their test.
- A request of `jess` with a secret goes through `POST /forward`.
  - One a run makes carries its lease: use `held.client` ([runs](agent-runs.md)), never the process's own client.
  - Only it, its streamed twin, the backup bucket's code (`jess_secrets/bucket.py`), the Google sign-ins'
    (`jess_secrets/google/`), the MCP servers' (`jess_secrets/mcp/`) and that of the sandbox's way out
    (`jess_secrets/egress/`) decrypt one to use it (`Vault.use`); `Vault.bucket` is for the `fetch` one-shot, never a
    route.
  - The bucket is reached only through `S3` in `jess_secrets/s3.py`, with calls every S3 provider has (D65): never name
    a provider or add its client there. Only `Cleaner` (`jess_secrets/cleanup.py`) deletes in it, after a yes to a card
    (D75): never call `S3.delete` from anywhere else.
- **A write that is an [effect](agent-runs.md#effects)** says so (`ForwardRequest.effect`): `jess_secrets/effects.py`
  refuses it without your yes or a rule. Use the client its `perform` gets. A new rule about what allows one is also
  tried in `jess_secrets/google/probe.py`, which `jess doctor --security` runs. Only `jess/commands/effects/doing.py`
  passes grants and rules on (`keep_grant`, `keep_rules`), and never for a run.
- **Code in the sandbox never gets a key**, only a placeholder for it, through `SecretsClient.start_egress`
  ([as built](../as-built/egress.md)). Only `/egress-proxy/policy` answers with values, to the proxy's own credential:
  never add another route under that prefix for `jess`. A new rule about what a run may reach joins
  `jess_secrets/egress/probe.py`, which the self-check runs.
- **A domain is looked up** by `SecretsClient.domain`, and nowhere else: it takes a domain, never an address, and
  `jess_secrets/domains.py` asks only for the part someone registered (D151). No secret is used. That part comes from
  `shared/public_suffix_list.dat`, kept as it is published: to renew it,
  save <https://publicsuffix.org/list/public_suffix_list.dat> over it.
- **A notification** is raised by no code of a feature: the [gate](../as-built/notifications.md#the-gate) alone sends
  it, to `push_devices` with `notify_device` (`jess/commands/push/`, [as built](../as-built/notifications.md)), and only
  `jess_secrets/push/` posts it, to the hosts `shared/push_contract.py` lists. Its key is `secrets`' own: its kind
  (`PUSH_KEY` in `jess_secrets/store.py`) is not in the contract, so never give it a route or a place in the inventory.
  A new rule about it joins `jess_secrets/push/probe.py`, which the self-check runs.
- **An answer that arrives in parts**, a model's reply, comes through `POST /forward/stream` (`SecretsClient.stream`),
  with the same checks and record of the use, for a connection that has no rules of its own: Google's and the Maps key
  are refused there. A middleware of `secrets` is plain ASGI: Starlette's `BaseHTTPMiddleware` would end an answer that
  was cut as if it were whole.
- A Google account's request goes through `POST /forward` too, with its sign-in's secret: the broker puts an access
  token in its place, and sends only the reads `jess_secrets/google/allowlist.py` lists and the writes
  `jess_secrets/google/writes.py` lets through.
  - A new request to Google is added there first, with its tests in `tests/test_google_broker.py`, or
    `tests/test_google_writes.py` for a write (`tests/test_own_event_writes.py` for one to your own events,
    `tests/test_guest_writes.py` for one that changes their guests), whose rule also joins
    `jess_secrets/google/probe.py`.
  - It is also added to the [fake Google](end-to-end.md#the-fake-google) if a journey or a test uses it.
  - A request to Gmail is listed in `jess_secrets/google/mail.py` instead, with its tests in
    `tests/test_google_mail_broker.py`, or `tests/test_google_mail_moves.py` for a change to where emails are, or
    `tests/test_google_auto_reply.py` for the automatic reply, and what it must refuse also joins
    `jess_secrets/google/mail_probe.py`, which the self-check runs: never one that deletes an email, or reaches Spam,
    the trash or another of Gmail's settings.
  - A request to Drive is written by `jess_secrets/google/drive.py`, never passed on: a new one is added there, held to
    `drive_limits.py`, with its tests in `tests/test_google_drive_broker.py`, or `tests/test_google_drive_changes.py`
    for a change, and what it must refuse also joins `jess_secrets/google/drive_probe.py`. One on a project's files goes
    in `drive_projects.py` or `drive_inside.py`, with its tests in `tests/test_google_drive_projects.py`.
  - Google's addresses are constants: only `SecretsSettings.google` changes who answers, in the end-to-end tests' stack
    alone, and no other setting may.
- **A request to a connected MCP server** goes through `POST /mcp/stream` (`SecretsClient.stream_mcp`), only from the
  client in `jess/commands/mcp/client.py`. What may leave is decided in `jess_secrets/mcp/requests.py`: a new method of
  the protocol is added there, with its test in `tests/test_secrets_mcp.py`. One in the sandbox has no request to send:
  `SecretsClient.allow_mcp` asks `secrets` before each use of a tool, and `making()` stands around the use.
- **A request to a connected API** goes through `POST /mcp/apis/uses` (`SecretsClient.use_api`), only from
  `jess/commands/mcp/apis/asking.py`. It carries the operation's name and its arguments, never an address:
  `shared/api_requests.py` writes the request, in `secrets`. A new form of argument is added there, with what it must
  not lead to in `tests/test_secrets_apis.py`.
- A request with the Google Maps key goes through `POST /forward` as well: the broker puts the key in its header, and
  sends only what `jess_secrets/google/maps.py` and `route_request.py` beside it list, to Google Maps' hosts. A new one
  is added there first, with its test in `tests/test_maps_key.py`.
- **The code that adds a secret registers its test call**, once, at import: `register_test("openrouter", test)`, or with
  a provider's name for all its accounts (`jess/commands/secrets/reconnect.py`). It is one request through
  `SecretsClient.forward` that says whether the service takes the key. A secret tested before it is saved, as the
  bucket's and the Google Maps key's are, only checks that `secrets` holds it. The reconnect checklist ticks a lost
  secret off with it, and never without one.
- **A new service's keys** get their form in `host/jess_host/doctor/checks/credentials.py`, so that the
  [self-check](../as-built/self-check.md#jess-doctor---security) finds one outside the vault.
- **What uses a secret waits for it:** a routine declares `needs=(needs_secret("backups", "the backup bucket"),)`,
  so it is blocked, saying so, while the secret is missing or not tested yet.
- The recovery kit and the master key leave `secrets` only as the output of `python -m jess secrets recovery-kit`, for
  root on the host (D62): never add a route that answers with either. What the kit holds changes only through `Vault`,
  which then makes a new version (`kit.changed`).
- A `Kind`'s value is part of what each secret is encrypted with: never rename one (`shared/secrets_contract.py`).

## Providers

The rest of Jess reaches your accounts through its own typed interfaces (tech §5.1, D67; `jess/providers/`), never a
provider's:

- **An interface** (`calendars.py`, `contacts.py`, `files.py`, `mail.py`, `places.py`, `routes.py`) has Jess's own types
  and names nothing of a provider's.
  - It gives the whole answer or raises a `ProviderError` (`problems.py`), one class for each way to fail: never part of
    a list, never a provider's words.
  - Google answers a request for some `fields` with 204 and no body when it has none of them: `body_of`
    (`google/answers.py`, and `jess_secrets/google/drive_limits.py`) reads it as `{}`, never as a failure.
  - Four other errors aren't the account's: `TokenRefusedError` (`events.py`), read the calendar whole; `WriteError`
    (`writing.py`), a write that was refused, so nothing was written; `PositionForgottenError` (`mail.py`), look for the
    emails by date; and `NoTimetableError` (`routes.py`), public transport isn't known for that day. After
    `UnreachableError`, a write may have been made: only reading the event tells.
- **An adapter** (`google/`) is the only code that knows its provider's addresses, fields and errors. It gets a `Link`
  and calls nothing else. Only `registry.py` imports it: `uv run lint-imports` fails otherwise.
- **To read an account**, go through `jess/commands/connections/`: `calendars_through(client, account)` and
  `contacts_through(client, account)` give the interfaces, and a `ProviderError` is recorded with `RecordProblem`, which
  marks the connection broken only for a problem that lasts, then `follow_health`, which keeps its one card in the
  Inbox. What stops the contacts alone is answered, never recorded: calendars work without them.
- **Mail** is reached through `open_mail` of `jess/commands/mail/opening.py`, and Jess's drafts through `drafts.py`
  beside it ([as built](../as-built/mail.md)): never `mail_through` itself, which doesn't know what you turned off.
  - An email is sent by the effect `mail.send` alone ([as built](../as-built/mail-replies.md#sending)).
  - New mail is in `emails`; a routine that reads it declares `MAIL_CHANGES`.
  - An email's text and attachments go to no table and no log, and each `Passage` says whether you wrote it: any other
    is someone else's words ([markers](../as-built/outside-words.md)).
  - What stops the mail is the mailbox's problem, never the connection's.
- **Files in Drive** are reached through `open_files` of `jess/commands/drive/opening.py`
  ([as built](../as-built/drive.md)), never `files_through` itself: it tells `secrets` what you chose first. What is in
  a file goes to no table and no log, and is always someone else's words.
  - A project's files there are reached through its place (`place_of` of `jess/commands/project_files/places.py`,
    [as built](../as-built/project-files.md#in-drive)), and the comments in an effect through `open_project_files`,
    beside `open_files`.
- **Contacts and places** are looked up when needed, through `jess/commands/places/`, and never kept as a list.
  - A contact's address the user picks is stored, marked untrusted.
  - All the contacts are read (`everyone()`) only to name
    [those the user wrote to](../as-built/people.md#those-you-wrote-to) and tell which addresses are one person's, and
    nothing else of them is kept.
  - Of a place from Google Maps only its ID and the user's words are (D103,
    [as built](../as-built/calendars.md#places)): its name, address and position are asked again by the ID, through
    `PlaceMemory` (`memory.py`), and never go to a table, a log, a calendar, an agent or an answer the device keeps
    offline.
  - A screen that shows them writes "Google Maps" beside them.
- **An MCP server**, by its address or in the sandbox, and an API connected from its description have no adapter and are
  never named in code ([as built](../as-built/services.md)): a run uses its tools through `jess/tools/services.py`, and
  whatever else reads one goes through `read` of `jess/commands/mcp/using.py`, which checks that the tool is still what
  you accepted.
- **Travel times** are asked through `jess/commands/travel/`, which answers with a time or why there is none, and are
  never stored (D89, [as built](../as-built/travel.md#travel-times)): only when a
  [travel block](../as-built/travel.md#travel-blocks) starts and ends is.
- **Your calendars' events** are read from Jess's copy, never from the provider. For planning, use `busy_time` of
  `jess/commands/calendars/busy.py` and nothing else: it syncs first, and refuses when a calendar can't be read.
  - A range with `time_off` is in the way of one space alone: leave it out with `for_every_space`
    (`jess/commands/planning/taken.py`).
  - Ask `off_times` (`jess/commands/time_off/off.py`) when each space is off, public holidays included ([as
    built](../as-built/time-off.md#what-is-planned)).
    When nothing of one item may be planned is its `closed`, which counts [the rules you confirmed and your
    yeses](../as-built/time-off.md#what-is-still-fine).
  - An event with `untrusted` set holds someone else's words (tech §1.3).
- **To write Jess's own events**, use `write_events` of `jess/commands/calendars/writing.py` and nothing else: it takes
  the events, each with the version Jess read (`EventWrite`), and the command that records them, which must change a
  row, such as `LinkBlocks` for the blocks' events.
  - All are written or none: it raises `CalendarWriteFailedError`, with what is `left`.
  - `jess_calendar` and `main_calendar` (`jess_calendar.py`) say where.
  - Call it before the transaction writes anything.
  - An event of the user's own is changed by an effect of `jess/commands/own_events/` instead
    ([effects](agent-runs.md#effects)).
- **Tests:** an adapter subclasses the contract of its interface (`tests/calendar_contract.py`,
  `tests/contacts_contract.py`, `tests/mail_contract.py`) on recorded answers (`tests/recordings/`). Recordings hold
  invented accounts only.
