# Chats, adding things and sources, as built

Talking to Jess, and giving it things. Part of the [front end](frontend.md).

## Chats

`web/src/routes/chats/`, from `daily-4-chats.js` (features §9b, [the API](chat.md)), at `/chats?open=<id>`, `new` for
one not started: the list with each chat's state, the conversation, and beside it what waits for your yes, the tasks it
changed, the parts of [what you bring over](web-settings.md#bringing-things-over) and the items or the page of the Brain
it is about.

- On a phone, the list or one chat, whose two sides are a choice at its top.
- The chat of [another agent](agent-keys.md) says so over it, with a link to what its key may do; its messages are under
  its name, and the card of what it asked for names it, here and in the Inbox (`agent-chat.test.tsx`).
- That of a [task you do together](chat.md#a-task-you-do-together), from `daily-3-talk.js` (`together.tsx`), has what
  Jess prepared, when it is, It's done, and Find another time until its time is over: the first free time the Week would
  offer, which pins it there (`together.test.tsx`, and the journey `web/e2e/together.spec.ts`).
- **A reply** (`use-reply.ts`) is followed from its first word, so a reload shows all of it; at its end the chat is read
  again. What it took is under Show work, closed, with the code it ran and what that printed; Undo is a small link. The
  pages of the web it is from are linked under it, by their site, or by their title when several are from one site
  (`sources.tsx`).
- **Work in the background** (`handed-work.tsx`, [the API](chat.md#work-in-the-background)): under the messages, the
  pencil's doodle with the line it is at, live, or what it has while it waits for your yes, and its question as a card.
  - What it makes is beside the chat, "So far" until it reports, and gives that side its name. Its report is a reply
    that says how long it worked.
  - The field's button stops it when it is the only one and no reply is written; otherwise each has its own Stop, and
    its title when there are several.
- **Writing** (`composer.tsx`): Enter always sends. The button is Stop while a reply is written, or work goes on, and
  nothing is typed, though not in the first 0.6 seconds after sending. What waits can be removed. The chat's model is
  picked with its prices, converted from tokens to about so many words, and its cost is beside it.
- **The interview about how you write** (`web/src/routes/writing/interview-chat.ts`, `so-far.tsx`,
  [the API](writing.md#the-interview)): the chat has beside it, for each part, what your emails showed and what you
  answered, or "Not asked yet", and above it the card that saves it at the end. Under its question, which one of about
  ten it is. The words it opens with aren't yours, so they aren't shown.
- **About an Inbox card** (`inbox-cards.tsx`, from `daily-3-talk.js`, [the API](chat.md#about-an-inbox-card)): the card
  in hand is under the messages, and each closed one is a line where it was answered. Beside the chat, "In your Inbox"
  has each card with Answered, Now or Next, then what the Inbox shows beside the card in hand
  (`web/src/routes/inbox/asides.tsx`, shared with the Inbox). An approval that follows another card ignores presses for
  its first 600 ms.
- **Cards:** questions and approvals are the Inbox's own (`chat-card.tsx`), without keys, with the same ten seconds and
  Undo. One whose answer came back says why, on the card as it is now; one that is over stays until you close it. An
  approval asked again after the chat's own stays in that chat. The card of a limit goes once you are under it again.
- **Keys** (`key-cards.tsx`): one taken out goes to the vault through a secure field, or is discarded; one that only may
  be a key goes anyway, or back to its field. Both are in memory only, so a reload forgets them.
- **Help me with this** (`guide-help.tsx`), on every setup guide once a model is set, and beside what the test of a
  Google account found: a chat that is told the step you are at and what the last test, or a refused sign-in, found. A
  screenshot of the page can be attached, pasted or dropped there (`attached.tsx`), four at most in a message and 5 MB
  each: it is shown on your message as from outside, and stays in the field when the message is held back or refused.
- **The mic**, in the Jess bar and a chat's own field: see [Adding things](#adding-things). What you say becomes a
  message of that chat, or of a new one, once it is written down.
- Not yet: Working and Reported back (M14).

### The Jess bar

`web/src/shell/jess-bar.tsx`: in the header, or over the tabs on a phone, where an open chat has its own field instead.
It starts a chat on the item on screen, which a screen names with `useItemOnScreen`.

## Adding things

`web/src/shell/adding/`, from `daily-5-capture.js` (features §5, [the API](captures.md); D108 to D110, D113), on every
screen but the onboarding: the + beside the Jess bar and its key, `q` unless changed in Keys and formats. A panel on a
computer; on a phone, a sheet whose field sits right above the keyboard. What is typed is still there when it opens
again.

- **A line:** Enter saves it on the device and empties the field, whatever the network does.
  - `#` a project, `@` a label and `p1` to `p4` are picked from a list, by keys or touch, or typed whole; only what was
    picked is read, and a date never is. With no network, the list offers the projects and labels seen last.
  - A long text pasted is one note.
  - Files of any kind are attached, dropped or pasted, several at once: a picture up to 20 MB is sorted for what it
    shows, anything else is a [source](sources.md). Its line says how much of it went, then what Jess is doing with it,
    then what came of it.
- **Just added:** each line with where it stands: Saved here, Sorting, then what it became, with Change (its page) or
  See (its review); a file that led to nothing has Open (its source). The planned time is shown when it is this week.
- **On the device first:** every line, picture, file and recording is in IndexedDB with its id, which is also its
  idempotency key, before it is sent, so it arrives once. Texts go in the order typed, and files beside them, so a large
  recording holds no line back.
  - They go when added, when the app opens or is looked at again, when the network is back, every 5 seconds while Jess
    can't be reached, and by Background Sync with the app closed, where the browser has it. The + counts those that
    wait.
  - What Jess refuses says why, with Delete. They stay through signing out, and go after the next sign-in: nothing else
    has them.
- **Recording:** a tap, then Send, Read first or Discard. Held with a finger: letting go sends, sliding left cancels,
  sliding up goes hands-free. It is saved every second, the screen stays on, and the pencil draws the voice. One the
  app's closing cut is offered when it opens again. It can be sent as it is, read first or deleted. One that waits says
  why, with Try now and Delete. A refused microphone says how to allow it.
- **From Android:** the service worker takes what another app shares (text, address, pictures, files) at `/share`, keeps
  it in the same queue, words and pictures as `shared`, any other file as a source, all of it outside material, and
  opens `/today?add=shared`.
  - The server never sees that address. Any page can post to it, so it only ever queues: it opens no chat and answers
    nothing.
  - The icon's shortcuts, Add and Record, open `/today?add=typing` and `?add=recording`. All of them survive signing in.
- **An upload cut off** (`web/src/lib/upload.ts`), or with nothing gone for a minute, starts again whole, with the same
  id, so it never makes two sources. Over 200 MB, a file is refused before it is kept, and one shared from Android
  leaves only a line that says so, with Delete: it is never sent; over what the server takes, it says why. The service
  worker, which can't tell how much went, sends it without saying.

### The review of what was added

- **The review** (`web/src/routes/added/`, at `/added/<id>`, live while Jess writes it down and sorts it): the questions
  first, the same cards as in the Inbox, so an answer in one place is gone from the other; Later leaves one in the Inbox
  under No rush. Then what was added, with Change (the item's page; for one matched to a task you had, See the one there
  or Add it as another one; for one with nothing to do, Add it as a task), Undo all, and Read the note. Undo all takes
  back only what the sorting added, and says so when one was changed since.
- **From outside** (pasted, shared, a picture): what Jess found, each with Skip, then one Keep for the rest or Discard
  for all, beside its source on sunken paper. Skip stays on the page until Keep, and nothing is in your lists before.
- **What a file or a thread holds** (`found-card.tsx` in the Inbox, and `/added/<id>`): by project, each thing with Skip
  and the way to its passage, and one Keep that counts the rest.
  - In the Inbox, it says over them that nothing is added until you say so and, of a thread, how many emails it read and
    from when to when. A passage of a thread is named by who wrote it and the day: "Marta, 10/12".
  - Skipped and kept are one answer, so one Undo takes back all of it.
  - In the list, a thread has the mail icon and a file its own, over how many of your projects it is about.
  - Beside: the passages, then the topics with nothing to do, folded, each with Add it as a task. While they can't be
    read, as offline, the Inbox asks to keep them all or skip them all.
  - Before that, the card "Go through … for you?" shows who is in the thread, and since when.

## A source

`web/src/routes/sources/`, at `/sources/<id>?passage=N`, live: its text, a hundred passages at a time from the one asked
for, which is marked, brought into sight and given the focus.

- All of it is React's text: never HTML, never Markdown.
- A file has Download, and Delete, which asks first and says what stays.
- Beside it, the way to what came of it, or Go through it when nobody asked yet.
- A file Jess can't read says so, with Download; one that failed says why, with Try now.
- A thread shows the excerpts kept, each apart, and Open in Gmail; so do the notes of a meeting that are only linked,
  with Open when they have a page.
- A task that came from one has **Where it comes from**, with the words and the way to them.
- No list of the sources has a screen yet.

## Reading aloud

Features §22, [the API](models.md): Listen on each reply of a chat, and on the voice picked in Tools and models and in
the onboarding's Models; none until a voice is picked. One text at a time in the whole app: it goes on when the screen
changes, with Pause and Stop then in a bar under the header (`web/src/shell/listen.tsx`, `web/src/lib/reading.ts`). The
screen stays on meanwhile. The brief, the wrap and the built-in parts of the weekly review have it too; in a part of
your own that is a chat, each reply does.
