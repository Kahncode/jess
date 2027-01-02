# Jess — Decisions

Why Jess is built the way it is. Each entry: the decision, the reason, what was rejected, and when. The specs say *what* and *how*; this file says *why*, so a choice isn't reversed without seeing what it was protecting.

Rules for this file:
- Add an entry when a decision closes off a real alternative. Keep it to a few lines.
- Never edit an old entry to change its meaning. Supersede it with a new entry and mark the old one **Superseded by Dn**.
- Build-order decisions live in [00-implementation-plan.md](../plan/00-implementation-plan.md) ("Decisions settled in this plan"), not here.

Sources: the design discussion of 06–13/12/26, the spec discussions of 13–14/12/26, and the code-review brainstorm of 15/12/26 (nod, Hermes and OpenClaw source review, [code-critique.md](../research/code-critique.md)).

---

## Origin and scope

**D1. Code-first, not agent-first.** (06–13/12/26)
Code owns state, rules and time; the model is called for judgment. "If it's an if-statement it's code; if it needs taste or language it's a model call; if it needs exploration it's an agent run."
*Why:* in Hermes and OpenClaw the model runs the show and crons and memory are bolted on. User C's Hermes setup shows the result: rules restated in capitals and broken repeatedly, until each one was moved into code ([user-c §10.1]).
*Became:* principles 2 and 3 in [features §2].

**D2. Build, don't fork Hermes.** (06–13/12/26)
*Why:* Hermes is about 1,600 fast-moving Python files, and its core architecture is the part being replaced. Forking means owning all of it.
*Instead:* Hermes (MIT) is reference code, read per component: prompt assembly, context compression, the skills loader, the MCP client, provider quirks, dangerous-command approvals.

**D3. Built for one person, opinionated.** (06–13/12/26)
Runs on a VPS. No need to support every chat platform, sandbox or customization axis. Must stay maintainable by one person [features §2.7].

**D4. Name: Jess.** (06–13/12/26)
"Just say Jess/yes": it asks very little. Known clashes: Jess (a Java rule engine) and "Jesse" (an open-source agent manager). Fine for a personal project; use qualified names for packages and domains if it's ever public.

## Architecture

**D5. A code time engine, not an LLM heartbeat.** (06–13/12/26)
Everything has a next wake time; a query finds what's due; no model call when nothing qualifies. Commitments ("check back Thursday") are rows, not chat history.
*Rejected:* OpenClaw's and Hermes's heartbeats, which are model turns on a timer reading a checklist.
*Became:* [tech §3.1].

**D6. Postgres job queue (procrastinate), not Temporal.** (06–13/12/26)
*Why:* Jess's work is "wake, think, act once, sleep". Temporal fits long multi-step pipelines (as in fact), not this.
*Also rejected:* Redis, Kubernetes [tech §1.11].

**D7. Pydantic AI under Jess's own harness; no LangChain.** (06–13/12/26)
*Why:* typed outputs that code applies, a minimal agent loop, MCP support. LangChain adds weight without solving Jess's problems. LangGraph stays possible inside one complex job later.
*Became:* [tech §4.1].

**D8. One agent identity, many isolated runs.** (06–13/12/26)
Several *contexts* are useful (permissions, clean context, parallelism, independent review, cost). Named human-like personas and org-chart agents are mostly theatre and a role-play risk. Coaching is a skill with a tone, not a persona. An optional soul file exists for people who want a personality [features §1].

**D9. Gate effects, not tasks.** (06–13/12/26)
Reading, researching, drafting and creating notes are free. Sending as the user, spending, booking, deleting, sharing externally and running privileged code are gated.
*Why:* the model can't be made injection-proof, so a tricked agent must be harmless.
*Became:* the run model, trust ladder and broker [tech §1.3–1.5].

**D10. Spaces are tags, not walls.** (13–14/12/26)
Supersedes the earlier "work / personal / family profiles" idea and the multi-tenant profile design. A space separates accounts and rules (usually Work and Personal); Jess sees across all of them. Clients are projects; life areas are labels; family members are separate users later.
*Became:* [features §4], [tech §1.1].

**D11. No shadow mode.** (14/12/26)
Jess always plans onto its own Jess calendar and task system, and every effect goes through the trust ladder with conservative defaults. There's nothing to shadow.

**D12. Front end: a React PWA; channels are doors, not homes.** (13–14/12/26)
Supersedes the early plan of Telegram for check-ins and a React/Expo app. Home is the installable Jess app with Web Push; Slack is a door in; Discord is a stretch goal; no unofficial WhatsApp clients.
*Why:* one place for decision cards that code renders; no app stores; a PWA works on desktop and phone.
*Became:* [features §22], [tech §1.16].

**D13. Plain Postgres; no Supabase.** (13–14/12/26)
Supersedes "Supabase optional". One instance per user, self-hosted; Supabase adds a platform without adding anything Jess needs.

## Approvals and trust (code review, 15/12/26)

**D14. One trust ladder for everything.** The same ladder decides for chat requests, routines and background work. Asking explicitly in chat doesn't skip it: while an action's rung is "ask", you still get a card.
*Rejected:* nod's "covered by your words" approval, since chat origin alone doesn't show you asked for *that specific* action; and a separate "background can only draft" mode.
*Became:* [features §9], [tech §1.5].

**D15. The checker only blocks.** The decision model can block or escalate, never approve a risky action. Its eval set is smaller than nod's for that reason, but still built from nod's scenario shapes, including FR and ES phrasing [tech §4.4].

**D16. "No" is final; "no, because…" is a new instruction.** Enforced in code: no new card for the same target until the user has written something since. Replaces Hermes's "stop after 3 denials" [tech §1.5].

**D17. Approvals never hold work hostage.** A background run that needs approval parks the card and ends; a new run resumes from stored state [tech §1.8].

**D18. Turn fencing and target re-checks.** Every write carries the run's fence token; Stop or an expired lease refuses writes still on their way. An approval on an existing target is re-checked against its version before running [tech §1.5].

**D19. Never raise the same issue twice.** Each issue gets a fingerprint; a dismissed one returns only on a material change (from nod) [tech §2.4, §3.12].

## Knowledge and learning (code review, 15/12/26)

**D20. Facts carry how Jess knows them.** Stated / inferred / claimed, and code acts on it. Sources are stored quietly for the confidentiality check; nobody is expected to check them back [features §16].

**D21. Always-on context in two capped parts.** Human part: working agreement and soul file. Machine part: a core facts page Jess keeps and tidies when full. Frozen per run so the prompt cache holds [features §16b], [tech §4.5].

**D22. Scripts first, in one shared codebase; skills only for judgment.** Anything scriptable is a script from the start. Jess's scripts form one well-architected Python package kept healthy by a code curator.
*Boundary:* the curator works only on code Jess writes for the user. Jess's own internal code is built through fact; Jess never modifies it [features §17], [tech §4.6].

## Engineering defaults (code review, 15/12/26; none vetoed)

**D23.** Learning from a run that read outside content lands as a draft, never live.
**D24.** Before a long chat is compressed, Jess saves its outcomes.
**D25.** Sandbox scripts get placeholders, never real keys; `egress` swaps in the real key only for that key's allowed hosts. Evaluate Hermes's iron-proxy before building our own.
**D26.** Each run is isolated inside the sandbox (bubblewrap or nsjail), with an empty environment and hardened container flags checked at start.
**D27.** The untrusted-source list is explicit; anything new is untrusted until declared otherwise.
**D28.** Vault values are bound to their row with AEAD associated data; a key-check row; never a new master key over existing data.
**D29.** `secrets` stays its own container: `jess` parses outside content, the passkey check only means something in a separate process, and placeholder swapping needs a holder outside the sandbox [tech §1.2].
**D30.** `jess doctor --security`, invariant tests, and no insecure defaults.
**D31.** Sub-runs can never delegate further, message the user, sign in, pay or schedule.
**D32.** Wake failures: preflight, backoff, one alert per incident, sticky "needs you", a gentle restart.
**D33.** Conditions keep a little saved state; unchanged sources skip the model call.
**D34.** GBrain kept, pinned, on Jess's Postgres if possible; compared with a plain Postgres baseline in the brain spike.
**D35.** An explicit prompt-cache boundary with a test; untrusted text wrapped in random-id markers.

## Connectors (16/12/26)

**D36. The browser can go out from your home connection, through a Tailscale exit node.** The browser stays in the VPS sandbox; a `home-exit` container sends only home-route traffic through your own computer. Direct from the VPS stays the default; the home route is fully supported and chosen per site.
*Why:* datacenter IPs get blocked; a residential IP fixes that for free, with no third party in the session, and cuts dependence on cloud browser and fetch providers.
*Rejected:* putting the whole VPS behind the exit node (Jess would stop when the computer is off); running the browser on the home machine (live view, isolation and logins would all need rebuilding there).
*Became:* [tech §5.5], [features §18b].

**D38. Google is reached through Google's own MCP servers first.** Gmail, Calendar, Drive and contacts go through them wherever they have a tool for the job. They stay a built-in core connector, called by code through the broker like everything else. Supersedes "built in, not MCP" in [tech §5.1].
*Why:* from 1 February 2027 Google's terms require AI tools to use its MCP servers where one is offered. The Gmail and Calendar servers became generally available on 24/11/26, and Jess has no Google code to migrate yet.
*Rejected:* building on the REST APIs and moving later.
*Open:* how to cover what the servers lack, see [tech §5.1]. Evidence: [google-setup.md](../research/google-setup.md), section 7.
*Became:* [tech §5.1].

**D39. Jess can invite people to calendar events, as an effect like a send.** Adding, changing or removing guests goes through the trust ladder and asks by default. Guest emails are never left to Google's default, which is to send them.
*Why:* booking a meeting with someone is useful, but a guest list reaches other people even when mail is drafts only.
*Rejected:* blocking guests entirely.
*Became:* [tech §5.1], [features §14].

## Updates (17/12/26)

**D40. An update is held until it's proven healthy, and a failed one always restores the snapshot.** Jess starts no jobs and accepts no writes until the updater confirms the new release, so restoring loses nothing.
*Why:* if jobs resumed at startup, a bad release could act and the rollback would erase the record of it. It also covers an instance that skipped several releases, where the old image can't run on the new database.
*Rejected:* Jess lifting the pause itself at startup; restoring only when the old image can't run on the new database.
*Became:* [tech §1.10].

**D41. Instances install only images signed by this repository's release workflow.** The image also carries the host tools and the Compose file, and those run as root.
*Why:* without the check, anyone able to push to the image registry would control every instance.
*Rejected:* trusting the registry; releasing host tools separately (they could stop matching the image).
*Became:* [tech §1.10].

**D42. Expand/contract migrations start at 1.0.** Until then, going back to an older release means restoring a snapshot.
*Why:* snapshots already cover automatic rollback (D40), so the rule only helps when going back by hand, and it spreads every removed column over two releases while releases are frequent.
*Rejected:* enforcing it from the first release.
*Became:* [tech §1.10], [tech §1.17].

## Brand (16/12/26)

**D37. The logo is an android in profile facing left, on the right of the header; the accent is deep terracotta.** The android is drawn like fact's and faces the other way. The accent is `#9c5a3c` in light and `#d39a7c` in dark. Replaces the nod mark and the `#B5704F` of "Visual direction" below.
*Why:* on the right, the android looks at the content instead of off the page. `#B5704F` is too light for button text (3.60:1, where 4.5:1 is needed) and sits closest to amber; the deeper shade reads 4.93:1.
*Rejected:* a front view (looked too human); plum as the accent (clearer of amber, but it loses the warmth); a mark built from a nod.
*Became:* the [brandbook](../brand/modules/90_SYNTHESIS.md).

