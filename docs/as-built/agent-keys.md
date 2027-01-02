# Keys for your other agents

Claude Code, or any other agent of yours, finds, adds and updates Jess's items with a key of its own, by MCP or the API.
The target: [tech §1.20](../spec/technical/08-interface-and-checks.md),
[features §18b](../spec/features/07-security-and-connectors.md), [D130](../spec/decisions/d101-d150.md). In the API and
in Settings, Connections. Migrations 0103 and 0106. How to connect one: [the guide](../guides/connecting-an-agent.md).
Its screens: [front end](web-connections.md#your-other-agents).

| Where | What |
| --- | --- |
| [jess/api/agents.py](../../jess/api/agents.py) | `/api/agents`: the keys, as you manage them |
| [jess/api/agent_guard.py](../../jess/api/agent_guard.py), [agent_limit.py](../../jess/api/agent_limit.py) | the guard of a request with a key, and how often one may ask |
| [jess/api/agent_items.py](../../jess/api/agent_items.py) | `/api/agent`: what a key opens by the API |
| [jess/chat/agents.py](../../jess/chat/agents.py), [jess/tools/for_agents.py](../../jess/tools/for_agents.py) | [talking to Jess](#talking-to-jess): a message, its answer, and what Jess does as the key |
| [jess/api/agent_mcp.py](../../jess/api/agent_mcp.py), [agent_tools.py](../../jess/api/agent_tools.py) | `/mcp`, and its tools |
| [jess/commands/agent_keys/](../../jess/commands/agent_keys/__init__.py), [jess/commands/actors.py](../../jess/commands/actors.py) | the commands and what they answer, and which of them a key's rights open |
| [jess/db/agent.py](../../jess/db/agent.py), [agent_models.py](../../jess/db/agent_models.py) | the transaction that acts for an agent, and the tables `agent_keys`, `agent_tokens` and `agent_notes` |

## A key

- **What it holds:** a name, its rights (read, add, update: at least one; and talk, off by default, which needs read),
  its spaces, whether you trust it (no, unless you say so), its last day, if it ends, and the most it may cost a month,
  if you set it. It stops when that day ends where you are.
- **Its secret** starts with `jess_`. Only its SHA-256 is kept, in `agent_tokens`, apart from the key: no change set
  records it, so no undo brings an old one back. `POST /api/agents` and `POST /api/agents/{id}/replace` answer it once,
  with the addresses to use. The same request sent again answers 409 `shown_once`.
- **Replaced or removed:** the secret before opens nothing from the next request on. Neither can be undone. A removed
  key keeps its row, for its name in Activity. What it added still waits for your answer, and what it said it was
  working on goes.
- **Changed:** `PATCH /api/agents/{id}` takes effect at the next request, and can be undone.
- **What it did:** `GET /api/agents/{id}` has the last ten, what it asked Jess in [its chats](#talking-to-jess)
  included, and `GET /api/activity?agent_key_id=` all the changes it made: a message to Jess is not an entry of
  Activity. The actor is `agent`, with the key's name. You can undo what it did; it can undo nothing.

## What it reaches

**An allowlist:** a route opens to a key only when it is marked `@open_to_agents`, with the right it needs. Any other
address under `/api` answers 404 to a key, as one that doesn't exist. A request with a key never uses the session's
cookie, and a session opens none of the marked routes.

| Right | API, under `/api/agent` | Tool of `/mcp` |
| --- | --- | --- |
| any | `GET` of `/api/agent` itself: the key's name, rights and spaces, and `/openapi.json`, these routes alone | in the server's instructions |
| read | `GET /items`, `GET /items/{id}` | `find_tasks`, `read_task` |
| add | `POST /items` | `add_task` |
| update | `PATCH /items/{id}` | `update_task` |
| update | `POST /items/{id}/done` | `finish_task` |
| update | `PUT` and `DELETE /items/{id}/working` | `work_on_task` |
| talk | `POST /messages`, `GET /messages/{id}` | `talk_to_jess` |

A key that may not talk finds neither: the routes answer 404, and `/openapi.json` leaves them out.

Both answer from the same code. An item comes with its notes, its parent, what is under it and what must be done before
and after it, and nothing about people or places. `/mcp` keeps no session: each request asks for the key again, and so
does each tool call, in its own transaction. A key sees only the tools its rights open.

**Two narrowings,** whatever code runs in an agent's transaction (`enter_as_agent`):

- **The database** shows it only what is in the key's spaces: restrictive policies, `agent_spaces`, read the transaction
  setting `jess.agent_spaces`. They are on `items`, `spaces`, `connections`, `mcp_servers`, `sources` and `captures`,
  and on the calendars, events, emails and drafts of the accounts. What is in no space is hidden. An item elsewhere
  doesn't exist for it, and a link to one isn't shown, nor removed. A key whose spaces are all gone reaches none. Other
  tables are closed by the allowlist, and in [its chats](#talking-to-jess) by the tools.
- **The command layer** takes only commands whose `agents_right` is one of the key's rights, with the key as their
  actor. All others, and every undo, are refused with 403 `not_for_agents`. The one exception is Jess's own card about
  what was added, raised as Jess.

A key that may not read gets no summary of what it did, and a refusal that would quote an item doesn't say why.

## Writes

- **Once:** each write by the API needs an `Idempotency-Key`, and each tool that writes takes `once`. They are kept per
  key, so one agent can't replay another's, nor yours. A write's body is 1 MB at most.
- **Whose words:** what a key you don't trust writes is someone else's words. What it adds is `tainted`, and each of its
  change sets is marked `outside`, so [an item it wrote in](outside-words.md) is read as such, the link of its work
  included. Trusting the key later doesn't change what it wrote before.
- **What it adds waits for your yes,** unless you trust the key: the item is a candidate, which no plan places. It may
  have a priority, unlike other candidates that aren't yours. One card for each agent and space (`agents.added`) lists
  all that waits there. Keep takes what the card listed, but what you left out; Leave out drops it all. Adding more
  changes the card, so an answer to the one before is refused. The card closes when nothing waits any more. Opening
  again one that was dropped or done is your yes too, unless an agent does it: then its card asks again.
- **What it changes applies at once,** trusted or not: title, status (not started or in progress), priority, due date,
  estimate, notes, what comes before it, and done. New notes name the version they started from, or are refused if they
  changed since (409 `body_changed`).

## Talking to Jess

With the right to talk (D183), an agent writes to Jess in chats of its own: `POST /api/agent/messages`, or the tool
`talk_to_jess`, with a `text`, and a `chat_id` to go on in one.

- **The answer:** the request waits for it, 45 seconds at most (`agents.answer_within_seconds`), then says `working`.
  Asking again with the `message_id`, or sending the same request again, waits once more. A message has one turn and one
  answer, however often it is asked for. `state` is `working`, `waiting_for_user` when Jess asked you a question,
  `answered`, or `failed` with `error` and `why`. The dates and amounts of the answer are plain text.
- **What waits for you:** `asked` lists each approval its message raised, with `waiting`, then what came of it: `yes`,
  `done`, `no`, `failed` or `uncertain`. When its target changed after your yes, or the yes got too old, the card that
  asks again takes the place of the first. The cards go to you alone, and name the agent.
- **Never you:** its messages have the author `agent`. [What allows an effect](effects.md), and what brings back one you
  declined, reads only yours, so each effect it asks for is a card unless a rule allows it, whatever it says you said.
  The model reads its words after a line, written by code, that says whose they are. An untrusted key's words taint the
  chat. Another service's key of a known format, or a [configuration of another assistant](services.md#finding-one), is
  taken out of them and kept nowhere.
- **One or the other:** a turn reads what the agent wrote or what you wrote, never both, and the oldest first. So what
  you ask for in its chat counts as yours, and what it asks for beside it doesn't.
- **What the chat reaches:** every transaction of its runs, those that answer you there too, shows
  [the key's spaces alone](#what-it-reaches), as they are at that moment.
  - Its tools are named one by one (`jess/tools/grants.py`): items, calendars and your events, mail, files, connected
    services, the web, and a question to you.
  - The brain, people, the days, labels, scripts, settings, rules and routines are in no space, so it has none of them,
    and an email it has Jess write takes nothing from the brain.
  - Core facts are in it, as in every run.
  - Long work isn't handed to the background there, and compacting such a chat keeps its summary only.
- **Tasks it asks Jess to add, change or finish** are done as the key, by its own rights: Jess gives a key nothing it
  doesn't have. What you ask for there is done as you.
- **Revoked:** once the key is removed, ended or may no longer talk, the turn at work for it is refused all it does
  next, and what it wrote and nobody read stays unread. What Jess had asked you for it is closed, and what you wrote
  meanwhile is answered. The chat stays, for you.
- **What it costs** counts for the key (`cost_entries.agent_key_id`), its sub-runs and checks included. Its limit a
  month is one of [your limits](models.md), on the key. Past it, or past the one for everything, a message is refused
  with 409 `over_limit`, and an answer under way fails with the same code. What you write goes on, in its chat too.

## Working on it

An agent says that it is at work on an item, with a link if it has one, for 60 minutes unless it says otherwise, and 7
days at most (`agent_notes`, one for each item). Saying it again moves the end. Another agent is refused meanwhile (409
`agent_at_work`), and so is an item that is closed. It lapses by itself.

`GET /api/items/{id}` shows it as `agent_at_work`, and the item's page says it. Until it lapses, Jess leaves the item
alone in three ways: it doesn't split it, asked or by itself, a chat can't hand over work that names it by its id, and
Jess doesn't [work on it](own-tasks.md#what-holds-it), even when the task is its own. Nothing else stops: Jess still
plans the item, and can change it when you ask.

## The limit

120 requests a minute for each key, by the API and MCP together (`agents.requests_per_minute`). Past it, 429 with
`Retry-After`. It is counted in the API's memory, so a restart starts it again.

## Tests

`tests/test_agent_keys.py` holds the keys and what they write, `tests/test_agent_reach.py` every route and tool a key
can reach, and `tests/test_agent_mcp.py` the MCP server. `tests/test_agent_talk.py` holds talking to Jess, and
`tests/test_agent_talk_security.py` that it never passes for you nor learns of another space. The app's are named with
[its screens](web-connections.md#your-other-agents).
