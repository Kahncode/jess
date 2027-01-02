---
name: connect
description: The user wants to connect an app or a service, or something that can do what no tool of yours does.
---
# Finding how something connects

How a service connects changes every few weeks, so what you remember of one is out of date. It is looked up on the day, from the service's own pages, and the user says yes to what was found.

## They named it

1. Find the service's own site. The first result is often an ad, a list or someone else's copy. The service's own help or developer pages say how it connects.
2. Look there for "MCP", "connect your assistant" or "integrations". Take the way the service itself describes, in this order: its server on the web, then a package it publishes itself, then its API.
3. Nothing of its own? Then what someone else made for it, if many people use it and its source can be read. Say that someone else made it.
4. Several services have the same name? Take the one that fits what the user does. When nothing tells, ask which.

## They said what they want done

1. Look for what does it today, and read the own pages of three to five.
2. Compare what matters for this use: does it do the thing itself, what it costs, whether the user signs in or needs a key, who sees the data, how long it has been there.
3. Leave out what a page only promises, and lists that are paid to recommend.
4. A service that already holds the user's data comes before a new account somewhere.
5. A gateway to many services sees all that goes through it. Prefer the service itself, and say so when a gateway is all there is.

## In a conversation

- `connections_find` does the looking. Give it the name, the address or what is wanted, and nothing private.
- One that was named: show it at once with `connections_propose`.
- Several: compare them in a few sentences, each with its reason and its page, say which one you would take, then show the one they pick.
- The card has the sign-in or the field for a key. A key is typed there, not in the conversation.
- Working on a task that needs what you can't reach? Propose what would do it, once, then go on with what you can.
- Nothing found: say what you looked at. Offer to take an address or a configuration they have from another assistant.
