# Jess — Technical spec §5: Connectors

Part of the technical spec; see [00-overview.md](00-overview.md) for the file map and glossary. `§n` = technical spec section; [features §n] and [user-c §n] are explained in the [spec README](../README.md).

## 5. Connectors (agreed, first pass)

### 5.1 Google: the built-in core connector
Built in, because the product depends on it [features §18b], and reached through **Google's REST APIs only** (D67). Jess's code calls them through the broker; the user doesn't add them as a connector. Several Google accounts, each attached to a space (which account acts for which items); **all their calendars always feed the combined busy view** (§2.3).

**One interface, one adapter.** The rest of Jess uses its own typed interfaces for calendars, mail, files and contacts, with its own types. Only the Google adapter knows Google's addresses, fields, sync tokens and errors, and an import rule checked in CI keeps other code from importing its internals. Another provider, or another way to reach Google, is another adapter behind the same interfaces, and the same contract tests run against each.

| Service | Access |
|---|---|
| Gmail | Read all mail; labels; drafts. Sending only through the broker's grant check |
| Calendar | Read every calendar; write the Jess calendar and travel blocks on your main calendar by itself, and other events on calendars you own as an effect (§1.5) |
| Drive | Your choice: files Jess creates plus folders you share with it (default), or all of it, read-only or with writing [features §18b]. Whatever the choice, files others own or shared are untrusted (§1.3), and deleting and sharing are effects |
| Contacts | Read only |
| Maps | Routes and places (§3.7) |

**Mail scopes:**
- **Always:** `gmail.readonly`, `gmail.labels` and `gmail.drafts`, which can change and delete a draft too (D142). No send method lists `gmail.drafts` in Google's API definition of 14/12/26, though its description says "send": to be tested on a real account. `gmail.drafts.create`, tested on 23/12/26, can't send but can't change a draft either.
- **Sending, if turned on:** `gmail.send`.
- **Labelling and archiving, if turned on:** `gmail.messages.modify`, which no send method lists either: to be tested too.
- Turning one on later is a new sign-in at Google, for that permission alone (D141).
- Either way the broker blocks `messages.send` and `drafts.send` without a grant, so drafts-only holds whatever the token allows.

**OAuth clients (guided setup, no app registration with Google):**
- **Personal accounts:** a Personal app for each account, created while signed in as it (D69). Only that account can use it.
- **Workspace accounts:** an Internal app in that Workspace's own Cloud project. An admin may have to allow it.
- **Web clients**, redirecting to Jess's `ts.net` address. Google accepts it although it isn't public.
- **Permissions are asked for in one sign-in,** for what you left on: calendars, contacts and mail (D147). Turning something on later asks for that alone. You can untick some at Google, so Jess compares what was granted with what it asked for, and names what won't work.
- **Which account it is:** Jess also asks for the account's id (`openid`), which gives no name, address or data. It never changes, unlike the address, so a connection is tied to it.
- Setup is a guide (§5.6), once per account, and ends with test calls. A Google API that isn't switched on in the project (`SERVICE_DISABLED`) is told apart from a refusal, with a link that opens the right page in the right project.

**Maps key:** places and routes need an API key of the user's own, from a Google project with billing turned on. It is optional, kept in the vault, and usable only for the Maps hosts. Without it, an address is kept as typed and no travel time is worked out. Of a place picked from Google Maps, only its ID and your words are stored; its name and address are asked again when they are shown, and "Google Maps" is written beside them, as its terms ask (D103).

**A sign-in that ends deletes nothing.** The connection is marked broken, its mirrored events stay as last read, and planning stops (§2.3). Signing in again continues from the saved sync token, or from a full read compared with the mirror if Google refuses the token. Signing in with another account than the connection's is refused.

**Finding the Jess calendar again:** Jess keeps the calendar's id, also after the account is removed, and writes a marker with the instance's id in the calendar's description. On every connection it looks for the id, then for the marker. The name is never enough, since you can rename the calendar or have another of that name: a calendar only called "Jess", or marked by another instance, is used only after you say so. A new one is created only when none is found.

