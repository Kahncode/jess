# Front end, as built

The installable web app in `web/`: the design system's foundations, the app's frame, the Inbox as its first screen,
Projects, Chats, Automations, the Brain, Activity, and the first pages of Settings, Updates among them. How to work on
it: [the front-end guide](../guides/frontend.md).

What each screen does is on a page of its own:

| Page | Holds |
| --- | --- |
| [Today, the weekly review, the Inbox and notifications](web-today.md) | Where the day is decided: Today with its brief and wrap, the review, the cards, and what reaches a device |
| [Projects and the Week](web-plan.md) | The items and their pages, a project on a timeline, choosing a place, the calendar, schedule rules and the windows editor |
| [Chats and adding things](web-chats.md) | Chats, the Jess bar, adding things, a source, reading aloud |
| [The Brain and automations](web-brain.md) | The Brain, skills and scripts with their settings, automations, a routine's page |
| [Settings and the onboarding](web-settings.md) | Settings, What I can do alone, Theme, Updates, the onboarding, setup guides, bringing things over |
| [Connections](web-connections.md) | Connections, Google accounts and their mail, apps, your other agents, the Google Maps key, browse from home |

## Tools and components

- **Tools:** React 19, TypeScript, Vite 8, Tailwind v4, TanStack Router and Query, ESLint and Prettier, Vitest with
  Testing Library, `vite-plugin-pwa`; pnpm 12.
- **Components:** every component of DESIGN.md's Components table in `web/src/components/`, and for the setup screens
  `Warning`, `Command` (with Copy in its corner), `Lines` and `Line`, `Switch`, a square icon button, and `LinkButton`,
  with the pencil and its moments in `web/src/pencil/`, and their look in `web/src/styles/components.css`, from which
  `mockups.html` is also built. Not yet: the pencil's sound (off by default, and the setting to turn it on is M1).
- **Gallery:** `/gallery` in development builds only: every component and state, every pencil moment, colors, type and
  measured contrast, with switches for the mode, the phone's width and reduced motion.
