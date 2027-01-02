# Adding to the screens

What to write for a new screen, page, step or guide, and how cards and captures are shown. Part of the
[front-end guide](frontend.md).

## Adding a screen

The navigation is built from `web/src/screens.ts`, so a screen is listed only once it exists, and never before (the
plan, First use).

1. Write it in `web/src/routes/<screen>/`, from its approved mockup. Its route is a child of `frameRoute`
   (`web/src/shell/frame-route.ts`), so it is in the frame and needs a session.
2. Export it as a `Screen` (`web/src/shell/registry.ts`): the route, its other addresses if any (`more`, such as the
   whole page of a project, `/projects/<id>`), and its entry: the label, the address, the icon, a tab or Jess's menu,
   and its `order` among them (the comment of `ScreenEntry` gives each screen's).
3. Add it to `SCREENS` in `web/src/screens.ts`. The router adds its route, the header and the phone show its tab or menu
   entry, and `/` opens the first tab.
4. When it shows one task or project, call `useItemOnScreen(id)` (`web/src/shell/chats-context.ts`), `null` while none
   is open: a chat started from the Jess bar is then about it.
5. Show words that may be someone else's (an email, an event, a name) as text, and a link that comes with them with
   `<OutsideLink>` (`web/src/components/outside-link.tsx`): it is a link only at an `https` address.

`web/src/routes/activity/screen.tsx` is the example; `web/src/routes/projects/screen.tsx` has three addresses. Test the
screen through the router (`renderAt` of `web/src/test/app.tsx`, with `serve` and `fakeEventSource` of
`web/src/test/fakes.ts`).

## Adding a settings page

A page is a `SettingsPage` (`web/src/shell/registry.ts`): its id (its address, `/settings/<id>`), its title, the line
under it in the phone's list, and its component, which shows the page's content only: the frame gives the list, the
title on a phone and Back. Add it to `SETTINGS_PAGES` in `web/src/screens.ts`, in the order of `setup-settings.js`.

- A page reached from another one gives that page's id in `under`: it is not in the list, where the other stays marked,
  and it shows `<PageFrame back=…>` (`web/src/routes/settings/connect-page.tsx`), as `home-route.tsx` does.
- To ask before leaving a page with text not saved, show `<AskBeforeLeaving unsaved={…} />`
  (`web/src/shell/ask-before-leaving.tsx`), which also asks before another `?open=` of the same screen; `<LeaveIt>` is
  the button that closes what is being written.
- Settings joins Jess's menu with its first page.
- The pages are in `web/src/routes/settings/` (`pages.ts` lists them); a setting changes with `useChangeSettings()`
  (`data.ts`), which shows the change on the undo line and gives every screen the new settings at once.

## Adding an onboarding step

The onboarding (features §4b) is a list of steps, `SETUP_STEPS` in `web/src/routes/setup/steps.ts`, fixed in each
release. A milestone that sets something up adds its step there, in the same change, and nothing else in the app: the
wizard, its count, Back and Skip, where it continues, Settings, You and the Inbox's card read the list, and none of them
names a step.

1. Write its screen in `web/src/routes/setup/<step>-step.tsx`, from its approved mockup: what Jess says (`<Say>`), the
   card, then `<StepEnd go="…" />`, inside a `<form>`. What has forms of its own, such as the windows editor, goes
   beside that form, never in it. The wizard gives the count, Skip and Back around it.
   - Its form sends with `useStepSubmit(send, refusal)` (`web/src/routes/setup/step.ts`): `send` writes through the API,
     as every write does, then the wizard goes on; throwing a `StepRefused` stays, saying why.
   - The screen shows what is there already, so going through it again changes it and never creates it twice.
2. Add a `SetupStep` to `SETUP_STEPS`:

| Field | What it is |
| --- | --- |
| `id` | Stable, never renamed: Jess stores it with what you skipped, and the step's address is `/setup/<id>` |
| `order` | Its place, in the order of §4b: the comment of `SetupStep` gives each step's |
| `title` | Its name in Settings, You |
| `done` | How it knows it is done, read from what it sets up: `doneWhen(query, (data) => …)`, with a `liveQuery`, so every device agrees. When no data tells, as your windows are there from the start and a brain dump is a note like any other, the step's button sends `POST /api/onboarding/confirm` and `done` reads that mark from `onboardingQuery` (`progress.ts`) |
| `skip` | `{}` for Skip for now, `{ label, note }` for other words and a note beside it, `false` when it can't be skipped |
| `screen` | The step's component |
| `news` | The question and line of its Inbox card, for someone who finished before the release that adds it; `false` for a step whose card Jess raises itself |
| `when` | Who the step is for, when not everyone, as `done` is written: until its data says so, it isn't in the wizard, its count or Settings, and finishing doesn't mark it as met |
| `wide` | As wide as a week, for a step drawn on one |

A feature worth trying gets a `Feature` in `FEATURES`, beside it: its id, the card's words, the step that sets it up
and, when it isn't for everyone, `when`: what in the data says that it is for you.

### What follows from the list

`/setup` opens the first step neither done nor skipped, on any device; `/` opens it too until the onboarding is
finished, which the last step's button does (`POST /api/onboarding/finish`, with the id of every feature and of every
step that is for you).