**D43. Jess has its own paper and fonts: cool gray-blue "Ledger" paper, Besley for headings, Source Sans 3 for text, light by default.** The structure stays fact's. Text is 16 px, where fact's is 14.
*Why:* cream, a soft serif and terracotta together is a very common look, and a recolored fact would have looked lazy. On cool paper the accent is the one warm thing. Besley's sturdy letters suit something organized; Source Sans 3 is a humanist sans with even digits, so times line up. Jess asks in sentences, often on a phone.
*Rejected:* fact's cream with Fraunces and DM Sans; near-white and pink papers; Familjen Grotesk, Afacad, Ysabeau Office, Radio Canada, Figtree and Shantell Sans for text; a third font, for code or handwriting.
*Became:* [DESIGN.md](../design/DESIGN.md).

**D44. Approvals have a frame nothing else may use, and amber means "look now", not "needs you".** A filled delete button appears only in a final confirmation.
*Why:* the approval is the security boundary, so text from a model or an email must not be able to look like one. Nearly everything in Jess's inbox needs the user, so amber on all of it would say nothing. Filled brick beside filled terracotta is hard to tell apart with color blindness.
*Rejected:* fact's amber card for everything that needs a person.
*Became:* [DESIGN.md](../design/DESIGN.md), [features §9b].

**D45. Motion is playful, and all of it is pencil.** Finishing, choosing and dropping are drawn, struck and rubbed out; approvals, failures and dense text stay still. Replaces "slow and subtle motion" in "Visual direction" below.
*Why:* Jess is a to-do app, and finishing something should feel good.
*Rejected:* slow and subtle motion; a paper plane for submitting; a handwritten "Good job."; a hand-shaded progress bar (hard to read); a pencil line under the focused field (too much); the logo zooming or being sketched in (fits nothing else).
*Became:* [DESIGN.md](../design/DESIGN.md), Motion.

**D46. The app icon is the pencil logo itself, cropped to the head on full terracotta, at every size.** (17/12/26)
*Why:* it is Jess's face, and it still reads as a head in profile at 16 px.
*Rejected:* a simplified flat head, the ear with a tick, the letter j, a tick alone; the whole logo (the face is too small); the head on its disc (pale corners on dark backgrounds).
*Became:* [DESIGN.md](../design/DESIGN.md), App icon.

**D47. One tap answers, and leaving a screen never does anything.** (17/12/26) An option applies at once, with Undo. What leaves Jess waits 10 seconds after the yes, with Undo. Questions and approvals use different keys.
*Why:* the spec collected taps and submitted them on a button or on leaving the screen. That cost an extra click every time, and leaving could have sent an approved email.
*Rejected:* a bar with "Submit 3 answers"; submitting on leaving; one key for both questions and approvals.
*Became:* [features §9b], [tech §1.16].

**D48. No generated interface.** (17/12/26) Frames, card templates, notification reasons and built-in rule kinds are fixed in code. Rows come from data: tasks, connections, the actions each connection offers, what the user asked for. Jess writes only text, as Markdown.
*Why:* the same task page works for a phone call and for a boiler comparison, and code can check what it renders. New kinds of things arrive as data, with no new screen.
*Rejected:* pages a model lays out for each project; a hand-kept list of every action and alert.
*Became:* [features §9b], [tech §2.6], [DESIGN.md](../design/DESIGN.md).

**D49. Dates, times and amounts follow the browser's locale.** (17/12/26) A setting can override the region.
*Why:* the browser already knows, and it doesn't change when the user travels; only the time zone does. The override is for a browser set to American English by someone who doesn't want American dates: a web page can't read the system's own date format, only the browser's language.
*Rejected:* DD/MM/YY and a 24-hour clock written into the code; taking the region from the home address.
*Became:* [features §19b], [tech §1.16], [voice.md](../brand/voice.md).

