# The Brain and automations, as built

What Jess knows, what it learned to do, and what it does by itself. Part of the [front end](frontend.md).

## The Brain

`web/src/routes/brain/`, from `jess-brain.js`, `jess-brain-1-files.js` and `jess-brain-2-forms.js` (features §16,
[as built](brain.md)), at `/brain?open=<path>`, or `new`: the tree beside the page open, one after the other on a phone.

- The tree has what is always in mind on top (Core facts, open first on a computer, and How to work with me, which opens
  its page in Settings), then the folders there are, 30 pages of each until you ask for more; then
  [Skills and Scripts](#skills-and-scripts); `j` and `k` go from page to page.
- Sources, the journal and project files aren't built.
- **A page** (`page.tsx`, `facts.tsx`): its text, then its facts, each with how Jess knows it, with Confirm and Delete
  on those worked out or claimed; at the top, Which is right? (`which.tsx`, from `jess-brain-2-skills.js`) when two of
  them contradict each other, one question at a time, with Both, and Leave it, which changes nothing; Before, the
  entries of its own `History` section; what it links to and what links to it; History, its latest changes; File, the
  file as it is (not on Core facts).
  - Core facts has how full it is.
- **Edit** (`editing.tsx`): the text without its file header (`text.ts`), which goes back unchanged. What you type is
  kept on the device until it is saved or left (`jess-notes-brain:<path>`). When the page changed meanwhile, both
  versions are shown, by the same component as a task's notes (`projects/page/versions.tsx`). A save over the limit says
  by how many characters. A page deleted while you wrote can be added again.
- **New page** (`create.tsx`): a name, a kind (note, person, company or project) and what you know; once added, the page
  opens. What you type there isn't kept on the device.
- **Search** (`use-search.ts`, `search.tsx`): the files, a quarter of a second after you stop typing, with the words
  typed in bold. Only Enter asks Jess: the answer, how sure it is (or that Jess can't tell) and the files it was read
  from, or that none has it. While no search model is picked, a card under the results leads to its pick.
- **Tell me** opens Chats on a new chat that knows the page (`/chats?open=new&page=<path>`); the chat's side panel names
  it.
- **Safe text:** pages, facts and answers go through [the one renderer](frontend.md#tools-and-components), passages are
  plain text. `[[Marta]]` is a link only to a page the API says is there.
- **Tests:** `brain.test.tsx`, `person.test.tsx`, `text.test.ts`, and the journey `web/e2e/brain.spec.ts`.

### A person's page

Besides what every page has, from [their row](people.md) (`person.tsx`, `hours-form.tsx`, and `history.tsx` and
`keep-in-touch.tsx` in `web/src/routes/people/`), between its text and its facts: when they can be reached, with Change;
last contact, the last three times you were in touch, then all of them, read further back as you scroll or by a press,
each with a link that opens it; keep in touch, every 6 weeks or as many weeks as you say; and their addresses, each with
how it is known, with Confirm and Delete on a claimed one.

- Hours and addresses have the day they were said.
- The form of the hours has their days, hours and time zone, other hours on some days, and Any time, which takes the
  hours away; dates with hours of their own, which it doesn't show, stay. The time zone shows only when their clock
  differs from yours.
- Nothing [claims hours](people.md#known-or-claimed) yet, so none are shown to confirm.
- **Opened from elsewhere:** `/people/<id>` (`web/src/routes/people/`) is the address others link to, such as a
  meeting's notes. It opens the person's page here. Someone with none yet is shown there, with their name, their company
  and the same parts. `web/src/routes/people/` also has what these and a task's page share. Tests:
  `people/person.test.tsx`.

## Skills and scripts

`web/src/routes/library/`, from "A skill", "A script" and their drafts in `jess-brain-1-files.js` and
`jess-brain-2-skills.js` (features §17; as built: [skills](skills.md), [scripts](scripts.md)). They are in the Brain's
tree after its folders, at `/brain?open=skills/<name>` and `scripts/<name>`. One that has a change waiting says so in
the tree. The Brain's search doesn't look in them.

- **A page** (`skill.tsx`, `script.tsx`, `parts.tsx`): what it does, how often it ran and failed, and who uses it, each
  a link. A skill has what it was checked against, a script its tests. The file or the code is behind its own button.
- **A change that waits** (`waiting.tsx`) is on top: why, what would be different, and one example, with Use it, Edit (a
  skill only) and Drop it. An update that changed the same lines as you says what is new, what stays yours and what the
  update wanted there.
  - A new one that waits has only this card. A card never shows code:
    [the API refuses it](scripts.md#changes-that-wait).
  - The same change is a card in the Inbox (`inbox/change-card.tsx`), answered by the same writes: one that fails its
    checks says so and stays.
- **What Jess last changed by itself** (`changed.tsx`): "I changed this yesterday", why, before and now, with Undo. An
  Activity entry says the same of each (`activity/own-changes.tsx`), with a link to its page.
- **Editing** (`forms.tsx`): a skill as when it is used and how it is done, a script as its code and tests. What you
  type stays on the device until it is saved or left (`use-edit.ts`). If the page changed meanwhile, nothing is written
  over until you say so. One that can't be used is kept, and the page says that the last good one goes on; what the
  checks said is on the code's side. A script's change they haven't run on yet is said to be unchecked, not failed.
- **The menu** (`menu.tsx`): Pin, Lock, Go back to an earlier version, which opens History, and the one space it is for.
- **Nothing in them can run:** a script's description, name and code are text, and a skill's text goes
  through [the one renderer](frontend.md#tools-and-components) of Markdown.
- **Every change** has Undo on the line. Tests: `library.test.tsx`, with `web/src/test/fake-library.ts`.

### Settings, Skills and scripts

`web/src/routes/settings/skills-and-scripts.tsx`, from `setup-skills.js`: the changes that wait, each opening its page
in the Brain (one to what scripts share has no page, so it is answered there, with what would be different and its
example); the services scripts may use, each with Take back, which names the scripts that stop before it does
(`script-services.tsx`), or with the key that keeps it; and what is parked, with Bring back. Keeping things in order
(`in-order.tsx`) has how often [the upkeep](upkeep.md) runs, and whether Jess
[learns from your work](learning.md#looking-back).

## Automations

`web/src/routes/automations/`, from `jess-automations.js`: everything Jess does by itself (`GET /api/automations`) in
its groups (Running now, Failed, Today, Later, When something happens, Not on yet, Paused), each row with its kind's
icon, a line under it (paused or you are off, until when; not on yet; failed) and its next time; the space
switcher and the kinds
(Routines, Conditions, Follow-ups, Reminders) filter it.

- The pane, beside the list on a computer, and on a phone in its place with Back to the list, says what it does (for a
  follow-up or a reminder on a condition, what it waits for, the deadline, and that its event's calendar can't be read).
  - Its last runs and its facts (When, Uses, and for a reminder May do alone: Always on).
  - Its buttons by kind: Run now, Skip next, Move the next one and Pause for a routine; Try it now for one not on yet;
    Pause for a condition or follow-up; Resume for one paused by itself; Open the task and Remove the reminder for a
    reminder.
- A [thread followed](mail-follow-ups.md) says when an email that asks again comes to the Inbox, and has no Pause, only
  Open the task when a task waits on it.
- Pause opens Skip the next one, Until I resume, or until a day; Move the next one, a day and a time.
- Pause a space opens the space, until I resume or a day; while a space is paused, the top says so, until when, with
  Resume.
- Each change shows Jess's summary on the undo line with Undo, a try's with none (it changes nothing of yours); a
  refusal says why there.
- The list follows the live stream, so a pause from another device shows at once.
- `j` and `k` move.
- A routine that failed because an account can\'t be read has Reconnect Google in place of Run now.
- One that runs has Stop this.
- The line at the top adds what they all cost this month; the pane shows what each time cost, the automation's month
  and, for a routine, the most it may cost a month.
- "Sort new mail" has Your mail (`sorted-mail.tsx`, [as built](mail-sorting.md)): each email, what came of it, "It
  matters" or "It doesn't matter", which shows at once and is undone on the line, "Read it anyway" on one that seemed to
  give orders, and the review of what was found in it.
  - Older ones are read 50 at a time as the end comes into view, or by its button; after a failure, which it says, only
    by the button.
- Uses links to the page of each script and skill it stands on, or says Built in.
- Not yet: Change it by talking (M6), what each may do alone, in Settings, and Delete for anything but a routine you
  added.

### When a script of a routine breaks

`trouble.tsx`, from "Fixing itself" and "Couldn't fix it"; [how it is mended](learning.md#a-script-that-breaks), a card
takes the place of the buttons: "It broke at 14:00. I'm fixing it", with nothing to do, or, once the tries are over, the
Inbox's own card with Leave this one out, Try again and Pause, answered here as there.

- What happened then comes first, with a line for the break and one for what came of it, which stays once it is fixed;
  the parts stay under it.
- The list's line says "I'm fixing it" or "One part needs your answer".
- Each try shows as it starts, by the live stream.

## A routine's page

`web/src/routes/routines/`, from "A routine", "Writing a part" and "Adding a routine" of `jess-automations.js`
([routines](routines.md)).

In the pane of one made of parts (`routine.tsx`):

- **When** (`when.tsx`, its fields in `start-fields.tsx` and `event-fields.tsx`, what they hold and what is missing in
  `starts.ts`, saving it in `use-start.ts`): it follows your hours, at a time you set, or when something happens: new
  mail, a file is added, a meeting ends, only with or from whom and only people of which project, or something you
  describe, picked by hand: a task that is done or changes, an event that ends or changes.
  - An answer to one email, or a task that gets a status other than done, can only be set in a chat, and is a choice
    while the routine has it.
- **What is in it,** or What it does for one of yours (`parts.tsx`), each part on or off, moved and removed with
  buttons, which keep the focus (`part-list.tsx`), with Open for the page of a skill or a script and Edit for what can
  be changed.
- **Add a part** (`add-part.tsx`): something Jess does already, a skill or a script picked from those there are, or in
  your words.
  - What a built-in part or a script takes is a form made from its JSON Schema (`typed-settings.ts`,
    `settings-form.tsx`), and a script that takes what no form can hold says that it is added in a chat.
  - A part of your own (`writing-part.tsx`), with the brain page it is kept on or its template (`kept-on.tsx`), and Try
    it now, which shows what it gives before Save (`trying.tsx`).
  - A script or a skill says when it isn't in use.
- With every part off, the page and the list say so, and Run now, Skip next and Try it now are gone.
- The [goals review](goals-review.md) says when it waits for a goal for the year.
- On the weekly review, known by its `shipped` whatever its parts became, **Things you never get to:** in which spaces,
  and how many a week (`never.tsx`).
- Changes are sent one after the other, each worked out from the routine as it is then (`writes.ts`).
- **Add a routine** (`/automations?open=new`, `adding.tsx`), with the same When and parts: Try it now adds it and runs
  it once.
- One you added has Delete while it is paused or not on yet, except while a part is being written or when it runs isn't
  saved.
- What is typed in When stays while a part is written. Words not saved, there or in a part, are asked about before they
  are lost (`web/src/shell/ask-before-leaving.tsx`), and the pane stays while the list changes around it.
- What the brief and the wrap showed is on [Today](web-today.md#the-morning-brief-and-the-evening-wrap), and
  [the weekly review](web-today.md#the-weekly-review) has its page.
- **Not yet:** what each part of any other routine showed.