- Skip records the step as skipped (`POST /api/onboarding/skip`), and Settings, You lists it with Set up until it is
  done.
- Once you finished, the frame sends this release's steps not done and the features that are for you
  (`POST /api/onboarding/news`), and Jess raises one Inbox card for each you never met, once: "Set it up" opens the
  step, then the Inbox again; "Skip for now" leaves it in Settings.
- Sign in is the one step shown without a session (`open`), at `/setup/sign-in`: on a fresh Jess (`GET /api/setup`
  answers `fresh`), anyone without a session is sent there instead of `/sign-in`.

**Test it** through the router with `fakeOnboarding` of `web/src/test/fake-onboarding.ts`;
`web/src/routes/setup/setup.test.tsx` adds a step to the list in a test and finds it in the wizard and on the card. The
[end-to-end journeys](end-to-end.md) name the steps: add the new one's id to `STEPS` in `web/e2e/journey.ts`, or the
Inbox may offer it as news in the journeys that start signed in, and go through it in `web/e2e/onboarding.spec.ts`.

## Adding a setup guide

A setup guide is for what the user makes on someone else's site: a bucket, a key, an app (features §18c,
[tech §5.6](../spec/technical/05-connectors.md)). It is plain data, and `SetupGuide` draws every one.

1. **Define it** in `web/src/guides/`, as a `Guide` (`guide.ts`), and add it to `GUIDES` in `all.ts`. Providers of one
   thing share their fields and test, and differ in their steps: see `bucket.ts`.
2. **Steps:** one action each, a verb first, with the page to open linked in the sentence (`{ text, href }`). Take the
   address from the provider's own documentation, HTTPS, and open it before you commit. A value to take there goes in
   `copy`; what to do once it is there, in `then`; what to bring back, in `fields`, with `secret` for a key, and `hint`
   when it doesn't stay in the vault.
3. **The test:** a line for each check once it passed, and for each problem the API can answer, its words and the number
   of the step that fixes it. Its note names that step or links its page; with `again`, the screen puts a button beside
   it that takes the step again. The types refuse a problem left out. What can't be tested says why (`none`).
