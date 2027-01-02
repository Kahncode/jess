# Jess — Features: Security and connectors (§18, §18b, §18c)

Part of the features spec. `§n` = features section, whichever file it is in; the [spec README](../README.md) maps
sections to files and explains the other citations.

## 18. Security

- **Readers** handle untrusted content (email, web, imports) and can't act; they return structured reports.
- **Doers** get only the tools for one approved action and never see raw outside text.
- **Safety checker**: when Jess is about to do something that reaches someone else without asking, because you allowed
  it, a cheap decision model compares it with what you asked for. Any doubt becomes a card. It can only block, never
  approve, and doesn't run on what you see on a card anyway: there, you are the check (D121).
- **Confidentiality, as a general rule:** your private data is confidential by default. Anything going out (an email, a
  message, a shared document, a form) may only carry material meant for that recipient: what you wrote for it, the
  thread it answers, and what belongs to the same project or person. Code tracks where every piece of a draft came from;
  if it uses anything else (another client's project, personal notes in a work email), the approval card says so and the
  effect needs your yes, whatever its trust level. Nothing needs marking. It checks text Jess wrote that goes to someone
  else, so moving an event with guests to another time isn't checked, and changing its description is.
- **Is it really them?** (D133) Before anything goes to a person or a company, Jess checks that the address fits who you
  meant:
  - **It isn't the one you know:** you said Anna, and the address isn't one of Anna's, or is nearly the same as one you
    know (`bakerry.example` for `bakery.example`). The same for replies that would go somewhere else than to the sender,
    and for a bank account that isn't the one this payee had before.
  - **You have no address for them:** Jess looks at the address itself: whether the name and the domain fit the person
    and their company, a free mailbox for a company that has its own domain, a domain that imitates another, that is
    very new or that can't receive mail.
  - **Something is wrong:** the approval card carries a **large warning** that says what, with the two addresses one
    above the other and the difference marked when there is one to compare. It always asks, whatever you allowed. The
    buttons say what each does: "Send to the usual address", "Send to the new one anyway".
  - **Only new, nothing wrong:** one plain line, "You've never written to this address", so that the large warning stays
    rare enough to be read.
  - **An address found in a message is never added to a person by itself.** You confirm it once, then it is known. One
    you wrote to yourself is known too, unless it looks like another one you know (D146).
- **Secrets** only in the trusted core, in an encrypted vault built on a standard encryption library (no home-made
  crypto), like nod's. The vault's key never travels with the backups; you keep a copy in your recovery kit. Other data
  is backed up to your own trusted bucket without extra encryption. OAuth tokens held server-side; scripts never hold
  real keys (they get placeholders that are swapped for the real key only on the way to that key's approved websites);
  nothing secret inside sandboxes.
- **Jess always knows what secrets it holds** (an unencrypted inventory of names, what each is for and how to get it
  again, never the values). If the vault is ever lost or must be reset, Jess walks you through a reconnect checklist
  instead of you having to remember everything that was connected.
- Website logins filled by the server, never seen by the AI; where that fails, Jess hands over to you.
- **Outside words are marked, and stay marked.** The readers' reports, other people's event titles and what you paste
  reach a chat as someone else's words. The chat goes on as usual, with one limit: from then on, an action that reaches
  someone you haven't allowed by name always shows a card, whatever else you allowed (D120).
- **Prompt injection warning.** Outside text that seems to give Jess orders isn't used. A card with that title shows the
  passage and offers "Ignore it" first, then "Read it anyway". Emails that do it from people you've never written to
  share one card, once a day at most (D148). Spam isn't read at all.
- **Anything new is untrusted until declared otherwise:** every outside source Jess reads is listed in the technical
  spec, and a new tool or connector counts as outside content by default.
- **Helper runs are limited by design:** a helper started by Jess can never message you, sign in, pay, schedule anything
  or start further helpers.
- **Jess checks its own safety setup** at every start (a security self-check) and reports problems as a failure of
  something you depend on.
- Which AI providers may see your data is your choice, set in your model provider's settings.
- Jess works in its own environment, with its own accounts where free, and narrow delegated rights on yours where not.

## 18b. Connectors

- **Core, built in:** calendar and email, because the product depends on them. Google first; Microsoft 365 (and others)
  through the same interface later. Not married to any vendor.
- **Any MCP server** (D182): anything that works in other assistants works here. One on the web is added by its address;
  one that runs on your own machine runs in Jess's sandbox instead, from the same configuration you would paste
  elsewhere. Per space, you choose which of its tools Jess may use. A server that needs your own computer's files or
  apps can't work, and Jess says so.
- **Any API** (D129): for a service with no MCP server, give Jess its address, a key in the secure field and its API
  description, or a link to its documentation. Jess turns it into a connection like any other: what it can read and do,
  reads on, actions set to ask, a test call.
- **No list in the code** (D179). Jess ships few connectors of its own, only where the product depends on them. It has
  no catalogue, since services change every week. Say "connect my Linear", or that you want something that can do X, and
  Jess looks up on the spot how it connects today, from the service's own pages, and shows you the address and where it
  found it before anything is connected. Jess can recommend one too, always from what it finds that day, with its
  reasons and sources.
- **Gateways** that give access to many services at once are connections like any other. The connect card says that a
  third party then holds your sign-ins and sees the traffic.
- **Searching the web** (D180, D181): Jess searches when it helps, for your question, for research or before a task, and
  never asks first. It searches by itself, from where it runs, with no key, no account and no cost. A connection that
  can search, or your model provider, can do it instead if you choose so. Every answer names its pages.
- **Reading pages:** Jess reads pages itself, at no cost too. It only opens an address it was given: by you, in a result
  or on a page. A page that refuses is said to be unread, never guessed.
- **From your home connection** (D181): sites and search engines often refuse a server. Jess is in your tailnet already,
  so a computer at home can pass its web traffic on. A rule you paste in Tailscale keeps Jess away from your own devices
  (D191): the setup tries it before the route is turned on, Jess checks it again by itself, and says so if it no longer
  holds. Jess suggests it once in the onboarding, and once more the first time it is refused; until then, and when that
  computer is off, it goes out from the server.
- **A browser is only for website actions.** Jess never bypasses CAPTCHAs and hands the step to you (live view of the
  paused browser in the app).
- Connectors are requested when a task needs them, with the exact rights shown in plain words.
- **Drive:** you choose what Jess sees: nothing but the files it makes (the default), also the notes Google Meet writes,
  the folders you pick, or your whole Drive; each to read, or also to file things. Google can't limit an app to folders,
  so Jess's own vault does, and the screen says so. You give a folder by its link, so Jess never sees the names of the
  others (D192). Drive is searched where it is: Jess never copies it.
- **After every meeting:** ask for it, and Jess goes through the notes once they are there, whichever connection has
  them: a file in Drive, or a note-taking app (§5b).
- **Your other agents** (D130): Claude Code or any other agent of yours can work with Jess's items, through an MCP
  server or the API, each with its own key. You choose per key: read, add, update, and which spaces. An agent can say it
  is working on something, so Jess knows. A key can never answer a card, approve, reach a secret or change a setting or
  a rule. What each one did is in Activity, and a key is revoked in one tap.
- **An agent can also talk to Jess** (D183), if its key allows it, which is off at first: it writes in a chat of its
  own, that you can read, and Jess answers and does what it asks. Its words are never yours: what reaches someone else
  asks you, and what only changes Jess's own things follows what you allowed Jess to do alone. Within its spaces it can
  learn what Jess knows.
- **Connections screen:** your connections, and one field to add another: its name, its address or its configuration.
  Flow: what Jess found (the address, who runs it, where it found it, with a warning when that isn't on the service's
  own site or the site is very new) → which space, what it can read and do → sign-in on their site, or a key in the
  secure field → tool picker with safe defaults (reads on, actions set to ask) → a test call → done. In a chat, the same
  steps come as a card. Each connection shows health (working, expiring, broken) with one-tap reconnect. It also manages
  the vault from its inventory: each connection shows its own secrets, and **Keys and logins** lists those that belong
  to no connection (the model provider's key, a website login, the backup bucket's key): name, what it is for, where
  it's used, last used, expiry, rotate or delete. Values are never shown.
- **Secrets UX:** never typed into chat. When an API key or login is needed, Jess opens a secure field rendered by the
  vault; the AI only learns "key saved for X". If you paste something that looks like a key into chat anyway, it is
  caught and removed before reaching the AI, and Jess offers to move it to the vault. A key in a known format is always
  removed; a string that only looks random gets a warning with "Send anyway" (D96). Logins can also be imported from a
  password manager.
- **Browser provider interface:** local browser in the sandbox, or a cloud browser service. The local browser goes out
  **direct from the server** (default) or **from your home connection** through a Tailscale exit node on your own
  computer: free, no third party, sites see your home IP. Per-site rules choose the route; if your computer is off, Jess
  waits for it by default (or falls back, as you set). Pages Jess only reads go through your home as soon as it is set
  up, and never wait for it (D181).
- **Tools settings page:** one place for Jess's built-in tools (web search, reading pages, browser, speech to text): for
  each, what does it, the network route, what happens when it fails, health and monthly cost, with links to its key in
  the vault. What each tool may do without asking stays in Trust (one ladder); connected apps stay in Connections.

## 18c. Setting things up outside Jess

Some things only you can do, on someone else's site: make a Google app, a key, a storage bucket. Jess helps the same way
everywhere.

- **Jess does what it can first.** You get steps only for what it can't do itself.
- **Short written steps, on the page where you need them.** Each has one action, a link to the exact page in its
  sentence, what to copy there and what to bring back. They say what to make, not where each button is, so they survive
  a redesign. No screenshots: they go out of date.
- **Jess tests the result** wherever it can. When something is missing, it names the step to go back to and opens the
  right page.
- **"Help me with this"** is on every guide. It opens a chat that knows the guide, your step and what the last test
  found. Say what you see, or send your own screenshot; Jess explains and tests again. Keys go in the guide's own
  fields, never in the chat, and Jess reminds you to hide them in a screenshot.
- Without a model, the written steps stand on their own. That is why models come early in onboarding (§4b).
