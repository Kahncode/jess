# The security self-check, as built

What `jess doctor --security` checks on a running [stack](stack.md). The target:
[tech §1.18](../spec/technical/08-interface-and-checks.md).

## `jess doctor --security`

In `host/jess_host/doctor/`.

- Each check is a function registered with `@check(id, group="security")` in `checks/`, which reads facts through `Host`
  and never calls Docker or the system itself; `SystemHost` does. Each result is a pass, a warning or a failure with
  what is wrong and how to fix it, under a stable id; `--json` prints them for the updater. Only failures make it
  exit 1.
- A check that can't read what it needs (Docker missing, Jess not running, no `config/.env`) fails, saying why, with
  `made` false in the JSON. One that timed out is made once more, after all the others, before it counts.
- What a check found wrong before something stopped it is still told: one with several results catches
  `FactUnavailableError` and returns `could_not_check(…)` for the part it couldn't make.

| Check | Result ids | Fails when | Warns when |
| --- | --- | --- | --- |
| `shared-folders` | `shared-folders:data`, `:backups`, `:captures`, `:sources`, `:imports`, `:workspaces` | a folder is missing, isn't owned by `JESS_UID:JESS_GID`, has no setgid bit, isn't open to its group or is open to others (expected `2770`) | |
| `vault-folder` | `vault-folder` | `vault/` is missing, isn't owned by `JESS_UID`, isn't open to its owner or is open to its group or others (expected `700`) | |
| `vault-key` | `vault-key` | the master key's file, `config/vault-key/master.key`, is missing, is a symlink or anything but a regular file, isn't owned by `JESS_UID`, can't be read by its owner or is open to its group or others (expected `400`) | |
| `listeners` | `listeners:jess:<port>`, `listeners:other:<port>`, or `listeners` | a Jess container publishes a port beyond `127.0.0.1` | another program listens on an address other than loopback or the tailnet (TCP, from `/proc/net`) |
| `environment-secrets` | `environment-secrets:<container>` | a Jess container's environment, `secrets` included, holds the content of a file of `config/secrets/`, `config/vault-key/`, `config/egress-keys/` or `config/run-tokens/`, a URL with a password, or a variable named like a secret (`*PASSWORD*`, `*TOKEN*`, `*MASTER_KEY*`…, except names ending in `_FILE`, `_PATH` or `_DIR`) | |
| `google-credentials` | `google-credentials` | [one of several things](#when-google-credentials-fails) | |
| `model-credentials` | `model-credentials` | something in the form of an OpenRouter, OpenAI or Anthropic key is in one of those places | |
| `push-credentials` | `push-credentials` | the private key that signs your notifications is in one of those places | |
| `push-key` | `push-key` | a container other than `secrets` and its one-shots mounts `vault/`, `config/vault-key/` or a folder they are in; or one of the rules `secrets` keeps that key and sends [notifications](notifications.md) by doesn't hold, tried in the `secrets` container (`python -m jess secrets push-rules`) | |
| `brain` | `brain` | the `brain` container mounts anything but `data/`, `index/` and its token, can write `data/`, publishes a port, has a variable named like a secret, or is on another network than its own; or that network reaches the internet or holds a container other than the API, the worker and `brain` | there is no `brain` container |
| `sandbox` | `sandbox` | [one of several things](#when-sandbox-fails) | there is no `sandbox` container |
| `egress` | `egress`, `egress:addresses`, `egress:policies` | [one of several things](#when-egress-fails) | there is no `egress` container |
| `home-route` | `home-route`, `home-route:rules` | [one of several things](#when-home-route-fails) | it is on in `config/.env`, but one of its containers is missing |
| `calendar-writes` | `calendar-writes` | [one of several things](#when-calendar-writes-fails) | |
| `mail-writes` | `mail-writes` | one of the broker's rules for your mailboxes doesn't hold: an email goes out without your yes, or a yes lets out one to someone else, with another text or answers sent elsewhere, or a draft edited since; a draft is sent by its name alone; an email is archived or labelled but as you allowed, deleted or moved to the trash; Spam is read; forwarding is set up; or an email or an archiving you allowed doesn't go out. Tried in the `secrets` container (`python -m jess secrets mail-rules`), without a request to Google | |
| `drive-reach` | `drive-reach` | one of the broker's rules for Drive doesn't hold: a file outside the folders you picked is read, named, found by a search or a shortcut, or changed; the files of a folder outside them are counted; a yes lets out another change than its own; a file is shared, deleted or put where others see it without your yes, or deleted for good; a project's file is moved out of it, or yours put in the trash by a run; or what you allowed doesn't go out. Tried in the `secrets` container (`python -m jess secrets drive-rules`), without a request to Google | |
| `mail-sending` | `mail-sending` | the sign-in of an account you didn't let send mail could: the [send probe](mail.md#what-the-broker-lets-out) of each account, run in the `api` container (`python -m jess send-probe`). The broker refuses to send either way, and no release changes what a sign-in may do, so the updater never undoes an update for it | one couldn't be checked |
| `file-reading` | `file-reading` | [the process that reads a document](sources.md#the-process-that-reads-a-document) can reach the network, a program, a folder or one of the worker's secrets, has something in its environment beyond the `LC_CTYPE` Python sets, or couldn't be tried: from inside one, in the worker's container (`python -m jess confined`) | |
| `google-address` | `google-address` | a Jess container's environment can point Google, OpenRouter or the push services elsewhere: a `GOOGLE__…`, `OPENROUTER__…` or `PUSH__…` setting, an `APP_ENVIRONMENT` other than `prod`, or a `CONFIG_YAML_PATH` other than the image's production configs | |
| `address` | `address` | `JESS_ADDRESS` in `config/.env` is missing or isn't an `https://` address | |
| `api-sessions` | `api-sessions`, or `api-sessions:<method> <path>` | a route under `/api` answers anything but 401 without a session, called on the published port with a browser write's headers (the address as `Origin`, the CSRF header, an idempotency key) and an unknown id in its path; or a route is public beyond the five of signing in (with `GET /api/setup`, whether the instance is fresh) and the web app's manifest (`GET /api/manifest.webmanifest`). The routes come from the app (`python -m jess routes` in the `api` container) | |

Nothing checks the bucket's lock rule or its expiry rules (D74): the [setup guide](../../web/src/guides/bucket.ts) asks
for the one and against the others.

### When `google-credentials` fails

Something in the form of a Google client secret, access token, refresh token or Maps key is in one of these places:

- a Jess container's environment;
- a file of `config/` or `config/secrets/`;
- a text file mounted in a container (`data/`, `captures/`, `sources/` and `workspaces/` among them; not `vault/`,
  `db/`, `index/` and `backups/`, which are encrypted, a database's own or compressed, nor `imports/`, whose
  [dumps](imports.md#keys-and-passwords) may hold keys of their own);
- the last 5,000 lines a container logged.

The message names the place, never the value.

### When `sandbox` fails

One of these is true:

- its AppArmor profile isn't loaded on a server with AppArmor;
- the `sandbox` container mounts anything but its token and the proxy's certificate, can write the second, publishes a
  port, has a variable named like a secret, or is on another network than its two;
- those reach the internet or hold another container than the API, the worker, `sandbox`, `egress` and `egress-home`;
- [a setting](sandbox.md#the-settings) of the running container is weaker than it must be;
- [a rule of its runs](sandbox.md#what-a-run-cant-do) doesn't hold, tried by runs that Jess starts from the `api`
  container.

### When `egress` fails

One of these is true:

- the `egress` container mounts anything but its shipped files, its keys and its credential, can write one of them,
  publishes a port, has a setting that changes where it goes or what it denies in its environment, or is on other
  networks than its three;
- another container mounts its keys, the key of the runs' tokens or its credential;
- one of those networks holds another container, or one that must be internal isn't;
- an address no run may reach is missing from its list;
- one of the rules `secrets` gives a run its way out by doesn't hold, tried in the `secrets` container
  (`python -m jess secrets egress-rules`).

### When `home-route` fails

One of these is true:

- [`egress-home` or `home-exit`](home-route.md#the-self-check) mounts, publishes or is on a network beyond its own, or
  `home-exit` has a Tailscale key in its environment;
- an address no run may reach is missing from the proxy's list;
- another container is on their networks, or mounts `state/home-exit/` or the volume they share with `secrets`;
- Jess's own address in your tailnet answers through your home computer, or sites see the server's own address there,
  tried in the `api` container (`python -m jess home-probe`).

The updater never undoes an update for `home-route:rules`.

### When `calendar-writes` fails

One of the broker's rules for writing to your calendars doesn't hold:

- one of these goes out: a write to another calendar, to your own event without your yes, with guests, that emails, that
  is an out of office you didn't ask for, without a version, or that takes Jess's mark off its event on the main one;
- a yes lets out another event or change than its own, an event others organize, guests it didn't name, someone invited
  beside those it named, or a change its guests aren't told of;
- an effect goes out with no yes, an unknown, used or expired one, one for another version, or, after someone else's
  words, on a rule for anyone;
- a change to Jess's own event, or a change or an invitation a yes or a rule allows, doesn't go out.

The code the broker runs is tried in the `secrets` container (`python -m jess secrets write-rules`), without a request
to Google.

### What CI checks

CI starts the stack and checks:

- a failed migration keeps the API and the worker stopped;
- both become healthy;
- files they write belong to the configured user, group-writable;
- only the `database` network reaches PostgreSQL;
- no password in any environment and no owner password in the API or the worker;
- the vault's key is made on the first start, owned by the configured user, mode `400`, and `secrets` refuses the API
  without the service credential;
- every full backup of the last 7 days stays, and the database restores in a throwaway container to a moment a second
  before a change;
- a page of the brain is found by its words within 10 seconds of being added, changed or deleted, and again after
  `index/` is deleted;
- from `brain`, `data/` can't be written, and PostgreSQL, `secrets`, the internet and the host don't answer, by name or
  by address;
- from the sandbox's network, only the proxy answers, which refuses whoever has no token and lets a run reach its own
  hosts alone;
- with the [home route](home-route.md#tests) on and a stand-in for Tailscale, a page goes by home while the computer is
  on, and only by the server once it is off, the sandbox and the API can't reach `home-exit`, and the key is in no log
  and no folder;
- the [sandbox's checks](sandbox.md#tests) hold;
- the self-check passes, and fails with `brain` on another network, without the sandbox's AppArmor profile, with the
  sandbox started before the profile was loaded, with each setting of the sandbox and its proxy that only the server
  shows weakened (`tests/sandbox/weakened_stack.py`), on an invented Google token and model key in `data/`, once a Jess
  port is published on all interfaces, and once the address is plain HTTP.