4. **The screen** shows `<HelpedGuide guide values results onTest />` (`web/src/routes/chats/guide-help.tsx`: a
   `SetupGuide` with Help me with this, which tells the chat what `results` found) and, once tested,
   `<GuideResults test results />`, which shows a problem that stopped several checks once.
   - The secret typed is given to `onTest` and is in no state: send it with `saveValue`
     ([Secrets](frontend.md#secrets)), then call `clear`, `onTest`'s second argument, once it is saved. Until then its
     field keeps it, so a failed test is tried again without typing.
   - When the guide ends elsewhere than in its own test, such as a sign-in, its `end` takes the button's place, and
     `stopped` tells the help why that failed.
   - Findings shown on a page of their own go in `<HelpBeside>`, never inside a form.
   - `after` shows something to choose after a step, by its number.
   - `inside` ends a step itself with what only Jess knows, such as the computers of your tailnet
     (`home-route-guide.tsx`).
   - `saved` gives what to show in place of a field Jess has already, and `onTyped` tells what is typed in a field,
     never in a secret one, for links that depend on it, or another field, which `fillIn` (`web/src/lib/fill-in.ts`)
     fills.
5. **Show it** in the gallery when it uses something no other guide does.

`guides.test.ts` checks every guide: no image, links in HTTPS and never to a code host, and each problem naming a step
that exists. Instructions live in the guide, beside the fields they fill, never in a page elsewhere.

To open another site's sign-in, use `leaveFor(address, from)` (`web/src/lib/leaving.ts`): you come back to the page
`from`, or to Settings, Connections when it is null. The provider's redirect always opens Settings, Connections, whose
route goes on to `from` with what the redirect brought in the address: the page reads it with `connectSearch`
(`web/src/routes/connect/search.ts`). Opening Settings any other way forgets `from`.

## Decision cards and offline answers

- **Rendering:** `web/src/routes/inbox/card.tsx` draws a card from its typed payload:
  - Choose, confirm and fill in with `DecisionCard`, approve with `ApprovalCard` alone (D44), which only
    `approve-card.tsx` fills, from the payload and never from `beside`.
  - A routine that keeps failing (kind `runs.failed`) and a script Jess couldn't mend (`scripts.stuck`) with
    `FailureCard`.
  - An account that can't be read or whose sign-in ends soon with `AccountCard` (`account-card.tsx`).
  - A text that seems to give orders with `InjectionCard` (its passage plain text, never Markdown).
  - An effect Jess can't be sure of with `FailureCard` (both in `effect-cards.tsx`, with what is beside them and beside
    an approval).
  - Each `ButtonAnswer` names its `action`, which gives its icon; one with `onOpen` opens something ("Change it",
    "Replace the key") and answers nothing, so the card stays.
  - Mail's cards that aren't approvals are in `mail-cards.tsx` and `mail-day.tsx`, what sits beside them in
    `mail-aside.tsx`; `Changeable` (`text-change.tsx`) lets a card's text be written again in its place.
  - What was found in outside material (kind `captures.proposals`) is a `FoundCard`, filled by `found-card.tsx`, with a
    Skip for each thing; while its things can't be read, it is the plain `DecisionCard`.
  - A template it doesn't know says so and has no answer.
  - Plain text is text; Jess's Markdown goes through `<Markdown>` (`web/src/components/markdown.tsx`), which makes
    elements, never HTML, headings and tables included, and links only to `http` and `https`.
- **Beside a card:** what a card's kind keeps beside it (`beside` in `GET /api/decisions`) is drawn by
  `web/src/routes/inbox/beside.tsx` (an account's by `account-card.tsx`, the plan's by `plan-cards.tsx`, with its words
  in `plan-words.ts`, a change of model's by `model-aside.tsx`, with its words in `model-words.ts`, the home route's by
  `home-route-aside.tsx`, the work Jess takes by `work-cards.tsx`, a trip's and another time zone's by
  `trip-cards.tsx`).
  - The schedule rule a line of yours would be is drawn in the card itself by `web/src/routes/rules/offered.tsx`.
  - Its words and foot by `time-words.ts`; its icon and line in a list by `row-words.ts`.
  - Add what sits beside a new kind to `CardAsides` (`asides.tsx`), which the Inbox and
    [a chat about a card](../as-built/chat.md#about-an-inbox-card) both show: it draws nothing for the other kinds.
- **On another screen:** `ShownCard` (`shown-card.tsx`) draws a card with why its answer came back, and
  `useAnswerCard(back)` (`use-answer-card.ts`) answers it and opens what the answer asks for, coming back to `back`
  after a setup step. The Inbox uses them, and so does `Answers` (`web/src/routes/today/answers.tsx`), which draws cards
  in place in Today and in Settings, How to work with me: an answer does the same in each. `/inbox?open=<card id>` opens
  the Inbox on a card.
- **Answering:** `useAnswers().answer(card, answer, label)` (`web/src/shell/answers-context.ts`, provided by the frame).
  The answer is kept in IndexedDB with its idempotency key and the card's version (`web/src/lib/offline.ts`), then sent;
  the line shows Jess's summary with Undo, or, when what the yes allows waits (`held_s`), the card's title and the
  seconds left.
  - What can't go now (offline, updating) waits, says "Saved here", and goes in order when the device is back online,
    when Jess is back, or when the app opens again; Undo before that takes it out of the queue.
  - A refused one (`stale_decision`, `calendar_unread`, a pasted key, or an answer that no longer fits) comes back in
    `refused`, with why.
  - One sent whose card is still open (`open`) came too late to be done: the Inbox is read again, and the card shows
    what can be answered now.
- **Keys:** questions answer with `one` `two` `three`, approvals with `yes` `change` `no`: two lists of actions, so they
  never share a key; `talk` opens the chat about the open card. A card asking for a yes that opens in place of an
  answered one, in the Inbox or in a chat, ignores presses for a moment (`ARMING_MS`, `answering.ts`), so a second tap
  can't approve it. No key sets the tick "Don't ask again"; shortcuts still work while it has the focus, and the space
  bar ticks it.
- **Read offline:** the Inbox's query and Today's (`networkMode: "always"`) fall back to the last Inbox and the last day
  saved when Jess can't be reached; the screen then says from when it is. The saved day may be of an earlier one: show
  its date, never call it today. The last brief and wrap do the same (`lastRunQuery`,
  `web/src/routes/routines/runs.ts`).
- **Signing out:** when the session is found ended (`sessionEnded`, `web/src/lib/session.ts`), the saved Inbox, day,
  brief and wrap, the names of projects and labels, the queue of answers, the undo line kept in the tab, and their
  queries are forgotten. What was added and not sent yet stays ([below](#adding-things-and-the-microphone)).

## Adding things and the microphone

- **From a screen:** `useAdding()` (`web/src/shell/adding/context.ts`, provided by the frame) opens the panel (`show`),
  adds (`addText`, `addFile`) and records (`record`). `<MicButton>` and `<AddButton>` (`mic.tsx`) are the two ways in;
  `chat` gives a mic the chat its words go to.
- **On the device first:** never send a capture yourself. `keep` it (`web/src/lib/captures-kept.ts`; `keepFile` for a
  file, with its content), and `sendKept()` sends it (`captures-send.ts`, a file with `upload.ts`, which says how much
  went), one text and one file at a time across tabs and the service worker.
  - Its id is made on the device by `newId`, counts up, and is its idempotency key, so sending twice adds once.
  - Never send a file over `MOST_FILE_BYTES`, the most the server can be set to take: far over it, the server stops
    listening, which looks like a lost connection, and the file would be sent again for ever.
- **A file's or a thread's words** are someone else's, their names included: show them as React's text, never as HTML or
  Markdown. `PassageLink` (`web/src/routes/sources/passage-link.tsx`) is the way to a passage: in the app for a file, in
  Gmail for a thread.
- **One database:** every store is in `web/src/lib/device-db.ts`; a new one raises its version there. The service worker
  opens it too, so nothing it imports may touch the page.
- **Signing out** keeps what was not sent yet, unlike the answers: only this device has it.
- **Tests:** `fakeCaptures` and `fakeMicrophone` (`web/src/test/fake-captures.ts`) are a Jess that can be out of reach
  and a microphone that hears.
