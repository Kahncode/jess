# Today, the weekly review, the Inbox and notifications, as built

What you see of the day, and what asks for you. Part of the [front end](frontend.md).

## Today

`web/src/routes/today/`, from `daily-1-today.js` (features §19b): where the app opens. Side by side on a computer, in
one column on a phone.

- **What to decide today** (`answers.tsx`): the Inbox's own cards of its Today group, drawn and answered by the same
  code (`shown-card.tsx`, `use-answer-card.ts`), so an answer here is the same as there. An approval opens in the Inbox
  (`/inbox?open=…`), where all it does is shown. Several cards are open at once, so none shows a key. After an answer,
  focus goes to the next question. The rest is under Can wait: three, then how many more.
- **Your day** (`your-day.tsx`, `arrange.ts`): `GET /api/days/{day}` ([as built](days-and-week.md#a-day)) for the
  device's time zone: whole days, then tasks, events and travel in order, then what has no time yet; the next open task
  circled. An appointment over midnight says since or until when. A trip with no known time isn't shown.
  - A tick finishes the task and unticking undoes that change, which gives back its time; a task with open ones under it
    asks first. "Add to today" makes a task on the day alone, in the space chosen or the first. All done, the day is
    finished, and tomorrow is beside it on a computer.
  - The line under its date says which event is still to come, else until when the one under way lasts (`words.ts`);
    "First thing tomorrow" passes over what began today.
- **Time to spare:** what is free in your windows from now on; not said when a calendar can't be read or there are no
  windows.
- **Ready for you, What I'm doing** (`parts.tsx`): the runs that ended today with something to deliver, and those under
  way, a replan among them. Not drawn when empty.
- **Midnight:** `useNow` (`web/src/shell/now.ts`, shared with the Week) moves on as each minute begins, and when the app
  is looked at again; the day then changes, and the Inbox's groups are read again.
- **Offline:** the last day seen, read only, saying from when; one of an earlier day has its own date as its title.
  Answers wait as in the Inbox.
- Not yet: check-ins, chats under way (M6).

### The morning brief and the evening wrap

- **The morning brief** (`brief.tsx`, `brief-parts.ts`): over Today on its own day until Close, then behind "Read this
  morning's brief"; closed is kept on the device (`jess-brief-closed`). Its parts in up to three columns, those with
  nothing to say left out; "Your day" and "To decide today" aren't repeated, as Today has both, but for the day when no
  first lines were written. Each row opens its thing. What slipped is read live, with "I did it"; what Jess did has
  Undo. No pencil on it.
- **The evening wrap** (`wrap.tsx`, `wrap-tasks.tsx`, `wrap-send.tsx`): in the place of Today from the time it comes
  until midnight, or until 04:00 when it comes after midnight.
  - Its questions as cards.
  - What slipped, with why, its new time, "I did it", Change (its block in the Week, else its page) and one Undo for all
    the new times.
  - What got done, some with how long it took, and Undo on what [Jess finished](own-tasks.md), and on what it
    [began by itself](work-offers.md).
  - The messages to send, each opened in WhatsApp or Gmail, which takes it off the list, or on its card in the Inbox
    when it has no address to open.
  - Tomorrow; then your own parts.
  - The title counts what is done and slipped as it is now.
- **A part of your own that asks** (`routine-part.tsx`, `use-brief.ts`): the card of its question is answered in its
  place.
- **What a run showed** (`web/src/routes/routines/runs.ts`, `routine-rows.ts`): a row's words, which may be someone
  else's, are only ever React text. Its address in Jess is made from what it is about; an email or a message opens on
  the web only at an `https` address. What a part of your own ended with is Markdown, as in a chat.
- **Offline,** the last brief and wrap are read from the device: a brief of an earlier day is behind "Read the last
  brief".
- Tests: `brief.test.tsx`, `wrap.test.tsx`, and the journey `web/e2e/wrap.spec.ts`.

## The weekly review

`web/src/routes/review/`, at `/review`, from `daily-7-review.js` ([the API](weekly-review.md)). On a computer, its parts
on the left and the one you are at beside them; on a phone, one at a time, with a way back to the one before.

- Any part can be opened again, and where you are is kept by Jess, so another device goes on from there. Going on moves
  the focus to the next part's title.
- The suggested objectives you were shown are settled when you go on from them, plan the week or end the review,
  whichever way you got there; ones you never opened aren't chosen.
- A number only you know is typed in its loose end, with a comma or a point. A part with nothing to say isn't there.
- **Its parts:** last week, with Change to correct what came of an objective; the loose ends, each a question answered
  once, with Undo; next week's objectives, already ticked, going on keeping the ticked ones (what you untick is kept on
  the device until then, `use-ticks.ts`); the plan as written, what didn't fit, and one Undo.
- **A part of your own** is its chat, in its place, with the chats' own composer
  (`web/src/routes/routines/part-chat.tsx`); Skip it this week goes on without it.
- **Its card** in the Inbox: Start the review opens the page and answers nothing, Skip this week ends it, and what is in
  it is beside the card.
- Tests: `review.test.tsx`, and the journey `web/e2e/review.spec.ts`.

## The Inbox

`web/src/routes/inbox/`, from `daily-2-inbox.js`: the open cards in Today, This week and No rush beside the card open;
on a phone, one card at a time, with its place, Previous, Next and All.

- The four templates are drawn from their typed payloads, approvals in their frame alone; an unknown template says so
  and takes no answer.
- One tap answers, the next card opens, and the line under the pane says what happened, with Undo.
- Keys: `1` `2` `3` for questions, `y` `e` `n` for approvals, `c` for "Talk about it", under every open card
  (`talk-about-it.tsx`), which opens its chat, `j` `k` to move, `z` to undo; a card asking for a yes that takes the
  place of an answered one ignores presses for 600 ms.
- Answers wait in IndexedDB while offline or while Jess updates, and go in order when it can take them, also after the
  app was reopened; a refused one brings its card back with why. The last Inbox read is shown offline, saying from when.
- A card answered elsewhere leaves as it happens.
- "Try it now" has the run icon everywhere.
- A card about a new setup step opens that step on "Set it up", then comes back.
- Not yet: what other cards are based on beside them; for a late reminder, when Jess went offline and why, and for a
  failure, what waits on it: Jess doesn't record them yet.

### What Jess learned and the work it takes

- What Jess learned (`learning-cards.tsx`): beside a label it suggests, the tasks that would get it; beside a kind it
  offers to add without asking, what changes and where to take it back.
- The work Jess takes, from `daily-1-work.js` (`work-cards.tsx`, [as built](work-offers.md)): an offer with its tick,
  "Don't ask again to …", off on each new card and sent only with the suggested answer; beside it, the task and what
  Jess would do with and without your yes.
- Finished work with a choice, a question and work that couldn't be done have beside them what was found so far, as
  Markdown, the task, and Show work with the steps, the time and the cost.
- The offer to stop asking has your last answers, and where to take it back.
- A [rule in your own words](scheduling.md#rules-in-your-own-words) (`own-rule.tsx`): beside it, "Your week with it",
  the days that have something, with the times it rules out or would rather not have, your events, and what is planned
  there and would move.
- The [rules of your time off](time-off.md#what-is-still-fine) (`time-off-rules.tsx`): beside them, "Your days with
  these rules", the day before, a typical one and the day you are back, with what is off, open and planned.
- A [trip](trips.md#on-screen) (`trip-cards.tsx`): beside it, what it changes and three of its days in its time. The
  tasks that wait for home are ticked on their card, and a device in another time zone has what each answer does.
- A question about something you added (`added-card.tsx`) has beside it what you said, with the words it is about in
  bold, what is already sorted, and See all of it, the review.

### Reminders, routines and the plan

- The time engine's cards, from `daily-1-reminders.js` (`beside.tsx`, `time-words.ts`):
  - A reminder with its bell, "You asked for today 14:30" under its answers and, beside it, the task with when you set
    the reminder and Change it (the item's page), or, late, why it is late, until when Jess was offline.
  - The missed card with what was missed, the reminders that came anyway, and "No answer means I skip them, at 12:00".
  - A routine that keeps failing as a `FailureCard` (its failed mark, plain buttons Try it now and Stop reminding me),
    with what happened and "Show work" holding the run's output.
- A task put off three times (`plan-cards.tsx`): the times it had beside "What is in the way?", and the answer opens its
  chat, or leaves it in Chats when it was sent more than 10 seconds after the tap.
- The cards about the plan, from `daily-1-planning.js` (`plan-cards.tsx`, `plan-words.ts`): a task that doesn't fit
  before its due date, with the task and why the days until then are full beside it; times to say yes to, with what
  would change from when to when.
- An answer that came too late leaves the card, with what is free now.

### Models, backups and accounts

- A change of model (`model-aside.tsx`, `model-words.ts`): the two side by side, by score, prices and last month's cost,
  whatever is known of either.
- Backups, from `daily-1-recovery.js` (`backup-cards.tsx`):
  - "Backups to your bucket failed twice" with Try it now and Replace the key, which opens the bucket's setup and leaves
    the card until a copy works.
  - "Delete old backups" with why and what isn't deleted beside it, and Change it, which opens how many months to keep
    under the card.
  - "I can't restore the backup in your bucket", when the monthly test failed, with why behind Show work, and See your
    backups, which opens Settings and leaves the card.
- "I can't read your personal calendars", from `daily-1-signin.js` (`account-card.tsx`): since when and why by the typed
  problem, which account, when it was last read and what still works beside it; Reconnect and Open Connections answer
  nothing, and the card leaves once the account works.
- A sign-in about to end has Reconnect too, and Leave it, its one answer.
- "Save your recovery kit" (`kit-card.tsx`, from `daily-1-recovery.js`) has the command and the check code, with why it
  matters beside it; a wrong code says so, and it leaves only once the right one is typed.

### What Jess would do outside

- What Jess would do outside, from `daily-1-permissions.js` (`approve-card.tsx`, `effect-cards.tsx`, `effect-words.ts`):
  the approval has the tick, in the API's exact words, off on each new card, set by no key and never beside a warning;
  "Change it" asks what should change, under the frame, and is a no with that as its reason; beside it, what you asked,
  with the chat, and what the tick means.
- An address that doesn't fit the person carries a large warning (D133, from `daily-1-warnings.js`): what is wrong takes
  the title bar in amber and the row in the list, the addresses are compared in large type with the difference marked,
  and the action's title moves under them.
  - The usual address comes first when there is one, else no; no button is the main one, there is no tick and no "Change
    it", and only no has a key, so `y`, `e` and digits do nothing.
  - An address that is only new has a note under it.
  - Beside them (`recipient-words.ts`): where the address comes from when you know another one, else how to ask the
    person first and what was checked, with "Couldn't check" where it wasn't.
- Beside a meeting agreed by email, the email that settled it, read from the mailbox when the card is open, as plain
  text (`email-words.tsx`), and what was checked: your calendar then, and the length with what it is based on
  (`meeting-words.ts`); beside a reply, a link to How you write.
- `approve-card.tsx` alone fills the frame, from the payload alone (`web/tests/rules.test.ts`).
- "Prompt injection warning" (`web/src/components/injection.tsx`) is a card of its own, never that frame: where the text
  was found, from whom, and the passage as plain text, in which no tag or link works; "Ignore it" is the main button.
- "I can't tell if…" says when Jess was cut off, with what you approved and the event in Google Calendar beside it.

### Mail in the Inbox

- **Mail,** from `daily-1-mail.js` (`mail-cards.tsx`, `mail-day.tsx`, `mail-aside.tsx`, with their words in
  `mail-words.ts`; [as built](mail-replies.md)).
  - "Write a reply to …?" is a question with "always", never the approval's frame, as nothing leaves with its yes.
  - A reply that is ready is the approval, with the text the yes sends quoted in it, and beside it the email it answers,
    read from the mailbox when the card opens, and what was checked.
  - With drafts only, a plain card opens the draft in Gmail, which answers nothing.
  - A message for WhatsApp opens there, which is the answer; without a number, it is copied.
- **"Change it" on a draft or a message** (`text-change.tsx`) answers nothing: the form under the card sends what should
  change, the card says it is being changed, with its chat, then shows the new text in place, or, when the chat's turn
  ends without one, that it wasn't changed. An edit made in Gmail shows by itself.
- **The day's mail:** both groups, the first three of each until Show more, each email with the button that says
  otherwise. A row stays where it was once corrected. Beside it, what Jess learned from you.
- **Orders from strangers:** each passage with its own "Read it anyway", then one button to ignore them all.
- An email's sender, subject and text are React text alone, on sunken paper, and a link of a card opens only when it is
  `https` (`mail-cards.test.tsx`).

## Notifications

The API: [what may notify you, and how](notifications.md).

- **On the device:** the service worker (`web/src/lib/pushed.ts`) shows what comes under the theme's icon, with Open
  and, where it is offered and the browser has buttons, "Less of this". A press opens the card in the window already
  open, or in a new one, and after signing in when signed out.
  - "Less of this" there doesn't open the app: the notification then says what it waits for, with Undo.
  - What can't be read says "Something needs you". Its text is only ever text, and an address outside the app opens the
    Inbox (`web/src/lib/told.ts`).
- **With the app in front:** the device says so (`web/src/shell/in-front.ts`), and the notice shows over the screen
  (`web/src/shell/notices.tsx`), with Open, "Less of this" and Close. Several at once are one, which names the first
  three and opens the Inbox. It leaves by itself once its card is settled.
- **On its card:** under a card that interrupted you, "Less of this". One answered already opens the Inbox, which says
  so.
- **Why it came:** in Activity, the entry of a notification says why for each thing it told
  (`web/src/routes/activity/why-notified.tsx`).
- Not yet: Slack as a place.

### Settings, Notifications

`web/src/routes/settings/notifications.tsx`, from `setup-notices.js`: the five kinds, what you want less of with Tell me
again, the most a day, the quiet hours your windows leave, and each device, with its details hidden or not.

- The browser is asked only when you turn this device on. Blocked, it says how to allow them; on an iPhone, how to add
  the app to the home screen first.
- Another device can be turned off there, and on only from itself.
- "Tell me when" lists the conditions, each opened in Automations, and starts a chat for a new one.
