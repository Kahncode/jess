# Jess — Features: Security and connectors (§18, §18b, §18c)

Part of the features spec. `§n` = features section, whichever file it is in; the [spec README](../README.md) maps sections to files and explains the other citations.

## 18. Security

- **Readers** handle untrusted content (email, web, imports) and can't act; they return structured reports.
- **Doers** get only the tools for one approved action and never see raw outside text.
- **Safety checker**: when Jess is about to do something that reaches someone else without asking, because you allowed it, a cheap decision model compares it with what you asked for. Any doubt becomes a card. It can only block, never approve, and doesn't run on what you see on a card anyway: there, you are the check (D121).
- **Confidentiality, as a general rule:** your private data is confidential by default. Anything going out (an email, a message, a shared document, a form, a web search) may only carry material meant for that recipient: what you wrote for it, the thread it answers, and what belongs to the same project or person. Code tracks where every piece of a draft came from; if it uses anything else (another client's project, personal notes in a work email), the approval card says so and the effect needs your yes, whatever its trust level. Nothing needs marking. It checks text Jess wrote that goes to someone else, so moving an event with guests to another time isn't checked, and changing its description is.
- **Is it really them?** (D133) Before anything goes to a person or a company, Jess checks that the address fits who you meant:
  - **It isn't the one you know:** you said Anna, and the address isn't one of Anna's, or is nearly the same as one you know (`bakerry.example` for `bakery.example`). The same for replies that would go somewhere else than to the sender, and for a bank account that isn't the one this payee had before.
  - **You have no address for them:** Jess looks at the address itself: whether the name and the domain fit the person and their company, a free mailbox for a company that has its own domain, a domain that imitates another, that is very new or that can't receive mail.
  - **Something is wrong:** the approval card carries a **large warning** that says what, with the two addresses one above the other and the difference marked when there is one to compare. It always asks, whatever you allowed. The buttons say what each does: "Send to the usual address", "Send to the new one anyway".
  - **Only new, nothing wrong:** one plain line, "You've never written to this address", so that the large warning stays rare enough to be read.
  - **An address found in a message is never added to a person by itself.** You confirm it once, then it is known. One you wrote to yourself is known too, unless it looks like another one you know (D146).
- **Secrets** only in the trusted core, in an encrypted vault built on a standard encryption library (no home-made crypto), like nod's. The vault's key never travels with the backups; you keep a copy in your recovery kit. Other data is backed up to your own trusted bucket without extra encryption. OAuth tokens held server-side; scripts never hold real keys (they get placeholders that are swapped for the real key only on the way to that key's approved websites); nothing secret inside sandboxes.
- **Jess always knows what secrets it holds** (an unencrypted inventory of names, what each is for and how to get it again, never the values). If the vault is ever lost or must be reset, Jess walks you through a reconnect checklist instead of you having to remember everything that was connected.
- Website logins filled by the server, never seen by the AI; where that fails, Jess hands over to you.
- **Outside words are marked, and stay marked.** The readers' reports, other people's event titles and what you paste reach a chat as someone else's words. The chat goes on as usual, with one limit: from then on, an action that reaches someone you haven't allowed by name always shows a card, whatever else you allowed (D120).
- **Prompt injection warning.** Outside text that seems to give Jess orders isn't used. A card with that title shows the passage and offers "Ignore it" first, then "Read it anyway". Emails that do it from people you've never written to share one card, once a day at most (D148). Spam isn't read at all.
- **Anything new is untrusted until declared otherwise:** every outside source Jess reads is listed in the technical spec, and a new tool or connector counts as outside content by default.
- **Helper runs are limited by design:** a helper started by Jess can never message you, sign in, pay, schedule anything or start further helpers.
- **Jess checks its own safety setup** at every start (a security self-check) and reports problems as a failure of something you depend on.
- Which AI providers may see your data is your choice, set in your model provider's settings.
- Jess works in its own environment, with its own accounts where free, and narrow delegated rights on yours where not.

## 18b. Connectors

- **Core, built in:** calendar and email, because the product depends on them. Google first; Microsoft 365 (and others) through the same interface later. Not married to any vendor.
- **Any MCP connector:** users add official MCP servers by URL (Notion, Slack, Linear, Todoist…) with OAuth. Per space, the user chooses which of its tools Jess may use. Config in Jess's database, tokens in the vault.
- **Any API** (D129): for a service with no MCP server, give Jess its address, a key in the secure field and its API description, or a link to its documentation. Jess turns it into a connection like any other: what it can read and do, reads on, actions set to ask, a test call.
- **No list to complete.** Jess ships few connectors of its own, only where the product depends on them. The rest are added by you, so a new service never waits for a release of Jess.
- **Gateways (Composio):** optional for services without a good official MCP; the connect card says plainly that a third party then holds your tokens and sees the traffic. Prefer official MCPs.
- **Web:** research goes through a search API plus page fetching, no browser. A browser is only for website actions. Datacenter IPs get blocked or challenged; Jess never bypasses CAPTCHAs and hands the step to you (live view of the paused browser in the app).
- Connectors are requested when a task needs them, with the exact rights shown in plain words.
- **Drive:** you choose what Jess sees: the files it makes and the folders you share with it (the default), or your whole Drive, to read or also to file things.
- **Your other agents** (D130): Claude Code or any other agent of yours can work with Jess's items, through an MCP server or the API, each with its own key. You choose per key: read, add, update, and which spaces. An agent can say it is working on something, so Jess knows. A key can never answer a card, approve, reach a secret or change a setting or a rule. What each one did is in Activity, and a key is revoked in one tap.
- **Connections screen:** a curated catalogue (logos, verified official endpoints) plus "add by address". Flow: pick → plain-language card (what it can read and do, which space) → official sign-in → tool picker with safe defaults (reads on, actions set to ask) → a test call → done. Each connection shows health (working, expiring, broken) with one-tap reconnect. Saying "connect my Linear" in chat opens the same card. It also manages the vault from its inventory: each connection shows its own secrets, and **Keys and logins** lists those that belong to no connection (the model provider's key, a website login, the backup bucket's key): name, what it is for, where it's used, last used, expiry, rotate or delete. Values are never shown.
- **Secrets UX:** never typed into chat. When an API key or login is needed, Jess opens a secure field rendered by the vault; the AI only learns "key saved for X". If you paste something that looks like a key into chat anyway, it is caught and removed before reaching the AI, and Jess offers to move it to the vault. A key in a known format is always removed; a string that only looks random gets a warning with "Send anyway" (D96). Logins can also be imported from a password manager.
- **Browser provider interface:** local browser in the sandbox, or a cloud browser service (Browserbase, Browser Use, or through Composio). The local browser goes out **direct from the server** (default) or **from your home connection** through a Tailscale exit node on your own computer: free, no third party, sites see your home IP. Per-site rules choose the route; if your computer is off, Jess waits for it by default (or falls back, as you set).
- **Tools settings page:** one place for Jess's built-in tools (web search, page fetch, browser, speech to text): for each, the provider, the network route, what happens when it fails, health and monthly cost, with links to its key in the vault. What each tool may do without asking stays in Trust (one ladder); connected apps stay in Connections.

## 18c. Setting things up outside Jess

Some things only you can do, on someone else's site: make a Google app, a key, a storage bucket. Jess helps the same way everywhere.

- **Jess does what it can first.** You get steps only for what it can't do itself.
- **Short written steps, on the page where you need them.** Each has one action, a link to the exact page in its sentence, what to copy there and what to bring back. They say what to make, not where each button is, so they survive a redesign. No screenshots: they go out of date.
- **Jess tests the result** wherever it can. When something is missing, it names the step to go back to and opens the right page.
- **"Help me with this"** is on every guide. It opens a chat that knows the guide, your step and what the last test found. Say what you see, or send your own screenshot; Jess explains and tests again. Keys go in the guide's own fields, never in the chat, and Jess reminds you to hide them in a screenshot.
- Without a model, the written steps stand on their own. That is why models come early in onboarding (§4b).
