# The API

What every route is behind, and how a change reaches the open apps. The routes: [as built](../as-built/routes.md).

## The API's guard

Every route under `/api` is behind `jess.api.guard.ApiGuard`, with nothing to add to the route:

- **Sign-in:** a route needs a session unless declared public with `@public`, under its route decorator; otherwise it
  answers `401`.
  - The session is the cookie `__Host-jess_session` (httpOnly, Secure, SameSite=Strict), stored only as its token's
    SHA-256 (`jess.api.sessions`), opened by a passkey, and ends after 90 days without use or when that passkey is
    removed.
  - Only the five routes of signing in are public (with `GET /api/setup`, whether the instance is fresh), and
    `GET /api/manifest.webmanifest`, the web app's manifest, Jess's own without a session (tech §1.19);
    `jess doctor --security` fails on any other, and on a route that answers without a session.
- **Outside it:** `GET /oauth/google/callback` (`jess/api/oauth.py`), where Google sends the browser back without the
  session's cookie, and `GET /oauth/callback` beside it, for the
  [servers you connect](../as-built/services.md#signing-in).
  - The sign-in's one-time state proves the request instead ([as built](../as-built/calendars.md#connected-accounts)).
- **Your other agents:** a request with `Authorization: Bearer` is another guard's, `jess.api.agent_guard.AgentGuard`:
  it takes the [key of an agent](../as-built/agent-keys.md) in place of the session and the CSRF header, and makes the
  request's transaction the agent's.
  - It opens only the routes declared `@open_to_agents("read")` (or `"add"`, `"update"`, `"talk"`, `"any"`), under their
    route decorator, and answers `404` for all others. Those take no session.
  - A write whose work goes on once it is committed, such as a message to Jess, is also declared `@answers_later(...)`,
    below that: what it names waits for the answer outside the transaction, and a repeat waits for the same one.
  - A tool of `/mcp` has `later` for it.
  - To open a new route, mark it; to open a new tool of `/mcp`, add it to `TOOLS` in `jess/api/agent_tools.py`. Either
    way, set `agents_right` on the command it runs, and add it to the list in `tests/test_agent_reach.py`, which fails
    on any it doesn't name.
  - Never open decisions, approvals, rules, settings, secrets or effects (tech §1.20).
- **Origin:** every write needs the `Origin` header browsers send, equal to Jess's address (`web.address`), or answers
  `403` `origin`; public routes included.
- **CSRF:** every write (any method but `GET`, `HEAD`, `OPTIONS`) needs the header `X-Jess-CSRF: 1`, or answers `403`.
- **Idempotency:** every signed-in write needs an `Idempotency-Key` header, or answers `400`.
  - The guard opens the write's transaction, which the route's `Session` shares, and stores the key, a hash of the
    request and the response in it.
  - A repeat gets the first response; the same key with another request answers `422`; requests with one key wait for
    each other. Only a success is stored, and an answer of 400 or more rolls the transaction back.
  - Keys are kept 30 days.
  - Two kinds of route take no key: those declared `@relayed`, whose body may hold a secret's value
    ([Secrets](secrets-and-providers.md#secrets)), and a `POST` declared `@streamed` below its route's decorator, which
    changes nothing and whose answer must not be stored, such as the sound of what is read aloud. Its answer passes as
    it comes, and a repeat runs it again, so use `@streamed` for nothing else.
- **Shown once:** a write whose answer holds a secret, such as a new key, is declared `@shown_once`, under its route
  decorator.
  - The answer is neither stored nor logged, and a repeat answers `409` `shown_once`.
- **Size:** a write's body over 64 MB, the largest recording's, or over `sources.max_file_mb` when that is more, answers
  `413`. What is over is read to the end and thrown away, up to 210 MB: a browser cut off while it sends sees a network
  that failed, never the `413`, and would send it again. A file is the body itself, never a multipart form, whose random
  boundary would make a resend another request.
- **A file of any size:** a write declared `@takes_file`, below its route's decorator, has no limit but the disk's.
  - The guard checks who asks, then streams the body to the disk; the route gets its path with `uploaded(request)`
    (`jess/api/uploads.py`), and it is deleted after the answer. A full disk answers `507` `disk_full`,
    at once when the disk has less than twice the length the request tells: a file is kept in its folder and in git.
  - Its idempotency key goes with the hash of what came.
- **Answers:** a write answers `Written`: the `change_set_id` it recorded, which Activity and
  `POST /api/activity/{id}/undo` take, its `summary`, which the app's undo line shows, and its `value`.
  `Written.of(done)` builds it from what `execute` returned.
- **The app's types** are generated from the routes and their models: after changing either, run
  `uv run scripts/api_client.py` ([front-end guide](frontend.md#the-api)). CI fails when they differ.

## Live updates

The app keeps one stream open, `GET /api/events` (tech §1.16): every change set writes an event in its own transaction,
through a database trigger, so a change from a route, a job or an undo reaches every open app with nothing to add to the
command or the job.

- `captures`, `sources`, `imports`, `script_repairs` and `item_work`, which change sets don't record, have triggers of
  their own.
- The event names the tables the change set wrote; the app refetches what reads them.
- A stream replays what a client missed from its `Last-Event-ID`, and says `reset` when it can't.
- The [as-built backend](../as-built/backend.md#live-updates) has the details.
- A run has a stream of its own, `GET /api/runs/{id}/events` ([chat](../as-built/chat.md#chats-and-turns)).
