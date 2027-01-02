# Connecting another agent

How to let Claude Code, or any other agent of yours, work with your tasks, projects and goals in Jess. What is built,
and how: [keys for your other agents](../as-built/agent-keys.md).

**On your tailnet only:** the agent must run on a device of your tailnet. One that runs in someone's cloud can't reach
Jess.

The examples use an invented address, `jess.example.ts.net`, and an invented key, `jess_example_key`. Put yours in their
place.

## Make a key

One for each agent, so you can see what each did and remove one alone. You choose:

- **what it may do:** read, add, update, and talk to Jess, which is off at first: with it, the agent can learn anything
  Jess knows in these spaces, and the core facts about you;
- **its spaces:** it sees nothing of the others;
- **its last day,** if it should end;
- **the most a month,** in dollars, that Jess's answers to it may cost;
- **whether you trust it.** Leave this off unless only your own words reach that agent: with it, what the agent adds is
  there at once, and Jess reads what it writes as yours.

In Jess, open Settings, Connections, and choose "Let another agent in". Once made, Jess shows the key and the
configuration to copy, for MCP and for the API. **The key is shown once:** copy it now. If you lose it, replace it from
its page in Connections, where you also see what the agent did lately and can remove it.

## By MCP

The address is `https://jess.example.ts.net/mcp`, over streamable HTTP. In Claude Code's `.mcp.json`, with the key in
the environment variable `JESS_KEY`:

```json
{
  "mcpServers": {
    "jess": {
      "type": "http",
      "url": "https://jess.example.ts.net/mcp",
      "headers": { "Authorization": "Bearer ${JESS_KEY}" }
    }
  }
}
```

Other clients take the same address and header, though some name the fields differently, or want the key itself in place
of `${JESS_KEY}`. Never commit a file that holds the key.

| Tool | What it does |
| --- | --- |
| `find_tasks` | finds tasks, projects and goals, by words, space, project, status or due date |
| `read_task` | reads one whole, with its notes and what depends on what |
| `add_task` | adds one |
| `update_task` | changes what it gives, and nothing else |
| `finish_task` | marks one done |
| `work_on_task` | says that it is working on one, with a link, until a time |
| `talk_to_jess` | asks Jess something or gives it work, and gets the answer |

An agent sees only the tools its key opens.

## By the API

Everything is under `https://jess.example.ts.net/api/agent`. Send the key as `Authorization: Bearer`, and with each
write an `Idempotency-Key`: a new one for each change, the same one to send that change again.

```sh
export JESS_KEY=jess_example_key

curl https://jess.example.ts.net/api/agent/items?text=invoice \
  -H "Authorization: Bearer $JESS_KEY"

curl https://jess.example.ts.net/api/agent/items \
  -H "Authorization: Bearer $JESS_KEY" \
  -H "Idempotency-Key: $(uuidgen)" \
  -H "Content-Type: application/json" \
  -d '{"title": "Fix the invoice export", "space": "Work"}'
```

`GET /api/agent` says what the key may do, and `GET /api/agent/openapi.json` describes every route.

## Talking to Jess

A key that may talk sends a message, and gets the answer in the same request when it comes within 45 seconds:

```sh
curl https://jess.example.ts.net/api/agent/messages \
  -H "Authorization: Bearer $JESS_KEY" \
  -H "Idempotency-Key: $(uuidgen)" \
  -H "Content-Type: application/json" \
  -d '{"text": "What did Northwind decide about the logo?"}'
```

Give the client 60 seconds. While `state` is `working` or `waiting_for_user`, ask again with
`GET /api/agent/messages/{message_id}`, or by MCP with `message_id` alone. To go on in the same chat, send its
`chat_id`.

What Jess would send or change outside waits for your yes, whatever the agent says: `asked` tells it that it waits, then
what came of it. You read these chats in Chats, under the agent's name, and can write in them.

## What waits for your yes

What an agent adds waits in the Inbox, on one card for each agent and space: "Keep what Claude Code added to Work?".
Nothing of it is planned before you keep it. With a key you trust, it is added at once.

What it changes or marks done applies at once, with any key that may update. It is all in Activity, where you can undo
it.

A key never answers a card, approves anything, reaches a secret, or changes a setting or a rule.

## When it is refused

| Answer | Why | What to do |
| --- | --- | --- |
| 400 | the write has no `Idempotency-Key` | send one |
| 401 | the key was removed, replaced or ended, or is mistyped | give the agent its new key |
| 403 | the key doesn't have this right, or the request comes from a web page of another site | change what the key may do |
| 409 `over_limit` | the key's limit a month, or yours for everything, is used up | raise it in Settings, or wait for next month |
| 404 | nothing of that id or no space of that name in the key's spaces, or an address no key opens, or this one doesn't, such as talking to Jess without that right | check the id, and the key's spaces |
| 409 | the item doesn't allow it now: something under it is open (`open_items`), its notes changed since they were read (`body_changed`), another agent is working on it (`agent_at_work`) | read `error` and `detail`, then read the item again |
| 422 | a field is wrong, or the `Idempotency-Key` was used for another request | read the answer; use a new one for each change |
| 429 | over 120 requests in a minute, by MCP and the API together | wait for the seconds in `Retry-After` |
| 503 | Jess is updating | try again shortly |

By MCP, 401 and 429 are the same. Any other refusal is the tool's answer, marked as an error, with the reason in words.
