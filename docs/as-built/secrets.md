# Signing in and secrets, as built

How you sign in to Jess, and where its credentials are kept.

## Signing in

Passkeys (WebAuthn) and setup codes, as tech §1.9 and D54 describe; the code is in `jess/access/` and
`jess/api/access.py`, the screen in the [web app](frontend.md#sign-in).

- **Address:** `web.address` (`WEB__ADDRESS`; `JESS_ADDRESS` in `config/.env`, which the installer writes as
  `https://<server>.<tailnet>.ts.net`; `http://localhost:5173` in development). The API doesn't start without it.
  Passkeys are bound to its host (the relying party's ID), a passkey answer made for any other origin is refused, and
  the guard refuses every write under `/api` whose `Origin` isn't it, public routes included.
- **Passkeys:** py_webauthn checks every answer; the browser's own `navigator.credentials` makes them. Discoverable,
  with the user verified, no attestation kept. A passkey stores its credential ID, public key, signature counter,
  transports, AAGUID and whether it is synced, never a private key. Every ceremony's challenge is stored in
  `passkey_challenges` for 5 minutes and taken once, so an answer can't be replayed.
- **Setup codes:** `python -m jess setup-code` prints one, like `4F7K-29QM` (Crockford's base 32, 40 bits), and stores
  only its SHA-256, through `jess_new_setup_code`: `jess_app` can't read `setup_codes`. `jess_redeem_setup_code` locks
  the row, so tries sent together count one after the other: a code works once, for 15 minutes, and the fifth wrong try
  locks it, the right code included; a new code replaces the last one. The code is masked in the request log
  (`setupcode` in `shared/core/log_masking.py`).
- **Sessions:** each belongs to the passkey that opened it (`sessions.passkey_id`, `ON DELETE CASCADE`), so removing a
  passkey signs out its devices in the same statement. `jess_keep_one_passkey` refuses to remove the last passkey,
  taking a lock per user so two removals sent together can't remove the last two. Passkeys are never undone, so they
  aren't recorded by the command layer.
- **`python -m jess routes`** lists the API's routes under `/api`, with whether each is public, for
  `jess doctor --security` ([self-check](self-check.md)).
- **Tests:** `tests/authenticator.py` is a virtual authenticator (P-256 keys, `none` attestation), used by
  `tests/test_access.py` and, in CI's `install` job, by `tests/host/passkey_client.py` against the installed Jess.

### Routes of signing in

Five are public (`@public`), as they come before a session, and so is `GET /api/manifest.webmanifest`, the web app's
[manifest](backend.md#theme). They answer a refusal without raising, so the challenge used and a wrong code's try still
commit: `400 passkey_refused`, `setup_code_refused`, `setup_code_locked`, or `401 passkey_refused`.

| Public route | What |
| --- | --- |
| `GET /api/setup` | `fresh`: no setup code has created the user yet, so the app opens the onboarding's first step |
| `POST /api/setup` | with `POST /api/setup/options`: a setup code creates a passkey and signs in; the first one creates the user |
| `POST /api/setup/options` | with `POST /api/setup`, above |
| `POST /api/sign-in` | |
| `POST /api/sign-in/options` | `other_device`: the browser offers a phone, by a QR code |

| Signed in | What |
| --- | --- |
| `GET /api/devices` | |
| `DELETE /api/devices/{id}` | signs out that device, this one or another: its session ends and its live stream with it |
| `GET /api/passkeys` | |
| `POST /api/passkeys` | add one, after the two below |
| `POST /api/passkeys/confirm/options` | add one: asks for a passkey you have |
| `POST /api/passkeys/options` | add one: takes its answer and gives the options of the new one, and refuses with `403 passkey_refused` otherwise |
| `DELETE /api/passkeys/{id}` | `409 last_passkey` for the last |
| `GET /api/session` | this device; 401 once signed out |
| `PUT /api/session` | what the app says of this device, kept with its session for its name in the list: `model`, cut to 64 characters, `brave` and `installed` |
| `POST /api/sign-out` | |

## Secrets

The `secrets` container holds every credential (tech §1.2, §6.1), in `jess_secrets/`, which never imports `jess`. How to
work on it: [the secrets guide](../guides/secrets-and-providers.md#secrets).

- **The vault** is a SQLite file in `vault/` (`vault.file`).
  - Each value is encrypted with XChaCha20-Poly1305 (PyNaCl), a random nonce each, with the associated data
    `(vault version, user, connection, secret id, kind)`: a value copied into another row, connection, user or kind
    fails to decrypt (`jess_secrets/crypto.py`).
  - A key-check row, a known value encrypted with the key, tells a wrong key from damaged data; when it doesn't decrypt
    but a secret does, the key is right and the vault is damaged.
  - The hosts a secret may be sent to are encrypted with its value, so changing them in the file breaks the secret.
- **The master key** is `config/vault-key/master.key` (`vault.key_file`): 32 bytes in base64, mode `400`. At every start
  it must be a regular file, not a symlink (opened with `O_NOFOLLOW`), owned by the UID `secrets` runs as, closed to its
  group and others, and hold a key of the right length; otherwise `secrets` doesn't start (`jess_secrets/key_file.py`).
- **The key is made once**, by the one-shot `secrets-key` (`python -m jess secrets create-key`), the only container,
  with `secrets-rotate`, that may write its folder: when there is no key file and the vault holds no encrypted value,
  the key check included. A vault it can't read counts as holding values. It never replaces a key file. It is a
  container of its own so that `secrets`, which runs all the time, mounts the key read-only.
- **Can't be opened:** with the key missing or wrong, or the vault damaged (or its file a symlink, or closed to
  `secrets`), `secrets` still serves: `GET /health` answers
  `{"status": "ok", "vault": "cannot_open", "reason": "key_missing" | "wrong_key" | "damaged"}` and a valid call to any
  other route `503 {"error": "vault_cannot_open", "reason": …}`.
- **The service** (`jess_secrets/api.py`), on port 8082 of the `secrets` network, with the types of
  `shared/secrets_contract.py`: [its routes](#routes-of-the-service).
  - Every route but `GET /health` and the proxy's needs `Authorization: Bearer <token>`, the `secrets_token` Compose
    secret that only the API, the worker and `secrets` mount (`service.token_file`), and answers 401 otherwise; without
    that file, or with an empty one, `secrets` doesn't start.
  - The sandbox's proxy has its own routes, under `/egress-proxy/`, and [its own credential](egress.md#who-does-what)
    (`jess_secrets/callers.py`).
  - No route returns a value to `jess`.
  - `jess` finds it with `secrets.url` and `secrets.token_file`; without them, or when it doesn't answer, whatever needs
    it answers `503 secrets_unavailable`.
- **Secure fields** (`jess_secrets/fields.py`, `jess/api/secrets.py`; D66): `POST /api/secrets/fields` says what the
  secret is and answers with a path, `/api/secure-fields/<token>`, good once and for 10 minutes; `secrets` keeps only
  the token's hash, in memory. The web app posts the value there as raw bytes. `jess` passes them on without reading,
  logging, hashing or storing them: the route is `@relayed`, so the idempotency guard leaves its body alone. The answer
  is the secret's row, never the value.
- **What happened, once each:** `secrets` can't reach the database, so it writes an event for each addition, replacement
  and removal in the vault, in the same transaction, and for each use before the request leaves
  (`jess_secrets/events.py`), or, for a key used [from the sandbox](egress.md#keys), once the proxy reports it.
  - `jess` records them (`jess/commands/secrets/recording.py`), right after a request of yours and every 15 seconds in
    the worker (`jess/worker/secret_events.py`); a later pass, which finds them committed, has `secrets` forget them.
  - An event's id is its Activity entry's id, so one read twice is recorded once; a use outside a run has no entry, and
    is forgotten once a later pass finds `last_used_at` as late as it.
  - After going back to a time, whose database lacks the entries since, an event still in the vault is recorded again:
    its entry comes back, its use is already there.
- **The inventory** (`secrets`, migration 0019): one row per secret with everything but its value (§6.1), except the
  [key that signs notifications](notifications.md#the-key), which `secrets` makes for itself without an event, and
  `secret_uses`: each use in a run, with its connection, run, host and when.
  - A use outside a run only moves `last_used_at`, which follows them all (D82). Both are bookkeeping tables: the
    Activity entries of the changes and of the uses in a run are written by the recording, and can't be undone.
  - `GET /api/secrets` lists the inventory; `DELETE /api/secrets/{id}` deletes one; `POST /api/secrets/{id}/fields`
    opens a secure field for its new value, for the same connection and hosts.
- **The broker** (`jess_secrets/broker.py`): sends a connection's request with its secret in the header asked for.
  - It refuses a secret of another connection or user, and any host that isn't exactly one of the secret's, before any
    request leaves; only `https`, no user in the address, no `Host`, hop-by-hop or proxy headers.
  - It follows no redirect, uses no proxy from the environment, writes the use down before sending, replaces the value
    with `[secret]` wherever an answer repeats it, and refuses answers over 10 MB.
  - For a [Google account](calendars.md#connected-accounts) and the [Google Maps key](calendars.md#places) it also
    checks the whole request.
  - A request that says it is an [effect](effects.md) needs your yes or a rule.
- **Expiry** (`jess/commands/secrets/expiring.py`): a week before a secret expires, the worker puts a card in the Inbox,
  one per secret, to replace it (Reconnect, for a connection's, with the account beside it) or leave it. Replacing or
  deleting the secret closes the card.
- **The recovery kit** (`jess_secrets/kit.py`; tech §2.8, D62): a text file with the master key, the backup bucket once
  there is one, a version with its date and, on its last line, the check code: six letters, of which the vault keeps
  only a SHA-256.
  - `sudo jess recovery-kit` (`host/jess_host/recovery_kit.py`) runs `python -m jess secrets recovery-kit` in the
    `secrets` container, writes the kit to `recovery-kit.txt` at the instance's root (`600`, root's; outside `config/`,
    which snapshots copy) and prints it.
  - It gives the last file back on the standard input: while that is the current version, the same kit comes out;
    without it, a new version is made, as its code can't be known again.
  - A change of what it holds (a new master key, a `bucket_key` secret added, replaced or deleted) makes a new version
    in the same transaction, not saved, whose code comes once it is written.
  - A `bucket_key` secret's value is JSON with the bucket's address, name, key ID and key (`Bucket` in the contract);
    any other is refused.
- **Whether it is saved:** `GET /recovery-kit` and `POST /recovery-kit/check` of the service, behind
  `GET /api/recovery-kit` (null while the vault doesn't answer or can't be opened) and `POST /api/recovery-kit/check`
  (`422 wrong_code` for any code but the current version's).
  - The Inbox card (`recovery_kit.save`, `jess/commands/secrets/recovery_kit.py`) follows it: the worker's pass over the
    vault raises it, again for each new version, and the right code closes it. Its kind is `standing`: an answer or a
    dismissal is refused (`409 standing_decision`), and it is always under This week.
  - No route answers with the kit, the key or the code: `tests/test_recovery_kit.py` calls every one.
- **A new master key** (`jess_secrets/rotation.py`): `sudo jess rotate-key` (`host/jess_host/rotate_key.py`) takes the
  updater's lock, refuses while an interrupted update or [going back](updater.md#going-back-to-a-time) isn't finished,
  stops `secrets`, runs the one-shot `secrets-rotate`, starts `secrets` again whatever happened, then prints the new
  kit.
  - The new ciphertexts are first written beside the ones in use, in one transaction; then the new key file takes the
    old one's place by a rename; then opening the vault with it puts them in use.
  - Before the rename the old key opens everything, and the next start drops what was prepared; after it the new one
    does, and the next start finishes.
  - A value the old key doesn't open refuses the rotation.
  - `secrets` holds a lock on `vault/` while it runs, so no rotation starts beside it.
- **Without the vault** (tech §2.8, level 4; `jess/commands/secrets/reconnect.py`, migration 0020): the worker's pass
  asks `secrets` which secrets it holds (`GET /secrets?user=`). When the vault can't be opened, or a new one holds
  fewer, each secret it lost gets `missing_since` in the inventory, with one entry in Activity. A vault that doesn't
  answer changes nothing. When the old vault opens again, with its values, the marks go.
- **Bringing one back:** `POST /api/secrets/{id}/fields` opens a field for the same secret, under its id and with the
  inventory's hosts; `POST /api/secrets/{id}/try` then makes its connection's registered test call and sets `back_at`
  when it works (`422 key_refused`, `502 no_answer`, `409 no_test` otherwise). Until then `needs_secret` blocks the
  routines that declare it. Deleting a lost secret takes it off the list. `GET /api/vault` says whether the vault opens.
- **A new vault** (`jess_secrets/fresh.py`): `sudo jess new-vault` stops `secrets`, runs `secrets new-vault` in the
  `secrets-rotate` one-shot and starts `secrets` again. It refuses a vault that opens; otherwise it renames the old
  vault and its key aside and makes new ones. Its kit counts from version 1 again, so the kit's card goes by the version
  and its date.
- **Logs:** requests are logged without their bodies, and a refused body (422) is answered with where and what, never
  its input. Tracebacks never print local variables, in any environment (`shared/core/logging.py`).
  `tests/test_secrets_api.py` checks that no value reaches a log or an answer.
- `secrets` runs with umask `077`, so the vault is its user's alone.
- **Tests:**
  - `tests/test_secrets_vault.py` (values bound to their row, wrong key and damaged data)
  - `tests/test_secrets_key.py` (the key file's checks, never a new key over existing values)
  - `tests/test_secrets_kit.py` (the kit restores the vault, old codes refused, a rotation cut short at each step)
  - `tests/test_recovery_kit.py`
  - `tests/test_reconnect.py` (a wrong key, a new vault, each key back only once its test call works)
  - `tests/test_secrets_api.py`
  - `tests/test_secrets_broker.py` (refused hosts and connections, answers without the value)
  - `tests/test_secret_uses.py` (what of the uses is in Activity)
  - `tests/test_secret_inventory.py` (rows, Activity, cards, and no value in an answer, a log or the database).
- **The backup bucket's key** is a secret like the others, of kind `bucket_key`, but its field is the setup's own
  (`POST /bucket/fields`), so that a value is saved only once its bucket passed the
  [test](backups.md#the-copy-in-your-bucket); every other field refuses the kind. One the vault lost comes back through
  the setup too, under its id, and is ticked off as it is saved: the setup's test is its test call.

### Routes of the service

Those of the `secrets` container, for `jess` alone.

| Route | What |
| --- | --- |
| `GET /accounts` | the [Google sign-ins'](calendars.md#connected-accounts) (types in `shared/sign_in_contract.py`) |
| `DELETE /accounts` | the [Google sign-ins'](calendars.md#connected-accounts) |
| `POST /accounts/send-probe` | the [send probe](mail.md#what-the-broker-lets-out) |
| `POST /approvals` | that of [going back to a time](backups.md#going-back-to-a-time) |
| `POST /backup` | writes the [nightly snapshot](backups.md#local-backups) of the vault and the heartbeat's file (in `vault.backups`) |
| `POST /bucket/cleanup` | the [bucket](backups.md#the-copy-in-your-bucket)'s |
| `POST /bucket/copy` | the [bucket](backups.md#the-copy-in-your-bucket)'s |
| `POST /bucket/fields` | the [bucket](backups.md#the-copy-in-your-bucket)'s: the secure field of its key |
| `POST /bucket/old` | the [bucket](backups.md#the-copy-in-your-bucket)'s |
| `POST /clients/fields` | the [Google sign-ins'](calendars.md#connected-accounts) |
| `POST /domains` | says [what is publicly known of a domain](effects.md#is-it-really-them) (types in `shared/domain_contract.py`) |
| `POST /egress` | the [way out of the sandbox](egress.md)'s (types in `shared/egress_contract.py`) |
| `GET /egress/reached` | the [way out of the sandbox](egress.md)'s |
| `DELETE /egress/reached` | the [way out of the sandbox](egress.md)'s |
| `POST /egress/renew` | the [way out of the sandbox](egress.md)'s |
| `GET /events` | reads what happened |
| `DELETE /events` | forgets what `jess` recorded |
| `POST /fields` | opens a secure field for a new secret (or, with its `id`, one the vault lost) |
| `POST /fields/{token}` | takes the value |
| `POST /forward` | the broker (types in `shared/forward_contract.py`) |
| `GET /public-models` | OpenRouter's public list of models, read without a key ([models](models.md#models-and-costs)) |
| `POST /forward/stream` | the broker, for an answer passed on as it arrives (types in `shared/forward_contract.py`) |
| `POST /grants` | takes [what you allowed](effects.md) (types in `shared/effect_contract.py`) |
| `GET /health` | whether the vault opens |
| `GET /heartbeat` | the [heartbeat](backups.md#the-outside-heartbeat)'s |
| `PUT /heartbeat` | the [heartbeat](backups.md#the-outside-heartbeat)'s |
| `POST /heartbeat/alive` | the [heartbeat](backups.md#the-outside-heartbeat)'s |
| Under `/home-exit` | those of [browsing from home](home-route.md) (`shared/home_contract.py`) |
| `POST /jess-calendar` | takes your yes to a [Jess calendar](calendars.md#writing-in-the-calendars) |
| `POST /maps-key/fields` | the secure field of the [Google Maps key](calendars.md#places) |
| Under `/mcp/` | sign in to the [servers you connect](services.md) and pass requests on to them (types in `shared/mcp_contract.py`) |
| `POST /mcp/apis/uses` | makes those to the [APIs you connect](services.md#an-api) (types in `shared/api_contract.py`) |
| `POST /push` | that of [notifications](notifications.md) (types in `shared/push_contract.py`) |
| `GET /push/key` | that of [notifications](notifications.md) (types in `shared/push_contract.py`) |
| `GET /recovery-kit` | whether the recovery kit is saved |
| `POST /recovery-kit/check` | checks the recovery kit's code |
| `POST /runs/revoke` | voids the token of a [stopped run](runs.md) |
| `GET /secrets?user=` | says which secrets the vault holds and when each was saved |
| `DELETE /secrets/{id}?user=` | removes one |
| `POST /secrets/{id}/fields` | opens a secure field for a new value |
| `POST /sign-ins` | the [Google sign-ins'](calendars.md#connected-accounts) |
| `POST /sign-ins/finish` | the [Google sign-ins'](calendars.md#connected-accounts) |
| `PUT /trust-rules` | takes [what you allowed](effects.md) (types in `shared/effect_contract.py`) |
