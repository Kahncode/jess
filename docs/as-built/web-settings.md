# Settings, the onboarding and setup guides, as built

How Jess is set up, and changed later. Part of the [front end](frontend.md).

Settings, Connections is on [its own page](web-connections.md), with browsing from home.
Also elsewhere: [Notifications](web-today.md#settings-notifications), [Schedule rules](web-plan.md#schedule-rules)
and [Skills and scripts](web-brain.md#settings-skills-and-scripts).

## Settings

`web/src/routes/settings/`, from `setup-you.js`, `setup-devices.js` and `setup-keys.js`, in the order of
`setup-settings.js`. Every change but those of Devices shows on the undo line with Undo.

Not yet: the other pages, and the browser, in Tools and models.

### You

- Name, home address and home time zone, saved together.
- The Setup part: each step skipped, or not done after you finished, with Set up (that step alone, then back), and Go
  through it again.

### Spaces

- Add, rename, remove; a space holding something shows what, and offers to move it all to another space, then removes it
  in one write; the only one has no Remove.
- Labels in use beside them, with how many tasks carry each, to rename or remove; a name another label has offers to
  merge into it.

### Keys and formats

The key of each action, a key another action has refused with what it means there, Back to the defaults, keys on buttons
on or off, and the region of formats with live examples.

### Devices

- Where you are signed in, each named by its browser and its model or system ("Chrome on Pixel 8", "Safari on iPhone"),
  or as the app when last opened installed ("Jess app on Pixel 8", with the theme's name), the one you are on marked as
  this device, each with Sign out.
- The passkeys, each with Remove but the last, which first says which devices it signs out.
- Add a passkey, which asks for one you have, then creates the new one at a second press; `jess setup-code` for when
  they are all lost.

### Backups

From `setup-backups.js`:

- The latest backups (on this server, in your bucket, their size and your limit, and the last
  [restore test](backups.md#the-restore-test): when, and whether it passed).
- Where they go, with the bucket's key and Change the bucket, going back to an earlier time, the recovery kit (the
  current version, whether its code was checked, the command and, until it is saved, the check code) and the command to
  restore.
- Set up, or Change the bucket, opens the setup (`?open=bucket`): the guide of your provider, what the test found, each
  failure with the step that fixes it, whether the bucket was saved, then the new kit to save, and the heartbeat to set
  up if you like.
- **Heartbeat** (`heartbeat.tsx`), once there is a bucket: where each of its two signs goes, with Change the addresses,
  and when it last arrived, in brick when one is late by more than the service waits; or Set up (`?open=heartbeat`): two
  checks to make at healthchecks.io, their addresses, and a test sign to each.
- **Going back** (`going-back.tsx`): a time, an hour ago until another is picked, then what it does and Confirm with
  your passkey (`?open=go-back&at=…`); the page waits until Jess is back, then says so.
  - For 7 days, Undo, confirmed the same way (`?open=undo`).

### Tools and models

`tools-and-models.tsx`, from `setup-notices.js`:

- The main and the cheap model.
- The one that finds the brain's pages by what they mean (left out until you pick one, with Search by words alone to
  leave it out again).
- The one that turns speech into text (the cheapest until you pick another, priced for an hour of talking).
- The one that reads aloud, then its voice (left out until you pick one, priced for a brief, with Listen to try it).
- Under Models by use the one of each kind of work, each with its price and Change, which opens the list of every
  place's models with a price on each (`web/src/routes/models/`; main, conversation, planning and research on the web
  list only models that can call Jess's functions).
- Under Tools, what searches the web, Jess itself or the model provider, paid (`web-search.tsx`), and where Jess goes
  out from, with Change (`home-route-row.tsx`; [Browse from home](web-connections.md#browse-from-home)).
- The month's cost and its limit.
- The limits of the spaces, and of the projects and automations that have one.

Each line shows and changes the first model of its [list](models.md#models-and-costs); the rest of the list isn't shown,
and the only key asked for is OpenRouter's. A price is the one the API gives, turned into dollars per million words
at three words for four tokens, and rounded to two figures. Without a model, it opens the onboarding's step.

### How to work with me

`how-to-work.tsx`: Working together and How to judge my tasks, for you and for each space with a page of its own (Add
one for Work), then Voice and character, the soul file.

- Each says how full it is; one too long can't be saved, and one saved elsewhere meanwhile is shown beside yours, to
  keep either (`page-editor.tsx`).
- A strict line is offered as a schedule rule under the page it is on, as in the Inbox, with the rule a yes makes.

### How you write

`how-you-write.tsx`, its parts in `web/src/routes/writing/`, from `setup-you-write.js`, [the API](writing.md): a text
for each place and audience, Everywhere first, which stays; adding and removing one; one Save for all you typed in.

- A line learned from your drafts is offered at its top, answered as in the Inbox.
- A part saved elsewhere meanwhile is shown beside yours, to keep either; one removed meanwhile can be added again with
  what you typed.
- Going to another page, or closing the app, asks first while something isn't saved.
- Interview me again opens the interview's chat, or goes on with the one left halfway; with nothing on the page yet,
  there is only what starts it.

### What I can do alone

`web/src/routes/settings/alone.tsx` and `alone-pane.tsx`, from `setup-alone.js` (features §9, [as built](effects.md)),
at `/settings/what-i-can-do-alone`: each connection that has actions, with how many it does without asking, beside the
actions of the one open: those you allowed, by space, then those that ask, in the space chosen, with a search.

- A level beyond what an action may ever have can't be chosen.
- "Ask me" removes a rule; a rule for one person can also be set to ask, or removed.
- `?open=` takes a connection, or a rule, whose control is then focused; its connection stays open once the rule is
  taken back.
- **Work I take** is an entry of its own (`?open=work`): each kind of work with its one space, "Ask me" or "Tell me
  after", never "Just do it".

### Theme

`web/src/routes/settings/theme.tsx`, from `setup-theme.js` (features §23, tech §1.19): light or dark, saved under
`jess-mode` on the device; and the user's theme:

- Use my theme (on or off, with the day it was kept), the next version's files with their sizes and Remove, a place to
  drop or choose CSS, fonts and images, and Preview, once the draft has a `theme.css`.
- The live theme, while it is on, is one `<link>` to `/api/theme/live/theme.css?v=<when it was kept>`, last in the head
  and in no layer (`web/src/lib/theme.ts`), loaded by the frame only, so the sign-in screen never has it.
- The device remembers it (`jess-theme`), and the service worker keeps its files, so it shows offline too.
- Preview shows the draft in this tab alone, with a bar on every screen (`web/src/shell/theme-preview.tsx`) counting
  down to going back, Back to before and Keep; going back is a timeout of the theme's module, which a stylesheet can't
  stop, and a reload ends the preview.
- `?theme=off` leaves the theme out of that tab until it is closed (sessionStorage).
- Signing out forgets the theme and its cached files.
- The theme's `theme.json` (D61) names the assistant and gives its logo and icon: `useAssistant()` gives them to the
  wordmark, the menu, the copy of every signed-in screen that names the assistant, and `Logo` and `PencilImage`, which
  show a custom logo as a plain `<img>` of the same size; the page's title and icon links follow.
  - A preview shows the draft's name and logo, never its icon; the device remembers the live one's (`jess-theme-json`)
    for offline.
  - The sign-in screen and the onboarding's sign-in step say Jess.
- Not yet: Jess writing a theme, and its skill (later); the theme's history (with the data repo).

### Updates

`web/src/routes/settings/updates.tsx`, from `setup-updates.js` (tech §1.10): the version running and the one waiting,
Install it at night or Ask me first (`update_mode`), `jess update`, and the history with each version's notes, plain
text shown as text (`release-notes.tsx`). In the Inbox, the card of kind `updates.install` has the install icon, its own
foot, and beside it what changed and a link back here (`web/src/routes/inbox/update-card.tsx`).

## The onboarding

`web/src/routes/setup/`, from `setup-onboarding-1.js` and `-2.js` (features §4b): one step at a time with the tally and
its place in the count, the step's button, Skip for now and Back; the wordmark leaves at any step.

- Each writes through the API, so going through it again shows what is there and creates nothing twice.
- Where it continues is read from Jess, so another device opens the same step.
- The last step finishes it and opens the Inbox.
- The frame sends what a release added once you finished, for its Inbox cards.
- Not yet: the other steps of §4b, each with its milestone; looking up the home address.

### Its steps

The steps of this release:

- Sign in with the setup code (`/setup/sign-in`, without a session, which creates the passkey; a fresh Jess sends anyone
  signed out there).
- About you (name, home address, the time zone read from the device).
- Recovery kit (the command to run on the server, and the check code, which saves the current version).
- Models (`models-step.tsx`: OpenRouter's guide and Check the key; once it passed in this visit, the main and the cheap
  model, each with its price, those for brain search and reading aloud, which can be left out, and the limit a month,
  $20 until changed).
- What to help with (spaces, and labels for the parts of your life).
- Calendars and mail (connect Google, with Add another account, and Mail for an account without it).
- Your windows (the windows editor; Use this week confirms it, changed or not, and Skip leaves what Jess starts from).
- Brain dump (`brain-dump-step.tsx`: beside it, [Bring it over](#bringing-things-over); what is on your mind, by voice
  or typed, kept as any note, then What I understood, its review; Continue doesn't wait for the sorting; what was pasted
  counts as from outside; without a model it says so and leads to Models, then comes back).
- First plan (`first-plan-step.tsx`: the [rest of the week](replanning.md#the-first-plan), planned each time the step
  opens and shown by day, with how many tasks wait for a time; Put it in my calendar writes it, with Undo, or shows a
  new one when something changed since; with no task, no calendar or nothing placed, it says so and Continue leaves it
  in Settings).
- Routines (`routines-step.tsx`: [the brief and the wrap](brief-and-wrap.md#how-they-come), and
  [the weekly review](weekly-review.md), each with its time and a switch, on until you turn it off there; Keep these
  turns them on together).
- Trust (`trust-step.tsx`: when Jess acts alone and when it asks; nothing to choose).
- Browse from home (`home-route-step.tsx`: what it changes, then the same guide as in Settings; optional, and its Inbox
  card is [Jess's own](home-route.md#the-card), not that of a new step).
- Backups (Set up opens the bucket's setup in Settings).

### The step Routines

`routines-step.tsx`: the routines [Jess ships](routines.md#those-jess-ships), each with its time, which opens what sets
it, and a switch, which pauses and resumes it.

- One that never ran shows on, and goes on once you keep the card (`POST /api/routines/keep-shipped`), unless you turned
  it off there.
- Someone who finished before the step was there gets its card.
- Under them, Allow notifications (`reach-you.tsx`) asks this device's browser, and says what to do when it blocks them
  or can't show any, as Settings, Notifications does (`web/src/routes/settings/this-device.tsx`).

## Setup guides

`web/src/guides/` and `web/src/components/guide.tsx` (features §18c, tech §5.6): what you set up outside Jess, as typed
definitions one component draws, with the pages to open in the sentence
([how to add one](../guides/frontend-screens.md#adding-a-setup-guide)).

So far:

- The backup bucket's (Cloudflare R2, Backblaze B2 and another S3 provider).
- The outside heartbeat's.
- Google's, for a personal and a work account (`google.ts`), whose links open the app's own project once the client ID
  is known.
- The Google Maps key's (`maps.ts`), whose links open the key's own project once a refusal named it.
- OpenRouter's (`openrouter.ts`), whose test tells a wrong key from an account without credit and from a key that used
  up its own limit.

## Bringing things over

`web/src/routes/imports/`, from `daily-4-chats.js`, `daily-1-parts.js` and `setup-onboarding-2.js` (features §4b,
[the API](imports.md)). It has no page of its own: a chat starts and follows it, and the Inbox has a card for each part.

- **Attaching** (`add.tsx`): "Bring files over" under the field of a chat in Chats, also of one not started, which it
  starts. A part of a routine that is a chat doesn't have it, as nothing there shows how it goes, nor does the chat of
  another agent. It asks where the files come from, guessed from the name (`source.ts`), as the next export is compared
  by it.
- **Sending** (`web/src/lib/dump-send.ts`): in pieces of 8 MB, from this tab and whatever screen it shows. After a cut
  it goes on by itself, from what Jess says it has. A tab closed meanwhile forgets the files: the chat then asks for the
  same ones, by name and size, and goes on from there. Once Jess has read them, the tab asks it to go through them, also
  when the answer to the last piece was lost; if the tab was closed, the chat has "Go through it".
- **In the chat:** what was added and how far it is, in its place among the messages (`in-chat.tsx`). An app Jess reads
  itself (`from_app`) shows there as [its work](chat.md#work-in-the-background), and never as files of yours, also once
  it is read. Beside it, on its other side on a phone, the parts of the imports under way, or else of the last one gone
  through, and where each is, live, with Open the first, Pause or Go on, and Delete it now, which asks first
  (`parts-panel.tsx`).
- **The card of a part** (`part-in-inbox.tsx`): its questions first, which change the card in place, then what each
  thing becomes, grouped, with Skip, then what is left out, folded, with Keep. A file Jess could read nothing in has no
  Keep. Keep has the count, and waits for the skips still being saved. While a question is open, no key adds the part.
  Beside it: where it comes from, how it was read, and the parts that are left.
- **Its look is one component** for every kind (`web/src/components/part-card.tsx`): it takes groups of things and
  words, so another kind needs none. Over 10 things it shows 6, then all on demand, and the browser lays out only the
  rows in sight (`content-visibility`).
  - The API has parts of tasks, of rules, of notes, and of jobs, scripts and skills, each with what it becomes.
  - Of a note, the card shows its name and why: not yet its text, the page it is added to, nor the lines left out of it.
  - Not yet either: how far the writing of a script or a skill is.
- **In the onboarding** (`bring-it-over.tsx`): it saves what is typed, counts as the step, and opens the chat, which has
  "Go on with the setup" until that is finished. Someone who finished before gets it as a card, "Something new", once
  models are picked.
- **Tests:** `part-in-inbox.test.tsx`, `in-chat.test.tsx`, `brain-dump-step.test.tsx`, and the journey
  `web/e2e/bring-over.spec.ts`.