- **Markdown** (D211; [how to use it](../guides/frontend-styles.md#markdown)): one parser, `web/src/lib/markdown.ts`, on
  `mdast-util-from-markdown` with GitHub's tables, strikethrough, checkboxes and bare links. No footnotes and no HTML.
  - **Shown** by `web/src/components/markdown.tsx` on every screen, as a fixed set of React elements. A checkbox is
    drawn, named Done or Not done, and can't be ticked; an image is a link.
  - **Written** in `web/src/components/markdown-field.tsx`, with Write and Preview: an item's notes, a page of the
    Brain, "What you know" of a new one, and "How I do it" of a skill. Switching keeps the text and the place in it.
  - **Read aloud, and in a row,** as the words of the same tree (`web/src/lib/spoken.ts`, `plainText`).
  - **Tests:** `markdown.test.tsx`, the security test among them, `markdown-field.test.tsx` and `spoken.test.ts`.
- **Pencil images:** `scripts/pencil_masks.py` makes the masks of `brand/pencil/` into `web/design/assets/`;
  `PencilImage` shows them.

## The frame

`web/src/shell/frame.tsx`, from the approved `shell.js`: on a computer, the header with the wordmark, the tabs and the
android, which opens Jess's menu (a popover); on a phone, a top bar, and the tabs at the bottom.

- The tabs and the menu come from `web/src/screens.ts`, so only screens that exist are listed: so far, Today, the Inbox
  (with how many cards wait), the Week and Projects as the tabs, and Chats, Automations, Brain and Activity in the menu.
- Settings is in the menu with its pages so far, You, How to work with me, Spaces, Schedule rules, Connections, Keys and
  formats, Notifications, Theme, Tools and models, Devices, Updates and Backups; its frame
  (`web/src/shell/settings.tsx`, from `setup-settings.js`) lists the pages beside the one open, or, on a phone, the list
  then a page with Back.
- The Jess bar is in the header, or over the tabs on a phone ([its section](web-chats.md#the-jess-bar)).
- The spend meter (`spend-meter.tsx`), in the header and the phone's top bar, is on every screen: this month's cost in
  whole dollars against the limit, exact and in amber once the limit is reached; it opens Model and search costs.

## Screens and their addresses

- `/` opens the first tab, `/today`, once the onboarding is finished, and the onboarding where you stopped before.
- Any other address, a not-found screen.

## Sign in

- `/sign-in`, Sign in in its four states (a passkey, It didn't work, With a code, Too many wrong codes;
  `web/src/routes/sign-in.tsx`).
- Without a session (`GET /api/session` answers 401), every address but `/sign-in` (and `/gallery` in development) goes
  to `/sign-in?next=<the address>`; once signed in, the app goes on to `next` if it is an address of this site, to `/`
  otherwise (`web/src/lib/return-to.ts`).
- Passkeys use the browser's `navigator.credentials` (`web/src/lib/passkeys.ts`); "Use another" asks the browser for a
  phone's passkey (the `hybrid` hint).

## Activity

`web/src/routes/activity/`, from `jess-activity.js`: what Jess did by default (its own changes and the system's), You
and Your agents as filters, the space switcher, Only failures and search; entries by day (Today, Yesterday, then the
date), the newest open beside the list on a computer, the list then the entry on a phone.

- An entry shows when, Undo, or "Changed since" with what changed, or that it was undone, and the rows it touched by
  name.
- `j` and `k` move. Older entries one button away.
- **Why I could** (`why.tsx`), beside each entry of Jess: your message, or that of another agent, with its chat; a rule
  of yours, with "Change that", which opens it in What I can do alone, or that you took it back since; your yes and
  when; what you told Jess; a routine; or that it reaches nobody but you.
- Not yet: "How I did it" (M6).

### Model and search costs

`web/src/routes/costs/`, at `/activity/costs`: the month against its limit, and what it went to, by use (a routine, a
project, or a kind of work), by space and by model. An entry shows no cost of its own: nothing links a change to the
call behind it.

## What every screen shares

- **Live data:** one `EventSource` on `/api/events` per open app (`web/src/shell/live.ts`).
  - A change refetches the queries that read one of its tables (`liveQuery`, `meta.tables`); the first stream, once
    open, refetches what the screens read before it, as it tells only what comes after; `reset`, or a new stream after
    the old one was refused, refetches everything; a refused stream checks the session and goes to sign in, forgetting
    the saved Inbox and the answers not sent yet.
- **API client:** `web/src/api/schema.ts`, generated from the API's OpenAPI document by `uv run scripts/api_client.py`
  (`--check` in CI), read by the typed client of `web/src/api/client.ts` (`openapi-fetch`). Every write carries the CSRF
  header and an idempotency key, the same when it is sent again after the network failed (`web/src/lib/api.ts`). Reading
  aloud, whose answer is sound, is asked for outside this client and carries no key (`web/src/lib/reading.ts`).
- **Formats:** one formatter, `web/src/lib/format.ts`, writes every date, time and amount, what models cost in dollars
  among them, with `Intl`, in the browser's language or `en-<region>` with the region override; ESLint refuses `Intl`
  and `toLocale…String` elsewhere, except in `web/src/lib/say-date.ts`, which says the dates of what is read aloud in
  words, and `web/src/lib/time-zones.ts`, which compares the clocks of time zones.
  - It writes by the device's clock, which is read again when the app comes back into view, so Today is in the zone you
    are in. The Week and a trip's page write each moment by the clock of where you will be then
    ([Trips](trips.md#on-screen)).
  - The app reports its language and time zone when they differ from what the server has (`web/src/shell/device.ts`),
    and in the same way what names it in Settings, Devices (`web/src/shell/this-device.ts`): the model where Chromium
    gives it, an iPad whose Safari says it is a Mac, Brave, and whether it was opened installed. All of it is best
    effort, and sent only once signed in.
- **Shortcuts:** the mockup's defaults (`web/src/shell/keys.ts`), with the user's own keys from the settings; letters by
  their keycap, digits by their place, a letter of another script by its place; never while typing or with a modifier.
  Screens register actions, and buttons show their key on a computer unless Settings hides them (`data-keys="hidden"` on
  the frame: the keys stay in the page, so a key still presses its button). Enter on a focused button or link presses it
  rather than a shortcut.
- **Undo line:** what the last write did, with Undo and its key (`z`), for 10 seconds; an undo, a refusal, or "Changed
  since" in its place (`web/src/shell/undo.tsx`). In the Inbox's foot when it is shown, at the bottom otherwise.
  - After a yes to what leaves Jess, it counts down the ten seconds Jess waits, says "Next time I'll just tell you."
    when the tick was set, and says that it is done already when Undo comes too late.
  - It is kept in the tab (`web/src/lib/undo-line-kept.ts`), so a reload still offers Undo for the time left; signing
    out clears it.
- **Space switcher:** All or one space, kept in `localStorage` (`jess-space`) on each device; it filters Activity,
  Automations and Projects.
- **Updating:** a write refused with 503 `updating` shows "I'm updating, back shortly" until a write goes through, the
  stream opens again, or the answer's Retry-After passes. The Inbox and Today say it in their own band instead, with
  when Jess expects to be back, and that answers wait.

## Styles and modes

- **Styles:** every rule in a cascade layer (`tokens`, `theme`, `base`, `components`, `utilities`) except `@font-face`;
  the tokens imported from `web/design/tokens.css`; Tailwind's utilities resolve to the tokens' variables. Besley and
  Source Sans 3 self-hosted.
- **Modes:** light by default, dark when saved under `jess-mode`, set before the first paint; the Theme settings page
  saves the choice.

## Installed and served

- **Installable:** a manifest with the app icons, served by the API at `/api/manifest.webmanifest` with the theme's name
  and icon once signed in, and a service worker that precaches the app shell and, of the API, keeps only the live
  theme's files and the manifest (network first); the Inbox, the last day seen, the last brief and wrap, the names of
  your projects and labels, the answers waiting and what you added are in IndexedDB. A new version takes over at the
  next load.
- **Served:** by the API in the image (`web.dist`), with long caching for hashed files only, the page for app addresses,
  and a `default-src 'self'` content security policy. In development, Vite proxies the API.

## Tests and CI

- **End-to-end journeys:** `web/e2e/`, each night on the real stack ([as built](stack.md#end-to-end-stack)).
- **CI:** the `web` job (the generated client's check, lint, type check, Vitest, build) and the `stack` job fetching
  `/`, an app address and an unknown API address, behind `ci-ok`.
