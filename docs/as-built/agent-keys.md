# Keys for your other agents

Claude Code, or any other agent of yours, finds, adds and updates Jess's items with a key of its own, by MCP or the API. The target: [tech §1.20](../spec/technical/01-backbone.md), [features §18b](../spec/features/07-security-and-connectors.md), [D130](../spec/decisions.md). In the API and in Settings, Connections. Migration 0102. How to connect one: [the guide](../guides/connecting-an-agent.md). Its screens: [front end](frontend.md). Not yet: talking to Jess (`talk`, D183, #407).

| Where | What |
| --- | --- |
| [jess/api/agents.py](../../jess/api/agents.py) | `/api/agents`: the keys, as you manage them |
| [jess/api/agent_guard.py](../../jess/api/agent_guard.py), [agent_limit.py](../../jess/api/agent_limit.py) | the guard of a request with a key, and how often one may ask |
| [jess/api/agent_items.py](../../jess/api/agent_items.py) | `/api/agent`: what a key opens by the API |
| [jess/api/agent_mcp.py](../../jess/api/agent_mcp.py), [agent_tools.py](../../jess/api/agent_tools.py) | `/mcp`, and its tools |
| [jess/commands/agent_keys/](../../jess/commands/agent_keys/__init__.py), [jess/commands/actors.py](../../jess/commands/actors.py) | the commands and what they answer, and which of them a key's rights open |
| [jess/db/agent.py](../../jess/db/agent.py), [agent_models.py](../../jess/db/agent_models.py) | the transaction that acts for an agent, and the tables `agent_keys`, `agent_tokens` and `agent_notes` |

## A key

- **What it holds:** a name, its rights (read, add, update: at least one), its spaces, whether you trust it (no, unless you say so), and its last day, if it ends. It stops when that day ends where you are.
- **Its secret** starts with `jess_`. Only its SHA-256 is kept, in `agent_tokens`, apart from the key: no change set records it, so no undo brings an old one back. `POST /api/agents` and `POST /api/agents/{id}/replace` answer it once, with the addresses to use. The same request sent again answers 409 `shown_once`.
- **Replaced or removed:** the secret before opens nothing from the next request on. Neither can be undone. A removed key keeps its row, for its name in Activity. What it added still waits for your answer, and what it said it was working on goes.
- **Changed:** `PATCH /api/agents/{id}` takes effect at the next request, and can be undone.
- **What it did:** `GET /api/agents/{id}` has its last ten entries, and `GET /api/activity?agent_key_id=` all of them. The actor is `agent`, with the key's name. You can undo what it did; it can undo nothing.

## What it reaches

**An allowlist:** a route opens to a key only when it is marked `@open_to_agents`, with the right it needs. Any other address under `/api` answers 404 to a key, as one that doesn't exist. A request with a key never uses the session's cookie, and a session opens none of the marked routes.

| Right | API, under `/api/agent` | Tool of `/mcp` |
| --- | --- | --- |
| any | `GET` of `/api/agent` itself: the key's name, rights and spaces, and `/openapi.json`, these routes alone | in the server's instructions |
| read | `GET /items`, `GET /items/{id}` | `find_tasks`, `read_task` |
| add | `POST /items` | `add_task` |
| update | `PATCH /items/{id}` | `update_task` |
| update | `POST /items/{id}/done` | `finish_task` |
| update | `PUT` and `DELETE /items/{id}/working` | `work_on_task` |

Both answer from the same code. An item comes with its notes, its parent, what is under it and what must be done before and after it, and nothing about people or places. `/mcp` keeps no session: each request asks for the key again, and so does each tool call, in its own transaction. A key sees only the tools its rights open.

**Two narrowings,** whatever code runs in an agent's transaction (`enter_as_agent`):

- **The database** shows it only the items of the key's spaces: a restrictive policy on `items`, `agent_spaces`, reads the transaction setting `jess.agent_spaces`. An item elsewhere doesn't exist for it, and a link to one isn't shown, nor removed. A key whose spaces are all gone reaches none. The policy is on `items` alone: other tables are closed by the allowlist.
- **The command layer** takes only commands whose `agents_right` is one of the key's rights, with the key as their actor. All others, and every undo, are refused with 403 `not_for_agents`. The one exception is Jess's own card about what was added, raised as Jess.

A key that may not read gets no summary of what it did, and a refusal that would quote an item doesn't say why.

## Writes

- **Once:** each write by the API needs an `Idempotency-Key`, and each tool that writes takes `once`. They are kept per key, so one agent can't replay another's, nor yours. A write's body is 1 MB at most.
- **Whose words:** what a key you don't trust writes is someone else's words. What it adds is `tainted`, and each of its change sets is marked `outside`, so [an item it wrote in](outside-words.md) is read as such, the link of its work included. Trusting the key later doesn't change what it wrote before.
- **What it adds waits for your yes,** unless you trust the key: the item is a candidate, which no plan places. It may have a priority, unlike other candidates that aren't yours. One card for each agent and space (`agents.added`) lists all that waits there. Keep takes what the card listed, but what you left out; Leave out drops it all. Adding more changes the card, so an answer to the one before is refused. The card closes when nothing waits any more. Opening again one that was dropped or done is your yes too, unless an agent does it: then its card asks again.
- **What it changes applies at once,** trusted or not: title, status (not started or in progress), priority, due date, estimate, notes, what comes before it, and done. New notes name the version they started from, or are refused if they changed since (409 `body_changed`).

## Working on it

An agent says that it is at work on an item, with a link if it has one, for 60 minutes unless it says otherwise, and 7 days at most (`agent_notes`, one for each item). Saying it again moves the end. Another agent is refused meanwhile (409 `agent_at_work`), and so is an item that is closed. It lapses by itself.

`GET /api/items/{id}` shows it as `agent_at_work`, and the item's page says it. Until it lapses, Jess leaves the item alone in two ways: it doesn't split it, asked or by itself, and a chat can't hand over work that names it by its id. Nothing else stops: Jess still plans the item, and can change it when you ask.

## The limit

120 requests a minute for each key, by the API and MCP together (`agents.requests_per_minute`). Past it, 429 with `Retry-After`. It is counted in the API's memory, so a restart starts it again.

## Tests

`tests/test_agent_keys.py` holds the keys and what they write, `tests/test_agent_reach.py` every route and tool a key can reach, and `tests/test_agent_mcp.py` the MCP server. The app's are named with [its screens](frontend.md).