**Removing an account** is a separate, confirmed action. It deletes the sign-in, the client and the mirrored events, which one read brings back. Tasks, planned times and links to events (by Google's ids) stay, so connecting the account again restores everything. Its events and the Jess calendar stay in Google. If it held the Jess calendar, Jess asks which account gets a new one, or waits for this one to come back.

**Email:**
- **Jess reads all your mail** without tagging: triage, suggested actions, drafted replies in your voice [features §14].
- **Labels are for delegation only:** "Jess: manage" (Jess owns the thread and drafts replies; sending follows the trust ladder) and "Jess: follow" (watch for replies, chase when due). An optional "Jess" label turns a thread into a task.
- New mail found by polling the Gmail history (§1.9). Spam and Trash are never read.
- **Sorting:** the `classifier` role, every 15 minutes, given your corrections: those for this sender first, then the closest. An account just connected starts with its last 14 days.
- **What Jess keeps of an email** is its ids, people, subject, date and what came of it; the text is read from Gmail again when needed.
- **People from mail** (D146): the headers of what you sent, as far back as you chose, read by code in the background, resuming where it stopped. Automatic senders are told by their headers (`List-Unsubscribe`, `Auto-Submitted`) and no-reply addresses.
- **How you write** (D145): a file of the data repository, edited like the working agreement (§2.6). Code picks the parts for a draft, by channel, account and who it is for. The interview is a chat with its own prompt; it proposes the page's text, which your tap saves. A draft also gets your last emails to that same person, never to someone else, so nothing of another client reaches it.
- Mail ingested as a source (§2.9) is linked, not copied, attachments included.

**Calendar guests (D39):** adding, changing or removing guests is an effect like a send: it needs an approval grant or a standing policy (§1.5), and asks by default. The broker refuses a call that touches guests without one, and every event write states whether guests are emailed, because Google's default is to email them.

**Calendar writes:**
- **Never over your own edit:** a change or deletion carries the event's etag, and Google refuses it if the event has changed since Jess read it. Jess then re-reads and replans.
- **Marked as Jess's:** each event Jess creates carries its item's id in a private property, so an event whose write was cut short is found at the next sync.
- **The broker limits where:** writes go only to the Jess calendar, which Jess creates at setup, and on the main calendar only to events Jess created. Any other event on a calendar you own is an effect: `secrets` sends it only with a grant or a trust rule for that exact change (D119). Google has no permission that narrow. An event others organise can't be changed. When an event has guests, the write says they are emailed, and so does the card. `secrets` finds out for itself which calendar and whose event it is (D80).

### 5.2 MCP connectors
- Pydantic AI's MCP client over streamable HTTP. OAuth handled by the Connections screen; tokens in the vault; the broker injects them.
- Tool picker with safe defaults: reads on, actions set to ask [features §18b].
- **Tool descriptions are pinned at connect time.** If a server later changes a tool's description or adds tools, Jess asks before using them (tested in CI, §1.17; Hermes accepts changes silently).
- **Trust level per connector:** *your own data* (results don't taint the run) or *mixed / outside content*, e.g. a shared workspace holding other people's text (results are untrusted and taint the run). Default untrusted; you choose when connecting.
- **Stdio MCP servers** (the exception, §1.5) run in the sandbox with an allowlisted environment, never the full one.
- **Composio** is available for services without a good official MCP; its card says traffic and tokens go through Composio.
- **Source storage per connector** (§2.9): link or copy, chosen on the connect card. Meeting-note tools such as Granola default to copy.

### 5.3 Slack
- **One Slack app per workspace, created by you from a manifest Jess provides** (paste manifest, install, paste two tokens into a secure field; about 2 minutes). Unavoidable for self-hosting; as far as we know Hermes works the same way.
- Self-created apps count as internal customer-built apps, so Slack's reduced rate limits for apps distributed outside its Marketplace don't apply.
- Socket Mode; each workspace attached to a space; DMs and threads map to chats; decision cards as Slack messages (same schemas as the app, §1.16); Jess only posts where you asked [features §22].
- Messages from other people are untrusted content (§1.3).
- Workspaces you don't administer need an admin to approve the app.

### 5.4 Web search and fetch
- **Provider interface; you choose at onboarding with your own key.** Suggested default: a provider that does search and clean page fetching in one API (Firecrawl or Tavily), since fetching pages ourselves from a datacenter IP is often blocked. Alternatives: Brave (own index), Exa (meaning-based search).
- Calls go out from the sandbox through `egress`, under the researcher's external policy, with the provider key as a placeholder (§1.4); queries pass the confidentiality check (§1.5).
- **Fetching through the home route (option):** the researcher can fetch pages itself through the home route (§5.5), so you can use a search-only provider (or a cheaper plan) and skip a paid fetch provider. Search itself still needs a search API. Set in Settings → Tools.

### 5.5 Browser (website actions only)
- **Provider interface:**
  1. **Local Playwright in the sandbox:** default, free. Its traffic leaves through one of two routes (below).
  2. **Cloud browser:** Browserbase, Browser Use, or through Composio if you already use it (simplest setup). Logins typed there pass through the provider's browser.
- **Network routes for the local browser** (chosen in Settings → Tools, with per-site rules):
  - **Direct (default):** out through `egress` from the VPS. Free, but sites see a datacenter IP and some block or challenge it.
  - **Home, through a Tailscale exit node (fully supported, opt in):** the browser still runs in the VPS sandbox, with the same isolation and the same live view; only its traffic leaves from your home connection, so sites see your residential IP. Free, and no third party sees the session. Replaces the earlier \"machine at home, later\" option.
- **How the home route works:**
  - A **`home-exit` container** (official Tailscale image, userspace networking, its own tailnet node tagged `tag:jess-exit`) uses your home computer as its exit node and offers a local HTTP/SOCKS5 proxy (`--outbound-http-proxy-listen` / `--socks5-server`). Only `egress` can reach it.
  - **Only runs on the home route use it.** `egress` forwards such a run's requests to `home-exit`; everything else (models, Google, MCP, backups, heartbeat) stays direct, so Jess never depends on your computer being on. The VPS itself never uses the exit node.
  - **No path into your home network:** `egress` applies the run's policy and SSRF guard before forwarding, so private, tailnet and link-local addresses are refused; the Tailscale ACL gives `tag:jess-exit` only `autogroup:internet` and no other tailnet device; LAN access through the exit node stays off.
  - **One route per browser session:** a session never switches route mid-way (an IP change mid-login can lock an account); a fallback starts a fresh session.
  - **When the home computer is off** (setting): *wait* (default: the run parks with a \"home computer offline\" card and resumes when it's back), *fall back to direct*, or *fall back to the cloud browser*.
  - **Per-site rules:** host pattern → route (e.g. your bank and shops always home, everything else direct). Stored as rows; editable in Settings → Tools.
  - **Health:** a connection row showing exit node online, the public IP seen through the route (must differ from the VPS's; the last known home IP is shown), last used. A failed check follows the one-alert-per-incident rule (§3.1).
  - **Setup (one card):** turn on \"Run as exit node\" on your computer (Windows: Tailscale tray menu) and approve it in the Tailscale admin console; paste a single-use, tagged, pre-approved auth key for `home-exit` into a secure field; pick the exit node from a list; a test call shows the public IP. After joining, `home-exit` keeps only its node state in its own folder (`state/home-exit/`); the auth key is not kept.
  - **Self-check** (§1.18): `home-exit` reachable only from `egress`; from it, another tailnet address is unreachable; the route's public IP isn't the VPS's.
- **No CAPTCHA solving** [features §18b]: providers' automatic solving is turned off. A CAPTCHA means a human must do the step; solving services break most sites' terms, and Jess logs in as you, so flagged bot behaviour could restrict your real accounts.
- **Handoff to you:** Jess pauses and sends a "Needs you" notification ("Site X wants a human check, 1 step"). Tapping opens the **live view** of the paused session in the Jess app, streamed over the tailnet (or the provider's live-view link). You do the step and tap Done; Jess continues. **Fallback:** Jess prepares everything (link, filled details, what to click), you do the step on your own device and tap Done.
- Website logins are filled by `secrets`, matched to the exact page origin, never seen by the model; the model only gets the page after entry, with the values masked [features §18].

### 5.6 Setup guides
Everything you set up outside Jess uses one guide (D70) [features §18c].
- **A guide is a typed definition in the code**, fixed in the release: its steps, each with a title, a line, a link, the values to copy and the fields to fill, then its test. A link or value may be computed (Jess's own address, the page in the right Google project).
- **The test returns typed results, never text from the provider.** Each failure names the step that fixes it. A guide with no test says so in code.
- **One component draws every guide**, in onboarding and in Settings. A test fails when a guide holds an image, or when a screen links to instructions in a code host.
- **Help me with this** opens an ordinary chat. Code gives it the guide's definition, the current step, the last test's typed results and the values that aren't secret. It has one extra tool: run this guide's test again. The secret fields stay in the guide, so a key never passes through the chat; a pasted one is caught [features §18b].
- A screenshot you send there is outside content: it taints the chat (§1.3), which can still explain and test.
- The button is shown only when the `chat` role has a working model.

### 5.7 WhatsApp and LinkedIn
- **One messages interface, several adapters** (D131), as for calendars (§5.1): list threads, read, send, know what is new. The rest of Jess doesn't know which one is used, and you can connect more than one.
  - **WhatsApp bridge:** Baileys, in its own optional container `whatsapp-bridge`, linked as a device by QR code. The link's keys stay in that container's own folder; it reaches only WhatsApp's servers. Free, unofficial.
  - **Unipile:** WhatsApp and LinkedIn, by API with your key. Paid, and a third party sees the messages.
  - **LinkedIn directly:** no official API to read and send personal messages was found (25/12/26). To test: LinkedIn's data-access API for members in the EU, which may allow reading.
- **Sending goes through `secrets`**, which alone can reach the bridge and checks the grant as for mail (§1.5). The card shows the account, the recipient and the exact text.
- **Kept safe for the account:** no message to several people at once, no first message to a stranger without a card, and a limit on messages an hour, in code.
- Messages are untrusted content (§1.3), and are copied as sources only for the threads you choose (§2.9).
- **The connect card states the risk** before the QR code, and a connection WhatsApp ends is a broken connection like any other.

### 5.8 Any API
For a service with no MCP server (D129) [features §18b].
- **From an API description to tools:** an OpenAPI file, or one Jess drafts from the documentation in a researcher run, becomes a list of typed operations, handled from there as MCP tools are (§5.2): pinned, picked by you, reads on, actions set to ask, untrusted by default.
- **The key goes in the secure field**, bound to the hosts you confirmed on the card. `secrets` adds it and lets through only the picked operations, by method and address (§1.5). An operation that isn't plainly a read counts as an action.
- A drafted description is a proposal: you see its hosts and operations before the key is used.
- Scripts may use the connection for reads; an action always goes through the trust ladder.