**D50. Users can theme Jess with their own CSS, and the result is their responsibility.** (17/12/26) A theme is a folder of CSS files and static assets that can override anything. Jess ships one look, plus a skill for writing themes. The accent's tokens are named `accent*`, no longer `terracotta*`. Amends D44 (a theme may restyle the approval frame; Jess's own interface still reserves it) and D48 (Jess may write a theme's draft when asked, still never layout or content).
*Why:* many people won't like the default look. Each instance has one user, who puts their own files on their own server, so there is nobody to protect from a theme. Plain CSS needs no theme format to design and maintain.
*Rejected:* a second built-in theme; keeping approvals out of a theme's reach; checking contrast; blocking remote URLs; a theme format of tokens only.
*Became:* [features §23], [tech §1.19], [DESIGN.md](../design/DESIGN.md), Themes.

**D51. The front end uses fact's tools, with each component's look in its own plain CSS class.** (17/12/26) pnpm, TypeScript, Tailwind v4, TanStack Router and Query, ESLint and Prettier, Vitest with Testing Library. Tailwind's utilities do layout; a component's look is in a readable class (`.btn`, `.approval`). Dialogs and menus use the browser's own `<dialog>` and popover.
*Why:* the tools are proven in fact, and its code and habits carry over. Tailwind v4 reads its values from CSS variables and puts its CSS in cascade layers, so a user's theme (D50) overrides it. Utilities alone would leave a theme no stable name to style, and the design system's component CSS is already written as classes.
*Rejected:* no Tailwind at all; utilities for everything, as in fact; a component library.
*Became:* [tech §1.11], [DESIGN.md](../design/DESIGN.md), Themes.

## Building (19/12/26)

**D52. Nobody uses Jess before a set point in the plan, and nothing is built to make it usable earlier.** Until first use, each part is built once, in its final form, with no stopgaps, no compatibility code and no data worth keeping. **Extended to 1.0 by D104.**
*Why:* the whole spec is already broken into milestones. Making each one usable on its own would add temporary behaviour that a later milestone has to remove, and worse code.
*Rejected:* the owner living on their own instance from M1.
*Became:* [AGENTS.md](../../AGENTS.md), Critical Rules, section 3, and [the plan](../plan/00-implementation-plan.md), First use.

## Data (19/12/26)

**D53. A change can be undone only while nothing in it has changed since.** All of it goes back, or nothing does.
*Why:* undo is what makes it safe for Jess to act without asking, but merging old values into newer edits is a source of bugs. One comparison in the command layer covers every feature.
*Rejected:* restoring only the untouched part; an undo stack with redo (Jess and the user change things at the same time, so "the last action" isn't one sequence); no undo.
*Became:* [tech §2.7].

## Access (19/12/26)

**D54. Sign in with a passkey, and get back in with a command on the server.** Once per device, and again to confirm serious things. To be judged in practice after first use.
*Why:* Tailscale alone would let any program on a connected device read mail and answer approvals. Whoever controls the server already controls everything, so `jess setup-code` gives no new power, and there is one secret less to keep.
*Rejected:* trusting the tailnet with no sign-in; a password; recovery codes.
*Became:* [tech §1.9].

## Time (20/12/26)

**D55. Something repeats on a schedule or some time after it was last done.** A car's inspection is due every 2 years from its date, however late the last one was; an oil change is due 12 months after the last one.
*Why:* upkeep (oil, filters, a haircut, the dentist) counts from when it was done, and a calendar rule gets it wrong whenever one is late. The two compute the next date differently, so the kind is part of the series from the start.
*Rejected:* calendar rules only (RFC 5545); repeating by a reading such as a car's mileage, which Jess can't know.
*Became:* [features §3], [tech §3.2].

**D56. A missed occurrence of your task stays until done, unless you said it can be skipped.** The choice is made once per task, when it starts repeating; "still needed" is the default.
*Why:* some things must be done even late (an inspection), others are pointless once missed (watering last Sunday). No single rule fits both, and asking each time would be a question every week. Defaulting to "still needed" means nothing is dropped without your say.
*Rejected:* always replacing a missed one with the next; always keeping every missed one; asking about each missed one; a late one moving the next date of a schedule.
*Became:* [features §3], [tech §3.2].

**D57. A reminder always arrives, however late.** If Jess was offline at its time, it arrives when Jess is back, saying so.
*Why:* a reminder is something you asked for, and "run now or skip" on it would be one more step for the same result. The 1-hour late limit for reminders is removed.
*Rejected:* a late limit for reminders, with a missed card past it.
*Became:* [features §3, §8], [tech §3.4].

**D58. Recurrence rules are computed with `python-dateutil`.** Jess's own code adds the time-zone modes, month ends and summer-time rules on top (tech §3.2).
*Why:* it is the standard Python implementation of RFC 5545, mature and small. Writing the rules ourselves would repeat its bugs.
*Rejected:* our own recurrence code; a calendar library that stores events, which Jess doesn't need.
*Became:* [tech §3.2].

## Updates that ask first (20/12/26)

**D59. A yes to an update is for one image, and its notes come from that image.** The release notes travel inside the signed image; the card and the history show them as plain text.
*Why:* the card is built by code from what was verified, so nothing on it comes from the network unsigned, and a tag moved to another image after the yes never rides on it.
*Rejected:* a yes for a version number; reading the notes from the GitHub release.
*Became:* [tech §1.10].

## Release tags (23/12/26)

**D60. Version tags are created with the Release workflow's `GITHUB_TOKEN`, with no app of their own.** The `v*` tag ruleset restricts updates and deletions, not creations.
*Why:* servers never trust a tag: they install only an image signed by the Release workflow on `main` (D41), and the `release` environment's approval already gates the run. On a personal account, a tag ruleset can't let the GitHub Actions identity bypass "Restrict creations", so keeping that rule needed a separate app identity with a private key to keep and rotate, for bookkeeping.
*Rejected:* a release app installed on the repository, with its own private key; a personal access token.
*Became:* [tech §1.10].

## Themes that rename the assistant (23/12/26)

**D61. A theme may rename the assistant and change its logo and app icon, in a `theme.json` validated at upload.** Amends D50. Beside `theme.css`, an optional `theme.json` holds `name` (plain text, 1 to 24 characters), `logo` (an SVG, PNG or WebP file in the theme's folder) and `icon` (a square PNG of at least 512 px there). They are previewed, kept and turned off with the rest of the theme, and `?theme=off` brings back Jess's own. The name reaches everything the user sees once signed in: the app's copy, the page's title, the installed app's name and icon, notifications and the agent's own words. Before sign-in, and in the code, the host command, logs and docs, it stays Jess.
*Why:* some people want their assistant to have its own name and face, and the theme is already the one place for how Jess looks to its user. Code acts on these fields (a manifest, a notification's title, a prompt), so unlike the CSS they are typed and checked, and refused with a reason. An SVG logo is only ever an image, never inlined, so a script in it never runs; the theme may now hold SVG files for the same reason.
*Rejected:* separate settings for the name and logo outside the theme; renaming with CSS alone, which can't reach the title, the manifest or notifications.
*Became:* [features §23], [tech §1.19], [DESIGN.md](../design/DESIGN.md), Themes.

## Vault and backups (23/12/26)

**D62. The recovery kit is only ever written on the host, by root.** `sudo jess recovery-kit` writes it and prints it; the web app shows the command and checks the code, never the kit. Amends [features §4b] and [tech §2.8].
*Why:* the kit holds the vault master key. Any download from the web app passes through `jess`, which serves the page, so a compromised `jess` could take the key and open the vault snapshots in `backups/`, which defeats keeping `secrets` apart (§1.2). The host already needs root for the setup code.
*Rejected:* a download button in onboarding; the same behind a passkey (`jess` serves the page that asks for it); a kit encrypted to the browser.
*Became:* [tech §2.8], [features §4b], the plan's M3.

**D63. The off-site copy and the heartbeat pings run in `secrets`; wal-g writes only the local tier.** `secrets` holds the bucket key and the ping addresses and is the only container with the internet; it reads `backups/` read-only.
*Why:* the bucket key gives read access to all your data. Keeping it where the other credentials are means `jess`, which parses outside content, never holds it.
*Rejected:* a separate backup container with its own copy of the key; the copy in the `jess` worker.
*Became:* [tech §2.8], [tech §1.15].

**D64. Restores and the restore test run on the host, through the `jess` host tools.** `sudo jess restore` on a new machine; the updater carries out a rollback to a time asked for in Settings; a monthly timer runs `jess restore --test`. Replaces the `jess-restore` script.
*Why:* each one starts or swaps containers, and no container may reach Docker. The host tools already do this for updates, with the same snapshot and health check.
*Rejected:* a separate `jess-restore` script; restores run from a container given the Docker socket.
*Became:* [tech §2.8], the plan's M3.

**D65. Backups talk to the bucket through the S3 API only, never through a provider's own API or SDK.** Any S3-compatible bucket works. Setup checks the lock by trying to delete its fresh test object, which must be refused, and the expiry rule by reading the lifecycle configuration; a bucket that can't answer a check is refused. A test fails on provider-specific code in the backups. **The setup checks are superseded by D74.**
*Why:* one code path to test and keep, and moving providers is a setup change, not a code change. Checking the lock by its effect works whatever the provider calls it.
*Rejected:* R2's and B2's own APIs for the lock rules; trusting the setup without checking.
*Became:* [tech §2.8].

**D66. A secret's value passes through `jess` unread, on a one-time path that `secrets` gives.** The browser posts it to a path good once; `jess` relays the bytes to `secrets` and never parses, logs, hashes or stores them.
*Why:* `jess` serves the page the value is typed in, so a compromised `jess` could read it whatever path it takes: another path adds exposure and no protection. What the relay must prevent is a value kept by accident, in a log, an idempotency record or a prompt, and tests check that.
*Rejected:* publishing `secrets` on the tailnet with its own address (one more door to the container that holds everything); encrypting the value in the browser for `secrets` (the page doing it comes from `jess`); a normal API field (it would be parsed, and its body hashed for idempotency).
*Became:* [tech §6.1].

**D73. Starting again without the old vault is a command on the host, `sudo jess new-vault`.** It refuses while the vault opens, and renames the old vault and its key file instead of deleting them. The reconnect checklist names it when you enter a key and the old vault is still in the way.
*Why:* a new vault needs a new master key, and `secrets` mounts the key's folder read-only. A button in the app would let a compromised `jess` put the vault aside. Only you know whether the right kit may still turn up.
*Rejected:* a button in Settings; a new vault by itself after a restore.
*Became:* [tech §2.8], [tech §6.1].

## Google (23/12/26)

**D67. Google is reached through its REST APIs only, behind one interface.** No Google MCP server is used. Everything outside the Google adapter calls Jess's own typed calendar, mail, files and contacts interfaces, so changing the path later replaces the adapter and nothing else. Supersedes D38.
*Why:* the MCP servers lack what the design rests on: incremental sync, writes refused when the event has changed, reading attachments, creating a calendar, calendar colours. They also allow only 5,000 requests a day per project and product. REST has all of it, and one path is simpler than two.
*Rejected:* MCP only (a weaker calendar and mail); MCP first with REST for the gaps (two paths).
*Risk accepted:* from 1 February 2027 Google's AI tools terms ask for MCP where Jess uses REST. The one effect Google documents is being held to the standard quotas, far above Jess's needs. Revisit when Google changes its terms, its REST APIs or its MCP servers.
*Became:* [tech §5.1], [tech §1.5]. Evidence: [google-setup.md](../research/google-setup.md), section 8.

**D68. The calendar mirror is a rolling copy: 30 days back, 12 months ahead.** Removing an account deletes its rows; a sign-in that ends doesn't.
*Why:* planning looks ahead. The past serves only recent comparisons of planned and done, and Jess's own records (blocks, runs, time spent) are kept apart.
*Rejected:* keeping every past event.
*Became:* [tech §2.3].

**D69. Each personal Google account gets its own Personal app; each Workspace gets an Internal app.** The account's owner creates the app, in a project of its own.
*Why:* tested on 23/12/26: a Personal app is made on one page, with no branding, privacy policy, publishing or verification. Google documents no warning screen and no 7-day expiry. A published External app must link a homepage and a privacy policy.
*Rejected:* one External app for every personal account, as Hermes has; left in Testing, its sign-ins end after 7 days.
*Became:* [tech §5.1]. Evidence: [google-setup.md](../research/google-setup.md), section 9.

**D70. One way to help with setup outside Jess: short written steps, a test, then a chat.** Every guide is a typed definition in the code, drawn by one component.
*Why:* providers' pages change, so pictures go out of date; a test stays right and names the step to fix. Jess can explain the rest from what you see.
*Rejected:* screenshots in the guides; guides on GitHub, away from the fields; a different help for each connection.
*Became:* [features §18c; tech §5.6].

**D71. Onboarding asks for the models right after the recovery kit**, with the spending cap.
*Why:* the brain dump needs a model, and so does "Help me with this" on every later step.
*Rejected:* models among the last steps, as first planned.
*Became:* [features §4b].

## Local backups (23/12/26)

**D72. The database's full backups run in a container of their own, `backups`, with no network.** It runs as Postgres's user, reads `db/` read-only and reaches Postgres through its socket. wal-g ships in Jess's image, which also hands it to the official Postgres image at each start. Completes D63.
*Why:* a full backup reads Postgres's files and acts as its superuser, which `jess`, parsing outside content, must never do. Keeping the official Postgres image leaves one image to sign and verify.
*Rejected:* a Postgres image of our own with wal-g in it (a second image to release); full backups started by the `jess` worker; a systemd timer on the host (backups would then depend on more than the stack).
*Became:* [tech §1.2], [tech §2.8].

## Backup bucket setup (23/12/26)

**D74. Setup tests only that Jess can write to the bucket and read from it.** The guides tell you to add the lock rule and no rule that deletes files; Jess checks neither, at setup or later. Supersedes the setup checks of D65; its S3-only rule stays, and Jess still never deletes in the bucket on its own.
*Why:* backups are set up once, and the user is relied on to follow the guide. Reading the expiry rule needs more than a key limited to the bucket: by Cloudflare's documentation, only an account-wide Admin key can on R2.
*Rejected:* a second, account-wide key for the test only; saving an account-wide key; dropping R2; asking you to confirm what can't be read.
*Became:* [tech §2.8], [tech §1.18], the plan's M3.

## Old backups in the bucket (23/12/26)

**D75. Old backups are deleted in the bucket only after a yes, by `secrets`, which checks the request again.** `jess` proposes and records the yes; `secrets` holds the key and refuses to delete anything from the last 30 days, or in another bucket than the one on the card. `secrets` also keeps the last whole full backup before the kept period, with its change files, since the period's first days are restored from it, and any file it doesn't recognize.
*Why:* `jess` meets untrusted content, so its word alone must not be able to delete the backups that would undo the damage.
*Rejected:* an expiry rule in the bucket (it deletes without a yes, and can leave change files without their full backup); wal-g's own delete (it needs the bucket's key outside `secrets`, D63).
*Became:* [tech §2.8].

## Going back to a time (24/12/26)

**D76. `secrets` checks the passkey that confirms going back to a time, and trusts only passkeys the server asked for.** It keeps its own copy of their public keys. A passkey gets in only within 15 minutes of `sudo jess setup-code`, which opens that window in `secrets` for one passkey; one added in Settings signs in, but can't confirm. A valid answer becomes a file in `vault/`, which only `secrets` mounts; a systemd path unit on the host sees it and runs `jess go-back`. Completes D64.
*Why:* going back replaces the whole database. If `jess` checked the passkey, or could say which ones count, a compromised `jess` could start it alone. Only root on the server can open the window, and root can already do anything.
*Rejected:* the check in `jess`; `secrets` trusting the passkeys table, which `jess` writes; the check on the host, which would add a cryptography dependency to the tools that run as root.
*Became:* [tech §1.9], [tech §2.8].

## The calendar copy (24/12/26)

**D77. The copy of the calendars isn't written by commands.** `calendar_events` and `calendar_syncs` follow the provider, as the secret inventory follows the vault: no change set, no Activity entry, no undo. Open screens hear of a change through the event log all the same.
*Why:* Google is the source of truth. Undoing a sync would put back a meeting you moved, and planning would then be wrong. The nightly read alone would fill Activity with what entered and left the range.
*Rejected:* recording each sync as a change set; recording it but refusing its undo, which still stores each event's text twice.
*Became:* [tech §2.1], [tech §2.3].

**D78. A secret's uses outside a run are told once a day, for each connection and host.** (Superseded by D82.) Uses in a run are each recorded.
*Why:* the calendars are read every minute or two, several requests each time: thousands of entries a day would hide everything else in Activity.
*Rejected:* leaving such uses out of Activity: you would no longer see that a secret is in use.
*Became:* [tech §6.1].

## Open, not yet decided
- **Payments:** v1 stays manual (Jess prepares the cart, the user pays). Research notes in [payments-notes.md](backlog/payments-notes.md); a prerequisite of M19.
- **Budget:** compute budget as currently specced; further ideas parked in [budget-notes.md](backlog/budget-notes.md).

---

## Writing in the calendars (24/12/26)

**D79. Each calendar write is noted before it is made, and one cut short is taken back, never made again.** The note (`calendar_writes`) holds what the event said before and after, outside the command layer, and the change set that recorded it. Undo puts the events back from it with the rows, only while each event is still the version Jess left.
*Why:* Google and the database can't commit together. Without the note, a stop in between leaves events nothing in Jess knows of, and undo wouldn't know what to put back.
*Rejected:* waiting for the next sync to find such events by their mark (a change or a deletion leaves none); making the write again (it could land on your own edit).
*Became:* [tech §2.1], [tech §2.7], [tech §3.6].

**D80. `secrets` finds out for itself which calendar is the Jess calendar.** It takes one you own that carries this instance's marker, or, after your yes, one called "Jess" or marked by another instance; never an account's main one. It then keeps the id. Before a change or a deletion it reads the event: no guest, and on the main calendar Jess's own mark.
*Why:* `jess` meets untrusted content, so its word alone must not open another calendar to writes.
*Rejected:* `jess` naming the calendar and `secrets` trusting it; a passkey for the yes, too much for a calendar that must already be called "Jess" or be marked by one.
*Became:* [tech §5.1].

## Conditions on calendar events (24/12/26)

**D81. A calendar's change marker is a count of the changes its reads found, not its sync token.** A routine that reads calendars is skipped while the counts are the same.
*Why:* each night's whole read brings a new token, and Google may give another one with nothing changed: the first run of each day would never be skipped.
*Rejected:* the sync token, as first specced.
*Became:* [tech §3.1].

## Activity without plumbing (24/12/26)

**D82. Activity tells a secret's uses in a run alone, and the heartbeat's addresses aren't secrets.** A use outside a run, such as a calendar read or a copy to the bucket, only moves the secret's "last used", in Settings → Connections. Adding, replacing or deleting a secret stays in Activity. The two ping addresses are plain settings, typed and shown in Settings → Backups; `secrets` keeps them in a file of its own, still sends the pings, and takes no address in a request for one. Supersedes D78; completes D63, whose pings stay in `secrets`.
*Why:* Activity shows what Jess did for you, not its plumbing. Someone who has a ping address can only send a sign in Jess's place: that isn't worth hiding it from you, a place in the reconnect checklist or an entry for each ping.
*Rejected:* one entry a day (D78), still plumbing; the addresses in Jess's database, with `jess` naming one for each ping: a compromised `jess` could then send requests anywhere.
*Became:* [tech §1.15], [tech §6.1], [features §18b].

## Planning the week (24/12/26)

**D83. A weekly objective is any item chosen for a week, in place of a weekly focus.** The choice is a row of its own (`week_objectives`), apart from the due date and the time box. Objectives are planned before other work, unless that work would then miss its due date; unfinished ones come first as suggestions the next week, never copied without a yes.
*Why:* a week's list is a dozen or more things, most of them one task, and wanting something done this week says nothing about when it is due.
*Rejected:* a focus that carries over (it plans nothing by itself); an objective item around each task (two items for one thing); the time box (a quarter's objective already uses it).
*Became:* [features §7, §10], [tech §2.2], [tech §3.5], [tech §3.6].

**D84. Moving a block never replans, and pins it.** You move blocks in Jess or in Google, then press Replan. The plan is written at once, with one undo, and leaves pinned blocks where you put them.
*Why:* you often move several things before the rest should follow, and a replan that undid your own move would be worse than none.
*Rejected:* replanning after each move; showing every plan before it is written (only onboarding's first one is).
*Became:* [features §7], [tech §3.6].

**D85. How full a day gets and when you pause are your rules, with defaults.** 6 h a day with breaks and meetings, 10 minutes after 2 h at most, 5 minutes for each hour of work. They are rules of the vocabulary, with a value and a strength, never constants of the solver.
*Why:* nobody knows the right numbers before trying, and they differ by person and by week.
*Became:* [features §7], [tech §3.6].

**D86. What doesn't fit is one list, and nothing leaves it by itself.** Each task has its reason and the ways out that exist: next week, drop, one exception to a rule. Only a task that would miss its due date is also an Inbox card.
*Why:* a card for each would flood the Inbox every week, and dropping in silence loses work.
*Became:* [features §7], [tech §3.6].

**D87. Your part of slow burn comes with the weekly review (M11), not with joint work (M15).** The weekly allowance, the limit on active ones and the proposals to drop don't need Jess's own work between slots, which stays in M15.
*Why:* M11 is first use, and tasks that rot are there from the first week.
*Became:* [plan M11, M15].

**D88. The windows something may happen in are a rule too, in the one table of rules.** A space's, a project's, a mode's or a task's windows and days are a rule of the kind "hours" on it, and a project's weekly maximum one of the kind "limit a week". There is no table of windows per item. Windows and days are inherited apart, and with no rule at all, any of your windows is allowed.
*Why:* one source for each rule, one strength and one list, whichever page it was set on.
*Rejected:* `item_windows`, with ranges of its own for each item: the same hours would be written again on every item, and would not follow the window.
*Became:* [tech §2.6, §3.6].

**D89. Travel times are kept in memory for ten minutes, and never stored.** The same trip asked again within them is one request to Google. After that, or a restart, it is asked again.
*Why:* Google's terms ([general](https://cloud.google.com/maps-platform/terms), 3.2.3; [service specific](https://cloud.google.com/maps-platform/terms/maps-service-terms), Routes API; the [EEA's](https://cloud.google.com/terms/maps-platform/eea/maps-service-terms) say the same) forbid caching except what they list, and for Routes they list positions alone, for 30 days. Read on 24/12/26. Durations aren't listed, so even these ten minutes aren't expressly allowed: they are there so that one piece of work doesn't ask twice, not to build a store of answers.
*Rejected:* a table of travel times with an expiry of days, as the first version of §3.7 implied; no memory at all, where each replan would ask, and pay, for the same trips several times over.
*Became:* [tech §3.7].

**D90. A task with no place has opening hours of its own.** Set from a task, the other side's opening hours are its place's when it has one, so they count for every task there. Without a place they are the task's own, and they count until its place has some.
*Why:* "Call the bank" has no place, yet the bank has hours. On the mode, they would hold for every call.
*Rejected:* only places and modes, where such a task could have none; the hours copied to each task of a place, which would differ from one to the next.
*Became:* [features §7], [tech §3.6].

**D91. Jess runs on Python 3.14 for now, for the solver.** OR-Tools comes from its stable 9.15 series, which has wheels up to Python 3.14 for both platforms of the image, `linux/amd64` and `linux/arm64`. The app's Python is held below 3.15, and Dependabot doesn't propose it. Jess returns to 3.15 once a stable OR-Tools has 3.15 wheels for both platforms.
*Why:* on 24/12/26 no OR-Tools has a 3.15 wheel for `linux/arm64`: 9.15 has none for 3.15, and the 10.0 pre-release has one for `linux/amd64` only.
*Rejected:* waiting for such a release, with no known date; dropping `linux/arm64` and using the 10.0 pre-release, which would leave ARM servers without updates; building the wheel ourselves, a long C++ build to maintain.
*Became:* [tech §1.11], [tech §3.6].

**D92. Travel has a table of its own, by what it is for.** `travel_blocks` holds one row for the way to an event or a planned block, and one for the way back, also when there is no block to write: then it says why. Each keeps a digest of what it was worked out from, so that Jess knows from the database alone which trips no longer hold.
*Why:* a planned block belongs to an item, and most travel is for an event, which is Google's and has no item. The reason a time is missing, the mode you asked for and that you moved or deleted the block have to outlast the event in the calendar. Google's terms (D89) are why no answer is kept to compare with.
*Rejected:* the kind "travel" in `blocks`, which would need an item for each event; the reasons and modes in a private property of the calendar's events, which are lost when there is no event; working every trip out again after each sync, which asks Google Maps, and costs, every minute or two.
*Became:* [tech §2.2, §3.7].

## Chat and models (25/12/26)

**D93. A chat applies changes to Jess's own data by itself.** (25/12/26) Items, labels, Jess calendar blocks and replans apply with one Undo per turn; your own events, schedule rules, settings and the spending cap need a tap on a card. Asking before every change would make planning by chat slower than by hand.

**D94. An answer that resumes a parked job can be undone for 10 seconds.** (25/12/26) The job then resumes, and only its changes can be undone: an answer can't be taken back from a run that already used it.

**D95. Model spend is shown and capped in US dollars.** (25/12/26) Providers bill in dollars. Euros would need a daily exchange rate and would never match the bill.

**D96. Only known key formats are removed without appeal.** (25/12/26) A pasted string that only looks random can be sent anyway after a warning, since ids and hashes look like keys.

**D97. Stop ends one turn or one job; there is no global stop and no freeze.** (25/12/26) Stopping what you see is well understood; "freeze" was not, and nothing showed it was needed. Pause stays for automations and spaces.

**D98. A chat never ends; Jess writes to items during the turn.** (25/12/26) As Hermes does, what should change a task changes it at once. Rejected: distilling when a chat ends or after a quiet period, which needs a definition of "end" and leaves the task stale meanwhile. The distill before compaction stays.

**D99. The spending cap stops background work, not messages you type.** (25/12/26) The cap is there to stop Jess spending while you are not looking. Rejected: refusing every call, which leaves no way to talk to Jess about raising it.

**D100. You pick two models at setup, a main and a cheap one.** (25/12/26) Rejected: a table of every role, too much to decide at onboarding, and one model proposing the others, too clever. No model name is in the code.

**D101. Model tests arrive with the safety checker.** (25/12/26) Before it, a test against a real model is flaky and guards nothing that can do harm. Rejected: a nightly run, and a required check on pull requests that change a prompt.

**D102. A message sent during a reply steers it.** (25/12/26) Jess reads it between two tool calls, as agent tools do; there is no separate steer control, and Stop interrupts. Rejected: holding it until the reply ends.

## Places from Google Maps (25/12/26)

**D103. A place from Google Maps is kept as its ID and your words, nothing else of Google's.** (25/12/26) Jess stores the place's ID and what you typed to find it. The name and address are asked of Google by that ID when they are shown, and the position when a trip is worked out. The answers stay in memory for ten minutes, as travel times do (D89), and are never stored, home's position included. When Google doesn't answer or no longer knows the ID, Jess shows your words.
*Why:* Google's terms ([general](https://cloud.google.com/maps-platform/terms), 3.2.3; [service specific](https://cloud.google.com/maps-platform/terms/maps-service-terms), Places API; the [EEA's](https://cloud.google.com/terms/maps-platform/eea/maps-service-terms), 15.4) let an ID be kept for good and a position for 30 days, and don't let names and addresses be saved. The EEA's [permitted uses](https://cloud.google.com/terms/maps-platform/eea-places-api-permitted-uses) include associating tasks with named places. Read on 25/12/26. As for D89, the ten minutes in memory aren't expressly allowed: they are there so that one screen or one replan doesn't ask twice. The ID is also right for longer: an event months away gets the address the place has then.
*Rejected:* keeping all of it, which breaks the terms on the user's own key; keeping positions for 30 days, which is allowed but needs a clean-up job and saves few requests; asking you to name each place, one question more.
*Became:* [tech §2.2, §3.7, §5.1].

## Adding things (25/12/26)

**D105. What Jess clearly understands is added at once.** (25/12/26) Undo and Change replace a confirmation. Only what is unclear is asked, and only what came from outside, a screenshot included, waits for a yes.
*Rejected:* a review to approve for each note, which is work on every capture to catch the few that are wrong.
*Became:* [features §5].

**D106. No hidden fields are drawn from "How to work with me".** (25/12/26) A strict rule written there is offered as a schedule rule on a card. The table `agreement_fields` is dropped from the spec.
*Why:* a rule code follows must be one you can see and change in one place.
*Rejected:* extracting fields at each save, a second set of rules nobody sees.
*Became:* [features §6], [tech §2.6].

**D107. The speech model is picked without a question.** (25/12/26) The cheapest on the live list that transcribes, shown in Settings. Adds to D100, whose two questions stay two.
*Rejected:* a third question at setup.
*Became:* [tech §6.3].

**D108. Two ways in: the Jess bar to talk, a + to add.** (25/12/26) What you type after + is saved on the device at Enter and the field empties for the next one; Jess sorts it afterwards. Things to do said in a chat are sorted the same way.
*Why:* adding many things has to be as fast as typing them, and a chat waits for an answer.
*Rejected:* one field for both, which must first find out what you meant.
*Became:* [features §5], [tech §1.16].

**D109. Dates aren't detected as you type.** (25/12/26) Only `#project`, `@label` and `p1` to `p4` are read by code, each picked from a list. Jess reads the dates when it sorts, in any language.
*Why:* code that looks for dates finds them in names and titles where there are none.
*Became:* [features §5].

**D110. Voice is tap first, hold second.** (25/12/26) A tap starts, and Send or Read first ends it. Holding also works, as in WhatsApp: letting go sends, sliding left cancels, sliding up locks. A recording that can't be sent or transcribed waits on the device and goes by itself later. Speech to text on the server stays a stretch goal.
*Rejected:* hold only, tiring for a long note; a speech model on the phone (§6.3).
*Became:* [features §5, §9], [tech §1.16].

**D111. Only what is for this week takes this week's free time.** (25/12/26) A new task due this week, or said to be for this week, is placed at once. Any other waits for the weekly review or the next replan. Replaces placing every new task that fits.
*Why:* a brain dump of thirty things would fill the week with whatever came first.
*Became:* [features §7], [tech §3.6].

**D112. "How to work with me" is one page with two headings.** (25/12/26) How to work with me, and how to judge tasks (the method), beside "Voice and character".
*Rejected:* two documents, when nobody can say in which one a sentence belongs.
*Became:* [features §6], [tech §2.6].

**D113. Sharing to Jess and shortcuts on its icon are made for Android.** (25/12/26) iPhone gives web apps neither; there, you open Jess and add.
*Became:* [features §5], [tech §1.16].

**D114. Recordings are read with PyAV, and cut on the server.** (25/12/26) A provider has a minute to answer, and each takes other formats, so Jess decodes every recording itself and sends short WAV pieces, each cut in a silence. PyAV brings FFmpeg's libraries in its own package, for both image platforms.
*Rejected:* FFmpeg as a program in the image, one more thing to install in development and to start for each recording; sending the browser's file as it is, which a long recording and some models refuse; pieces that overlap, whose words would have to be matched.
*Became:* [tech §1.11, §6.3].

**D115. Only a speech model offered with zero data retention is picked, by what a second of sound costs.** (25/12/26) Adds to D107. The cheapest of all may be one that keeps recordings, which every request of Jess's refuses, so it would never answer.
*Rejected:* comparing the list's prices as they are: they are for a second, an hour or a token, and the list doesn't say which.
*Became:* [tech §6.3].

## Breaking things before 1.0 (25/12/26)

**D104. Until 1.0, anything may break when it makes Jess better, stored data included.** (25/12/26) Extends D52, which stopped at first use. Migrations may be rewritten, data isn't converted, and no compatibility code is written. A change that loses data says so and is marked breaking. Security rules, backups and tests apply in full.
*Why:* nobody uses Jess yet, and until 1.0 its only user is its owner. A better design now is worth more than what is stored.
*Rejected:* keeping data and released migrations from first use on, as the plan said.
*Became:* [AGENTS.md](../../AGENTS.md), Critical Rules, section 3, and [the plan](../plan/00-implementation-plan.md), First use.

## Approvals, trust and the sandbox (25/12/26)

**D116. The sandbox and its network proxy are a milestone of their own, M11b, after first use.** (25/12/26) M8 keeps effects, approvals and trust. Helper runs come with their first user, web research (M14).
*Why:* nothing runs code before M12's scripts, and code that reads outside content (M8 to M11) has no tools and no network, so nothing before needs the sandbox to be safe.
*Rejected:* building it in M8, tested but unused until after first use.
*Became:* [the plan](../plan/00-implementation-plan.md), M8, M11b and M14.

**D117. Trust has three levels, and you loosen one with a tick on the approval card.** (25/12/26) "Ask with a default" is gone, and so is Jess counting your yeses before it offers.
*Why:* a default that applies when you stay silent contradicts "no answer means no". A tick allows something the first time you know you want it, and says exactly what it allows.
*Rejected:* an offer after 10 yeses in a row.
*Became:* features §9, tech §2.6.

**D118. The passkey confirms spending, and no other approval or permission.** (25/12/26) Signing in and going back to a time (D76) keep theirs.
*Why:* a tricked run can neither tap nor change a permission, so a passkey adds nothing against it. Someone who took over `jess` could forge the taps anyway. Asking for it often would be a chore for little.
*Rejected:* a passkey to loosen sending and deleting, as the spec said.
*Became:* features §9, tech §1.2, §1.5.

**D119. Jess asks when someone else is affected or it can't be undone, not whenever something leaves Jess.** (25/12/26) What affects only you and can be undone happens at once when you ask in a chat, your own calendar events without guests included; as Jess's own idea it asks. Amends D14 and D93.
*Why:* a card for what you have just asked for, and can undo, adds nothing. An email to a guest can't be taken back.
*Rejected:* a card for every change to your own events; your words in a chat as an approval to send.
*Became:* features §9, §9b, tech §1.5, §5.1.

**D120. Outside words don't restrict a chat, except in whom it can reach unseen.** (25/12/26) A tainted chat keeps its tools and its undoable changes. An action that reaches someone you haven't allowed by name shows a card. To be judged in use.
*Why:* nearly every meeting title is someone else's, so a chat that could only propose would ask at each step. The injection classifier can miss an attack, and this keeps your data from going to a stranger.
*Rejected:* tainted runs that only propose, as the spec said; no limit at all.
*Became:* features §18, tech §1.3.

**D121. The safety checker looks only at what nobody will see first.** (25/12/26) One cheap model, on effects that reach someone else without a card; any doubt becomes a card.
*Why:* on a card, you are the check. A second, stronger model adds cost and delay where asking you is safer.
*Rejected:* every effect checked by a cheap model, then a stronger one; no checker, which would miss the wrong Marta once you allowed something.
*Became:* features §18, tech §1.5, §4.4.

**D122. Models are benchmarked by Jess's developers, by hand, never on a user's server nor each night.** (25/12/26) Supersedes D101.
*Why:* you choose models from public benchmarks. What protects you is code, and a model can only add a warning, so testing each switch is machinery for little.
*Rejected:* saved tests before each change of a role's model; a nightly run.
*Became:* tech §1.17, §4.3, §4.4.

## From user B's interview (25/12/26)

Evidence: [user B's interview](../research/user-research/user-b-interview.md).

**D123. Anything with tasks inside shows its next step, and a task can have some.** (25/12/26) Code picks the step. A task with steps stays a task.
*Rejected:* turning a task into a project as soon as it has a list; a model choosing the next step.
*Became:* [features §3], [tech §2.2].

**D124. Taking work has its own trust level, per kind.** (25/12/26) The question is whether Jess may take that work, not whether it may do it. Once taken, it is prepared at once, up to the first effect.
*Why:* preparing first and asking once is what makes an assistant proactive.
*Rejected:* a yes for each task found; preparing everything found, which spends the budget on noise.
*Became:* [features §9].

**D125. A weekly review stays in the Inbox until done or skipped.** (25/12/26) It plans the week, so missing it quietly costs more than a reminder.
*Rejected:* booking another slot by itself.
*Became:* [features §10].

**D126. Office files are made by code in the sandbox, with no tool of their own.** (25/12/26) The model writes the code; LibreOffice is there to look at the result. Claude's own document skills work this way.
*Rejected:* a tool per file type; leaving documents to desktop agents.
*Became:* [features §15], [tech §1.6, §4.9].

**D127. Code guarantees a file's versions, not what a model changes in it.** (25/12/26) Every version is kept, a save over an unread version is refused, and what changed is listed.
*Became:* [features §15], [tech §4.9].

**D128. Jess is a light CRM now, and may become a full one.** (25/12/26) People, history, last contact, keep in touch. Pipelines and teams wait, probably until after 1.0.
*Became:* [features §16c], [tech §2.2], [crm-notes.md](backlog/crm-notes.md).

**D129. Any service can be added by its MCP server, or by its API description and a key.** (25/12/26) Jess doesn't try to ship a connector for everything.
*Why:* the list has no end, and users need services nobody planned for.
*Rejected:* a script holding the connection, whose writes would go round the trust ladder.
*Became:* [features §18b], [tech §5.8].

**D130. Other agents reach Jess's items with a key each, by API or MCP.** (25/12/26) They read, add and update; they never approve.
*Why:* people work in several agents, and Jess can only keep track of what it can see.
*Became:* [features §18b], [tech §1.20].

**D131. WhatsApp and LinkedIn are connected, by a bridge or Unipile, as you choose.** (25/12/26) Supersedes "no unofficial WhatsApp clients" in D12.
*Why:* for many people that is where the messages are. The account is theirs, so is the risk, once stated plainly.
*Rejected:* drafts only, opened in WhatsApp, which stays for those with no connection; a single provider for everyone.
*Became:* [features §22], [tech §5.7].

**D132. Jess speaks: replies read aloud, then live conversation.** (25/12/26) A voice never approves anything.
*Became:* [features §22], [tech §6.5].

**D133. Jess checks that an address fits the person, and warns in large when it doesn't.** (25/12/26) Against the addresses you confirmed, or, with none, from the name, the domain and its age. A large warning always asks, over any "don't ask again". Amends D121: for an address you haven't confirmed, a model also looks when a card is shown, since what it finds is the card's warning.
*Why:* a wrong or imitated address is the likeliest way for a message or a payment to reach the wrong person, and an ordinary card is easy to approve without reading the address.
*Rejected:* leaving it to a model alone, since comparing addresses is exact work and a model can be misled; a large warning for every new address, which would soon be ignored.
*Became:* [features §18], [tech §1.5, §4.4], [DESIGN.md](../design/DESIGN.md).

**D134. Jess offers once to add a kind of thing without asking, after five yeses in a row.** (26/12/26) For things to add found in outside material: one kind, from one source, in one space. Code counts, and only your answer to the card allows it. A no, or dismissing it, is final; Settings can still allow it. Amends D117, whose tick stays the only way on an approval card for an effect.
*Why:* adding a task touches only you and can be undone, and its card has no exact action a tick could name.
*Rejected:* adding by itself after enough yeses, since outside material could earn its own way in; adding without asking what changes something already there.
*Became:* features §3, §9, tech §2.6.

## Brain (26/12/26)

**D135. You choose the embeddings model too.** (26/12/26) It is a third pick beside the main and the cheap model (D100), at setup and in Settings, from the live list with prices, and it can be left out: the brain is then searched by words alone. The list holds only models offered with zero data retention, since every request of Jess's refuses the others (D115). Changing it rebuilds the brain's index.
*Why:* it is a model like any other, and it reads every page.
*Rejected:* Jess picking the cheapest, as for speech (D107): nothing on the list says which languages a model reads; a test of each model with translated sentences, flaky and more to build than the choice it saves.
*Became:* [features §4b], [tech §4.3].

**D136. What someone else claims is kept at once as their claim, without a card.** (26/12/26) A run that read outside words may add "claimed by X". It can't correct or delete a fact, or change the core facts, without your yes. What you typed yourself in such a chat is kept in your exact words. Amends tech §4.1, where every write of such a run was a proposal.
*Why:* a card for each fact in an invitation is more than anyone answers, and a claim is never taken for something you said.
*Became:* [features §16], [tech §4.1].

**D137. GBrain finds pages, reading the brain's folder as it is meant to, and Jess writes the files.** (26/12/26) Supersedes D34. A stable release, pinned, on its built-in database. It reads the data repository, read-only, and picks up each commit by itself. Its embedding calls go through Jess, so your model, key and limit apply. The index can be thrown away and rebuilt.
*Why:* search is the heart of the brain, and GBrain is tested and used by many. In our trial it put the right page first for 29 questions of 34, against 23 for a plain Postgres search, and a commit was found in under two seconds ([gbrain-trial.md](../research/gbrain-trial.md)). Jess writes the files, so that undo, Activity, how sure Jess is of a fact and what outside words may change hold for the brain as for everything else.
*Rejected:* our own search in Postgres, which nobody else has tested; Jess's Postgres for GBrain, whose functions are pinned to the `public` schema; GBrain writing facts itself, in tables of ten columns or more, where a forgotten fact stays, struck through, when a correction here is a deletion.
*Became:* [tech §1.2, §6.2].

**D138. No copy of the brain on your laptop.** (26/12/26) Syncthing and Laptop sync are dropped from the plan. The app shows and edits every file.
*Why:* a program to install, pair, update and secure on the server, for what the app already does.
*Became:* [features §16], [tech §1.2, §6.2].

**D139. Your core facts aren't sent to others, and only what is sent is checked.** (26/12/26) Having read them is no cause for a warning, since every run does. A text for someone else is compared with them, and one that gives away something you didn't ask to share is a warning that names it.
*Why:* with the page as a source, every message would carry a warning, which would soon be ignored.
*Became:* [features §16b], [tech §1.5].

**D140. A task can be with several people, and is planned when all of them can be reached.** (26/12/26) Jess marks whether a task needs to reach its people, and you can switch that off: "Call Marta" does, "Buy a present for Tom" doesn't. Someone whose hours nobody gave limits nothing. When the people have no time in common, the task isn't placed and says why.
*Why:* a call at a time when one of them is away is no plan.
*Rejected:* one person per task; planning at the time that suits most of them, a guess you would find out about too late.
*Became:* [features §3, §7, §16c], [tech §2.2, §3.6].

## Email (26/12/26)

**D141. What Jess may do in a mailbox is chosen per account, and Google is asked only for that.** (26/12/26) Reading and drafts always; sending, and labelling with archiving, each off until turned on.
*Why:* some people never archive, others want it done for them. A permission nobody uses is only a risk.
*Rejected:* one set of permissions for everyone.
*Became:* [features §14], [tech §5.1].

**D142. A draft is on its card and in Gmail, and Jess keeps changing that same one.** (26/12/26) It needs `gmail.drafts` in place of `gmail.drafts.create`. The broker blocks sending whatever the permission allows.
*Rejected:* a draft kept in Jess until it is final, which you couldn't finish in Gmail; a new Gmail draft for each correction.
*Became:* [features §14], [tech §5.1].

**D143. An email of yours that asks for something is followed without a label.** (26/12/26) Quietly, until it has waited longer than that person usually takes. Then it is one card, with the follow-up written.
*Rejected:* following only what you label, which leaves it to you to remember; a task for each email sent.
*Became:* [features §13].

**D144. Mail sorting is checked with you once a day until you have nothing to correct.** (26/12/26) Then it stops by itself, and the list stays in Automations. What Jess does with an email is on the trust ladder, each kind starting at "ask me".
*Rejected:* a card for each email sorted; a mail screen, which would be a second Gmail; sorting silently from the first day.
*Became:* [features §14], [tech §5.1].

**D145. "How you write" is a page with a part for each place and audience, filled by an interview you can repeat.** (26/12/26) It ships in M10, built in, ahead of the skills of M12.
*Why:* nobody writes the same to a client and to a friend. Sent emails show habits, not which of them are meant.
*Rejected:* one voice for everything; learning from sent emails alone; a page Jess changes by itself.
*Became:* [features §14], [tech §5.1].

**D146. Everyone you wrote to is added as a person, as far back as you choose.** (26/12/26) Their page comes with the first thing to say about them. An address you wrote to yourself counts as known, unless it looks like another known one. Amends D133, where only a confirmation did, and features §16c, where each person had a page.
*Why:* only headers are read, so it costs no tokens. Hundreds of empty pages would bury the brain.
*Rejected:* adding only people you confirm; adding every sender, newsletters included.
*Became:* [features §16c, §18], [tech §1.5, §2.2, §5.1].

**D147. Calendars and mail are connected in one step.** (26/12/26) They need the same Google app and the same sign-in. Mail can be left out. Amends "connect calendar only" in features §4b.
*Became:* [features §4b], [tech §5.1].

**D148. Orders to Jess in strangers' emails share one card a day.** (26/12/26) From someone you wrote to, the warning comes at once. Spam isn't read.
*Rejected:* a card for each, which would fill the Inbox; dropping them silently, since a false alarm could hide a real email.
*Became:* [features §18], [tech §4.4].

**D149. Any file can be added, and each is read in a limited process of its own.** (26/12/26) The common kinds in M10, the rest with code Jess writes, once the sandbox is there (M11b, M12).
*Why:* a file from a stranger may attack the program that opens it.
*Became:* [features §5, §5b], [tech §2.9].

**D150. The confidentiality check on mail has no trial of its own.** (26/12/26) A thread belongs to the people in it and to the projects linked to it. It is tested on invented threads, and judged on real mail when the milestone is accepted.
*Why:* the agents that build Jess can't read anyone's real mail.
*Became:* [tech §1.5].

**D151. Domains are looked up at Google's public DNS and at their own registry, by the part someone registered.** (27/12/26) `secrets` asks DNS over HTTPS (`dns.google`), and the registration data where IANA says that ending is kept. For `anna@mail.contoso.example`, only `contoso.example` is asked for, so whether a name under it gets mail stays "couldn't check".
*Why:* a run chooses the address, and a lookup of a whole name would reach its owner's servers before you said yes: a way to send data out. HTTPS needs no new library, and Google has your calendars and mail already.
*Rejected:* the server's own DNS with a DNS library, for the same lookups; a service that gathers registration data, which would learn every new address's domain.
*Became:* [tech §1.5].

**D152. A file is read by a process of the worker that the kernel holds to its own memory, and its text is kept in the database.** (27/12/26) The process gets the file on its standard input, with an empty environment, limits, and a seccomp filter that leaves it no way to open a file, a socket or a program. Where the filter can't be set, no file is read. The parsers are pypdf, PDFium to draw scanned pages, openpyxl, and Python's standard library. Amends [tech §2.9], where the extracted text was a file beside the original.
*Why:* a parser taken over by a file has nothing to take and nowhere to send it. The text in one place is deleted, backed up and gone back to with its row.
*Rejected:* a container for parsing, one more to run and update, still with a network and files of its own to take away; bubblewrap in the worker, which needs user namespaces its container doesn't have; LibreOffice or Tika, large programs in other languages; PyMuPDF, under the AGPL; a library for each of Word and PowerPoint, which add little to reading their XML.
*Became:* [tech §1.11, §2.9].

## Notifications and rituals (26/12/26)

**D153. A task that slipped is moved into free time by itself, and Jess asks only when that would disturb something.** (26/12/26) It tells you, with Undo. It asks when another task would have to move, when the due date would be missed, or when the week has no room left.
*Why:* the task is still in the week's plan, so finding it a new time isn't a decision. Settles features §7, where the wrap moved it, against §10 and §12, where it was proposed.
*Became:* [features §7, §10, §12].

**D154. "Less of this" works at once.** (26/12/26) That sort of matter waits for your next check-in from then on, with Undo, and Settings lists what you turned down. A reminder you asked for doesn't offer it.
*Rejected:* keeping it for the session with Jess, which comes later (M15) and would let the same thing interrupt you until then.
*Became:* [features §22], [tech §3.12].

**D155. A notification says what it is about, also on a locked screen.** (26/12/26) Each device can hide the details. The text is encrypted from Jess to the device, so the push service of Apple, Google or Mozilla can't read it.
*Became:* [features §22], [tech §3.12].

**D156. A ritual is a routine made of parts, and all of it is yours to change.** (26/12/26) Jess ships some, on by default: the morning brief, the evening wrap, the weekly review, the monthly look at models. You turn parts off, reorder them, write your own in your words, and add rituals of your own. The journal is no longer a feature: it is a part you write, with your template.
*Why:* everyone runs their week differently. One person's review has an emotional check-in and a coaching one, another's is ten minutes of planning.
*Rejected:* a fixed review with settings; a journal built in, which fits nobody's own; waiting for M12 to add rituals, since a part in your words needs no script.
*Became:* [features §10], [tech §3.13].

**D157. There is no daily limit on notifications unless you set one.** (26/12/26) How much Jess interrupts is up to you: which of the five kinds may, "Less of this", and a daily limit if you want one. Replaces the default of 5.
*Why:* the five kinds already keep out what can wait. A limit hides the one that mattered on a bad day.
*Became:* [features §22], [tech §3.12].

**D158. Slow-burn work is recognised by what happens to it, and is about your personal life first.** (26/12/26) Anything of yours not planned, chosen or worked on for 4 weeks. On for personal spaces, off for work until you turn it on. Jess no longer proposes dropping it after a few reviews: it asks what is in the way.
*Why:* a low priority or a missing date doesn't tell it apart. At work, other people bring back what matters; at home nobody does. And it does have to get done one day.
*Became:* [features §11], [tech §3.13].

**D159. A task put off three times gets a question, not a fourth date.** (26/12/26) Moved by Jess or by you, or passed over at three reviews: Jess asks what is in the way, and can talk it through.
*Why:* by then the date isn't the problem. It also keeps D153 from moving the same task forever.
*Became:* [features §12], [tech §3.13].

**D160. Once a month, Jess compares your models with what is on offer, and suggests a change when one is better or cheaper.** (26/12/26) From the public benchmark scores and prices in OpenRouter's list, by a script. It never changes a model itself, and tests nothing on your server (D122).
*Became:* [tech §4.3].

**D161. What Jess has already raised is remembered on its card, not in a list of its own.** (26/12/26) The card holds what it is about and the state it was raised with. Dismissed, it comes back only when that state changed. Replaces the `issues` table.
*Why:* cards have worked this way since M1. A second list could disagree with them.
*Became:* [tech §2.4, §3.12].

**D162. Quiet hours are the time outside your windows, and nothing else to set.** (26/12/26) Only what you gave a time gets through: your reminders and your check-ins. A failure waits for the end of them.
*Why:* Jess can fix little at night with your help, and the outside heartbeat already tells you when Jess itself is down.
*Rejected:* hours of their own, which would be a second place for the same thing; letting "critical" failures through, which nothing defined.
*Became:* [features §22], [tech §3.12].

**D163. Scripts may use any published Python package, without asking.** (27/12/26) Code guards it: versions locked by hash, none published in the last 7 days, known vulnerabilities checked when it is added and every week. It is installed in a sandbox run that reaches only the package index and holds none of your data.
*Why:* without packages Jess writes worse code of its own. Bad ones are rare and mostly taken down within days, and a card naming a package means nothing to most people.
*Rejected:* a card for each new package; only the packages of the image.
*Became:* [tech §4.6].

**D164. Jess looks back on its work only when there is something to learn.** (27/12/26) Once per chat or run, after it goes quiet, when you corrected it, when something failed and then worked, or after 10 tool calls or more. At most one change comes out of it.
*Why:* Hermes looks back every 10 tool calls and is told that most sessions should change a skill, which fills the library with noise ([hermes.md](../research/hermes.md), §9.3).
*Became:* [tech §4.6].

**D165. One word: a routine is anything Jess runs by itself, and "ritual" goes.** (27/12/26) Amends D156. The morning brief, the evening wrap and the weekly review are routines Jess ships. Any routine of yours is made of parts: built in, in your words, a script or a skill. It starts at a time, or when something happens. M11 is built with the old word; M12 renames.
*Why:* two words for one thing, plus the timer underneath, was more to learn than there is to know.
*Became:* [features §10, §17], [tech §3.13].

**D166. A script uses Jess's own tools for your data, and never holds a token of yours.** (27/12/26) Its calls have the same grants, trust ladder, undo and record as an agent's. For another service it can use a key it never sees.
*Why:* an email can't talk a script into anything, but a model wrote it. With a token, one bug sends 200 emails without a card.
*Rejected:* scripts that talk to Google themselves.
*Became:* [tech §1.3, §1.4, §4.6].

**D167. A script that reads your data reaches only services you allowed, and that is the only card a script needs.** (27/12/26) Asked once per service, for all scripts; giving a service's key is a yes. A script that reads nothing of yours may reach any public address. The rest goes live when its checks pass. What it does outside Jess asks as always, and what was learned from outside words stays a draft.
*Why:* Jess is meant to write many scripts, and a card for each would be tapped without reading. Naming the service is how D120 already closes the way out.
*Rejected:* a card for each new script; never your data and the internet in one script, which forbids sending an invoice to your accounting tool.
*Became:* [features §17], [tech §1.3, §4.6].

**D168. A skill nobody used for 90 days is parked, never deleted.** (27/12/26) It leaves the list Jess always sees, stays findable, and comes back when used. One a routine uses is never parked.
*Why:* personal work can be yearly. Hermes archives after 30 days.
*Became:* [features §17], [tech §4.6].

**D169. The proxy is iron-proxy, and bubblewrap separates runs.** (27/12/26) Both tried ([sandbox-spikes.md](../research/sandbox-spikes.md)). `secrets` tells the proxy what each run may reach. The sandbox gets a seccomp and an AppArmor profile of our own.
*Rejected:* a proxy of our own on mitmproxy; nsjail; AppArmor turned off for the sandbox.
*Became:* [tech §1.4, §1.6].

**D170. What Jess does twice, it offers to keep, as a script first and a skill last.** (27/12/26) One question and the same rules for both. Code written for a task ends with it unless it is kept.
*Why:* repetition is the sign that it is worth keeping. A library of everything ever done once would be mostly waste.
*Rejected:* keeping every piece of code without asking; a question each time code is written; an "always" on the offer, which would pile up things nobody needs.
*Became:* [features §17], [tech §4.6].

**D171. A script that crashes is repaired by Jess, then run again, and nobody is asked to review code.** (27/12/26) A crash is a bug, whatever the script was for. The work it was doing waits, a planning rule's replan included. The repair works from the error and the shape of the data, never from someone else's words, so its fix can go live. A card comes only after 3 tries, about the task and not the code.
*Rejected:* a fix that waits as a draft, which no user could judge; showing the repair run the email that broke the script, which would let that email write code; leaving out a soft planning rule that crashed.
*Became:* [features §17], [tech §3.6, §4.6].

**D172. A weekly routine keeps the brain in order, apart from the one for skills and scripts.** (27/12/26) It works on one group of pages at a time and never changes a line you wrote.
*Why:* separate runs keep each context small.
*Became:* [features §16], [tech §6.2].

**D173. An update to a skill you changed is put together with yours.** (27/12/26) Where both changed the same thing, yours stays. You see what is new before it is used.
*Rejected:* choosing one version whole, which loses either your changes or the update.
*Became:* [features §17], [tech §4.6].

**D174. A run given a key reaches only the hosts that key may go to.** (27/12/26) `secrets` refuses any other. A script that uses the keys of two services has a run for each.
*Why:* a service can repeat the key in a redirect to another of the run's hosts, and iron-proxy doesn't find it in every form of an address: tried, `/?<key>` went out whole.
*Rejected:* removing the key from requests to the run's other hosts, which code can get round by writing it another way.
*Became:* [tech §1.4].

---

## Any passkey confirms going back to a time (28/12/26)

**D175. A passkey is a passkey: any one that signs in to Jess also confirms going back to a time, and undoing it.** Supersedes D76. Those there before, those added in Settings and those made with a setup code alike; a removed one no longer does. `jess` checks the answer, as it does for signing in: fresh, for that change only, one answer within five minutes. `secrets` keeps no public keys and only writes the approval in `vault/`, which the host acts on. Adding a passkey while signed in now asks for one you already have, so an open session alone can neither add one nor go back.
*Why:* the usual passkey signed in, then failed when something had to be recovered, and nothing on the screen told the two kinds apart.
*Risk accepted:* a compromised `jess` can start a going back alone. It can already read and change nearly all the data, and going back can be undone for 7 days.
*Rejected:* `secrets` checking the answer against the keys `jess` gives it, which protects no more and keeps a second check of the same thing; a way to promote a passkey, one more thing to know before the day it is needed.
*Became:* [tech §1.9], [tech §2.8].

## Reading aloud (28/12/26)

**D176. The app says what is read aloud, in short parts, and plays raw sound.** The app turns what Jess wrote into the words one would say, since only it knows your formats, and asks for them at most 300 characters at a time, the next once 10 seconds are left to hear. The API passes on each part's 16-bit PCM as it comes. That request changes nothing but what it costs, so it carries no idempotency key: a key stores the answer, and the sound is never kept. Reading aloud stops at a spending limit, as what Jess does by itself. Details D132.
*Why:* stopping then pays for little that was not heard, PCM joins with no gap, and every voice on offer gives it.
*Rejected:* one long answer for the whole text, paid for in full however early you stop; MP3, which some voices don't give and whose parts don't join cleanly; making the words on the server, which would need a second formatter.
*Risk accepted:* a voice that takes less than 300 characters at once isn't offered, and with the phone locked the sound may pause, so the screen is kept on.
*Became:* [tech §1.16, §6.5].

## Import (28/12/26)

**D177. Import is a skill Jess uses in a chat, whenever you have something to bring, in parts that each wait in the Inbox.** It takes a dump, from anywhere; a connection is another way to get one, never needed. Nothing is written for one assistant or one app. The dump is deleted 30 days after its last part is answered.
*Why:* people move over in steps and from several places. A large import fits in no context and in no sitting: a run and a card per part solves both, and what you answer on one spares questions on the next. A dump is a copy of a whole life, which a kept source isn't.
*Rejected:* a step of the onboarding, or a page in Settings; one screen to review it all; a limit on the number of questions, which would leave most imports half understood; reading an assistant's own backup, which holds its keys and changes with its versions; keeping dumps for good.
*Became:* [features §4b], [tech §4.8].

**D178. Notes you wrote count as said by you when imported.** Jess asks who wrote them. What another assistant remembered stays its claim.
*Why:* a page with a claim taints every run that reads it (§1.3), so a whole vault of claims would make nearly every chat ask more.
*Risk accepted:* outside words you once pasted in a note, and that the classifier missed, count as yours.
*Rejected:* every imported page as `claimed`.
*Became:* [features §4b], [tech §4.8].

## The web, connections and other agents (28/12/26)

**D179. Jess has no catalogue of services in its code.** How a service connects, and which one to recommend, is looked up on the spot, from its own pages, by a skill, and shown before anything is connected. The code keeps only what holds for all: keys in the vault, reads on and actions asking, pinned descriptions, results untrusted. Google's calendar and mail stay built in, since the product depends on them (D67).
*Why:* services, gateways and their addresses change every week, like models (§4.3). A list in the code would be wrong soon, and would favour whoever is on it.
*Rejected:* a curated catalogue with logos and checked addresses; a suggested search service; adapters for well-known services.
*Risk accepted:* a page can lie about where a service is. The card shows both domains and warns when they differ or are new.
*Became:* [features §18b], [tech §5.2, §5.4].

**D180. Searching the web never asks. What is limited is which addresses may be opened.** Queries are no longer checked for confidentiality. A run opens only addresses it was given word for word.
*Why:* a question before each search would make research useless, and other assistants don't ask either. A search goes to the service you chose; an address made up by a tricked run goes to whoever tricked it.
*Rejected:* a card for a query that uses private notes; a list of allowed sites.
*Risk accepted:* your search service sees what Jess looks for, private matters included; a hostile page can still learn a little from which of its links is opened.
*Became:* [features §18, §18b], [tech §1.5, §5.4].

**D181. Jess searches and reads pages by itself, from where it runs, and from your home when it can.** No key, no account, no cost. A connection or the model provider's search can take over if you choose it. The home route (D36) comes with web research instead of the browser. Jess suggests it, and once set up it is used by default for searches and pages.
*Why:* the simplest thing that works, with nothing to sign up for. Search engines and sites often refuse a data center; Jess is in a tailnet already, so a home connection is a few minutes away, without giving Jess the home network.
*Rejected:* the model provider's paid search as the default; a paid search or page-reading service as the default; moving to a paid search when the free one is refused; pages waiting for your computer to be on.
*Risk accepted:* public engines may refuse, change their pages, or not allow automatic searches in their terms. Then search fails, says so, and you can choose another way.
*Supersedes:* in D36, direct as the default, for searches and pages only. The browser keeps its rules.
*Became:* [features §18b], [tech §5.4, §5.5], M14 in the plan.

**D182. MCP servers that run locally are supported like the others, in the sandbox.** With the same configuration other assistants take.
*Why:* many services have only that, and what works in another assistant should work in Jess.
*Rejected:* web servers only, with local ones as an exception; running them in `jess`, beside the data.
*Became:* [features §18b], [tech §5.2].

**D183. Another agent can talk to Jess, by a right of its key that is off at first.** Its words count as that agent's, never as yours.
*Why:* an agent at work has things to ask and to hand over that no route foresees. If its words counted as yours, whoever tricks it could make Jess act at once.
*Rejected:* items only; a talking key that can approve, or that acts as you.
*Risk accepted:* a key that can talk can learn anything Jess knows in its spaces.
*Became:* [features §18b], [tech §1.20].

**D184. Google can't limit Jess to a folder, so the vault does.** The token can read all of Drive; `secrets` lets through only what is under the folders you picked, and the screen says so.
*Why:* Google's narrow permission doesn't cover what is in a folder, and picking files one by one is no way to share a project.
*Rejected:* a service account the folder is shared with, one more long-lived key; copying the folder into Jess.
*Became:* [features §18b], [tech §5.1].

## A run's memory (28/12/26)

**D185. A run's memory limit covers the memory its processes map, and the container's limit alone holds the rest.** (28/12/26) The kernel holds each process, and the service adds up all the run's processes every quarter of a second and ends the run when it is over. The rest is shared memory a program wrote then let go of, and what waits in sockets and pipes: only the container's 2 GB limits it. Files are in memory too: they count toward the 2 GB, under a size limit of their own for each folder. No kernel limit for each run is built now.
*Why:* a run that fills the container can make the kernel end another run, but it reaches no data and not the server.
*Later:* a cgroup for each run is the way to close it.
*Became:* [tech §1.6].

## Files of changes (28/12/26)

**D186. PostgreSQL's file of changes is closed by each copy to the bucket, no longer every minute.** (28/12/26) An idle Jess made 1,440 files a day, each an upload kept for good. Now `jess` closes the file in use just before each copy, and Postgres does it by itself after 65 minutes at most. `backups`, a superuser, gives `jess` the right to, and to nothing else.
*Accepted:* losing `db/` alone may lose about an hour, not a minute. The backups are on the same disk, so what loses one usually loses both, and that was an hour already. An idle Jess still makes one small file a copy.
*Rejected:* keeping the minute and writing less: any committed write closes a file, one to an `UNLOGGED` table too (measured on Postgres 18), so every tick, heartbeat and poll would have to stop. Skipping a copy when only bookkeeping changed: a list of tables that don't count, and one wrong entry leaves changes out of the backups without a word.
*Became:* [tech §2.8].

## Packages of scripts (28/12/26)

**D187. A script's packages are taken ready-made, never built.** (28/12/26) Only wheels are looked up and installed. One the index has as source alone is refused, and Jess says so.
*Why:* building a package runs its code while it is installed, and that code could write the lock and the answers Jess checks the package by. Nearly every package in use has a wheel.
*Narrows:* D163, "any published package".
*Rejected:* building in the installing run, which reaches nothing of yours but would no longer be believed; a second run for building, for a few packages that would also need a compiler in the image.
*Became:* [tech §4.6].

## Readers of files (29/12/26)

**D188. A file's reader is written from how the file is built, never from its words, and is named by its kind.** (29/12/26) Code describes the file in numbers and names of closed lists: its first four bytes, its size, what an archive holds by ending, where a binary file has texts and their lengths. The run that writes the reader gets that and its own errors, by kind and line. So it isn't tainted, and the reader is used without a question. A reader is never written again because a file fails on it.
*Why:* a reader serves every later file of its kind, so one file must not be able to shape it.
*Accepted:* a format nobody documented may be too hard to read this way: Jess says so after three tries, and keeps the file.
*Rejected:* showing the model a part of the file, which would make each reader a draft you have to approve; a table of which script reads what, which could come apart from the library's files.
*Became:* [tech §2.9].

---

## Planning rules in your own words (29/12/26)

**D189. A planning rule in your own words runs the version of its script you said yes to.** (29/12/26) Its card shows a week with what that code changes, so the yes is to that code. A changed script waits for another yes, but for the repair of one that crashed (D171). A rule's script is one file, so its version is all of it.
*Rejected:* following the script as the library has it, where a later change would alter your plan without a card (D93).
*Became:* [tech §3.6].

## Several times a day (28/12/26)

**D190. A schedule has a list of times of day; every so many hours is a way to type it.** "Every 3 hours from 09:00 to 18:00" is kept as 09:00, 12:00, 15:00 and 18:00, and four or more times the same whole hours apart are said and shown again as every so many hours. An occurrence is told apart by the day and the time its series gave it.
*Why:* one form covers everything asked for, each time keeps its local clock across summer time, and any one of them can be changed or removed later. The rule stays a rule of days, so month ends and the dates' code don't change.
*Rejected:* `BYHOUR` and `BYMINUTE` in the rule, which multiply (08:00 and 20:30 can't be said) and put the time in two places; an interval kept beside the list, two ways to say the same thing; hours counted from the last one, which drift across summer time and midnight; several series on one item; intervals under an hour.
*Became:* [features §3], [tech §3.2].

## Tailscale's rule on the home route (30/12/26)

**D191. On the home route, Tailscale's own access rule keeps Jess out of your tailnet.** (30/12/26) The rule you paste gives `home-exit` the internet and none of your devices. The second iron-proxy still checks each run's token and hosts, but not where a page leads: once it forwards to another proxy, its deny list is checked on that proxy's address, never on the page's ([home-route-spike.md](../research/home-route-spike.md)). Jess's own check refuses private addresses and names inside a network, redirects included. Tailscale's rule stops the rest, a public name that leads to one of your devices. The guide's test and the self-check try Jess's own address in the tailnet through the route: if it answers, they fail, and the test doesn't turn the route on.
*Why:* it is the least code to keep. Tailscale already refuses these addresses, tried in the spike, and `home-exit` stays as closed as the other containers, with no privilege.
*Rejected:* a small guard of our own between the proxy and `home-exit`, one more part on the way of every page, to keep and to update; a real network interface for `home-exit`, so that iron-proxy dials by itself, which needs `NET_ADMIN` and `/dev/net/tun`; waiting for iron-proxy to check the target itself.
*Risk accepted:* nothing of Jess's own refuses a public name that leads into your tailnet. If you widen the rule later, or add a wider one beside it, a run on this route can reach your devices until a self-check says so, which it can only while the home computer is on.
*Became:* [features §18b], [tech §1.4, §1.18, §5.5].

## Drive (30/12/26)

**D192. You pick a folder in Drive by its link.** (30/12/26) The screen has no list of your folders to choose from: you paste the address of one, and Jess reads its name once it is picked.
*Why:* a list would show Jess the names of everything you didn't pick, and the vault answers nothing outside your choice (D184).
*Rejected:* a list the vault lets through for the screen alone, since `jess` asks for it either way; Google's own picker, which loads its code in the app and needs one more key.
*Became:* [features §18b].

**D193. Everything read in Drive is someone else's words, also in files you own.** (30/12/26)
*Why:* a file of yours may be a paper you saved or the notes of a meeting, and Google says whose a file is, never who wrote what is in it. Files you add to Jess are treated the same way.
*Rejected:* trusting files you own and never shared.
*Became:* [tech §5.1].

## Jess's own work (31/12/26)

**D194. No session with Jess: the Inbox holds what can wait, and every card can be talked about.** (31/12/26) "Talk about it" opens a chat with the card in it, and once it is answered the next card follows. Code opens the chat and moves it on. A model is called only when you write, or when your answer gives Jess work. Replaces the working sessions of features §9a. The fifth reason to notify (D157) is now a task you do together starting.
*Why:* the session was there so that Jess wouldn't interrupt. The Inbox already does that: its cards wait without a sound, and can be left for later. A session would show the same cards twice.
*Rejected:* a weekly session, as a chat or as a page of cards; moving what can wait into the weekly review, which is about your week.
*Became:* [features §9a, §22], [tech §3.12].

**D195. Jess names the kinds of work it may take, and learns them from your answers.** (31/12/26) It offers work, says in plain words what kind it is, and after five yeses in a row to one kind in one space offers once to stop asking. A no or a correction makes it offer that kind less. Builds on D124 and D134.
*Why:* the goal is an assistant that finds where it helps you. A list made in advance would hold what everyone needs, and miss what you do.
*Rejected:* a fixed list of kinds; one permission for all work, which would say nothing you could check.
*Risk accepted:* Jess may put work under the wrong kind and start something you didn't want. It only prepares: sending, paying, booking, sharing and deleting keep their own rules.
*Became:* [features §9], [tech §2.6].

**D196. On your own tasks, Jess prepares what it may and offers the rest.** (31/12/26) The rule of D195 holds there too, also for what you never get to. What is left for you comes up in the weekly review and the plan. The task stays yours.
*Rejected:* preparing everything on your slow tasks without asking; a card of its own for each step left to you.
*Became:* [features §9, §11].

**D197. No budget per task.** (31/12/26) The limits there are, by month and by space, project, routine and key, hold what Jess does by itself.
*Why:* one more limit to understand and set, for a problem nobody has had yet.
*Rejected:* a ceiling for each task, after which Jess asks whether to go on.
*Became:* [features §9]. The idea stays parked in [budget-notes.md](backlog/budget-notes.md).

**D198. Jess uses its own changes to skills and scripts at once, and asks only for those from outside words or that can't be put together.** (31/12/26) A fix, what it learned looking back, the weekly tidying and a release put together with your version are in use once their checks pass. Activity says in plain words what is different, with Undo. A fix is written from the skill, your corrections and how it failed, never from what the run had read, so an email in between doesn't make it wait. What still waits is a card in the Inbox. Amends D173, and the curators of D22. D23 stands.
*Why:* you corrected Jess, so it should simply get better. Nothing said that a change waited, so a skill that failed stayed as it was. Asking someone to judge Jess's instructions to itself is the review that D171 already rules out.
*Rejected:* a card for each change; changes that wait in the Brain until you look.
*Risk accepted:* a bad change is in use until you notice or it fails again. Undo takes it back, a routine uses a changed skill only once its example passes, and after three fixes in a row that didn't help, Jess stops and asks.
*Became:* [features §17], [tech §4.6].

## Watching the web (31/12/26)

**D199. A script that watches a page is written from the page and used at once.** (31/12/26) "Tell me when the ski pass goes on sale" has Jess write a small script from the words of the page, or of a connected app's answer. It is used without a card. Code allows it for one kind of script alone: it takes a text and gives an answer, with no tool, host, key, file, clock or package, and it changes nothing else in the library. Jess reads the page, never the script. An exception to D198 and to the drafts of a tainted run.
*Why:* a check can't be written without seeing the page, and a card asking you to judge code is what D171 rules out. The worst such a script can do is to be wrong about that page.
*Rejected:* a draft that waits for you; a list of selectors in the place of a script, which can't say "under 40 euros"; a script that fetches its page itself, whose failures code couldn't tell from news; a model at each look.
*Risk accepted:* a page can lie, or a script can read it wrongly, and you are then told of something that didn't happen. You see the words it relied on, and nothing else follows from it.
*Became:* [features §8], [tech §3.3, §4.6].

## Reading an app for an import (31/12/26)

**D200. The script that reads an app for an import is written from how the app's answers are built, never from what they say.** (31/12/26) The run that writes it gets the app's reading tools as you accepted them, the part you asked for in your own words, and the names and kinds of the fields in its answers. What went wrong is told by code alone. So it isn't tainted, and the script is kept without a question. Extends D188 from files to apps.
*Why:* the script is used again at each later import, so nothing written in the app may shape it.
*Rejected:* showing the model some of what the app holds, which would make each script a draft you have to approve; code for each app (D177, D179).
*Became:* [imports, as built](../as-built/imports.md#from-a-connected-app).

## Capacity, coaching and goals (02/01/27)

**D201. Jess plans with its own length of a task, also where you gave one.** (02/01/27) What you said is kept and shown beside it. A block whose length you set yourself keeps it.
*Why:* people judge their own time badly, and a plan built on those guesses slips each week. Jess sees what really happened and should become more accurate than you.
*Rejected:* correcting only what Jess guessed and offering a tap for the rest, which leaves the worst estimates in the plan; writing the correction over what you said, which would hide it and spoil what is learned next.
*Became:* [features §9c], [tech §3.8].

**D202. Jess learns from the first answers, with no learning month.** (02/01/27) Each thing seen moves the numbers a little, and more as they add up. Supersedes the learning month of the plan's decision 9.
*Why:* four weeks of a plan known to be wrong is a long time.
*Rejected:* a fixed 6 h a day for a month; believing each new value at once, which makes the plan jump after one bad day.
*Became:* [features §9c], [tech §3.8, §3.9].

**D203. Coaching is a part of a routine, not a card.** (02/01/27) It comes with the weekly review and is changed, moved or turned off like any other part (D156).
*Why:* how much coaching is welcome, and when, differs for everyone, and the weekly review is where you already look back and plan.
*Rejected:* an Inbox card when the numbers drift; a fixed rhythm set by Jess.
*Became:* [features §9c, §10], [tech §3.9].

**D204. Every goal has a number.** (02/01/27) With nothing better, it is the work done of what serves it, by the time its tasks take.
*Rejected:* goals judged in words alone (on track, at risk), which code can't follow between two reviews.
*Became:* [features §3].

**D205. Urgent work goes over your limits by itself, and only urgent work.** (02/01/27) The daily limit "when possible" and the learned capacity give way for what is urgent or would miss its due date, and the plan says which day and why.
*Rejected:* asking before each overtime; a weekly allowance of overtime to set.
*Became:* [features §7], [tech §3.6].

## Time off and the goals review (02/01/27)

**D206. Time off is an event in your calendar, and belongs to a space.** (02/01/27) Off work is an out-of-office event on a work account, off personal one on a personal account, or an ordinary event where Google has no such kind. What may still happen is described in your words, if you like. Jess offers the rules of the last time.
*Why:* you can be off work and still want your own tasks done. The calendar is where people already say they are away, so Jess needs no second place to be told.
*Rejected:* a period kept in Jess alone; saved profiles with a Settings page; one time off for everything.
*Became:* [features §7b], [tech §3.11]. Replaces `time_off_profiles`.

**D207. Jess may turn on Gmail's automatic reply, with a permission asked for with the rest of mail.** (02/01/27) Each time, a card shows the text, the dates and who gets it.
*Why:* it is part of going away, and Gmail already does it well.
*Risk accepted:* Google's permission also covers filters and other mail settings. `secrets` refuses all but the automatic reply.
*Rejected:* replies written and sent by Jess; only a link to Gmail's page.
*Became:* [features §7b], [tech §3.11, §5.1].

**D208. Yearly goals have a review of their own, every three months; other goals come in the weekly review.** (02/01/27)
*Why:* a yearly goal is another kind of goal: it is looked at from further away, and the quarter's objectives are set from it.
*Rejected:* every goal in both reviews.
*Became:* [features §10], [tech §3.13].

**D209. Public holidays are days off work, and you say which ones count.** (02/01/27) They come from the public holidays calendars in your Google account, by calendar and by holiday.
*Why:* which ones are respected depends on where you live, where you work and on you.
*Rejected:* a list of holidays kept in Jess; asking before each one; treating them as time off, with paused routines and a briefing.
*Became:* [features §7b], [tech §3.11].

## The Inbox's groups (02/01/27)

**D210. "This week" in the Inbox always reaches at least three days ahead.** (02/01/27) It ends on Sunday, or three days after today when that is later. The heading stays "This week".
*Why:* ending on Sunday alone, it put what Monday morning needs under "No rush" from Friday on.
*Rejected:* two days, which still hides Monday's cards on a Friday; always seven days; the heading "Soon", since each card says when to decide by.
*Became:* [features §9a].

## Markdown (02/01/27)

**D211. Every Markdown text in the app goes through one parser and one renderer, and follows GitHub's Markdown.** (02/01/27) The parser is `mdast-util-from-markdown` with its GitHub extension: CommonMark, tables, checkboxes, strikethrough and bare links. Jess's own code turns its tree into a fixed set of React elements; HTML in a text is shown as its characters, and an image is a link. A single line break is a new line everywhere. What you write in Markdown has one field, with Write and Preview, and no formatting buttons. A checkbox is only shown, never ticked in the saved text. Words of outside sources stay plain text, never Markdown.
*Why:* two renderers written by hand showed the same text differently, and neither followed a standard: `max_open_tasks` came out in italics, a nested list flat. A parser that follows the standard ends that, and building the elements ourselves keeps what may be shown and opened in Jess's hands. Steps to follow are subtasks, which Jess can plan: a checkbox that ticks would be a second kind of to-do.
*Rejected:* our own parser, for the standard's many edge cases; `react-markdown`, more packages for elements we draw ourselves; an editor that formats as you type, which may rewrite the Markdown of the Brain's files when it saves; a line break read as a space, which runs short lines together.
*Became:* [features §3], [tech §1.11, §1.16].

## Visual direction (06–13/12/26)

Input to the design gate (plan, gate D). Superseded in part: the accent's value and the nod mark by D37, the paper by D43, what amber means by D44, the motion by D45.
- Jess is a **sibling of fact**: reuse fact's base tokens (paper `#f0ece1`, ink, line, radius, shadows) and swap fact's sage primary (`#5a7560`, dark `#86a28b`) for a **terracotta** accent (~`#B5704F`). Amber stays the shared "needs you" signal; brick means failed.
- Style: mostly empty screens ("nothing needs you"), one-tap approvals with a code-built summary, a humanist sans, a lowercase "jess" wordmark with a nod mark, slow and subtle motion, a terse voice ("Booked. Want the receipt?").
