# Jess — Features: Onboarding, capture and ingestion (§4b, §5, §5b)

Part of the features spec. `§n` = features section, whichever file it is in; the [spec README](../README.md) maps
sections to files and explains the other citations.

## 4b. Onboarding

- A conversation with cards, about 10 minutes to a first useful plan. Every step can be skipped, except that a skipped
  recovery kit keeps reminding you.
- Steps: sign in (passkey) and "you" core (including home place and time zone) → **save your recovery kit** → models
  (picked from the provider's current list: main, cheap and, if you like, brain search and reading aloud) with the
  default spending cap → what to help with (work and/or personal, life areas) → connect calendars and mail, in one
  sign-in at Google; mail can be left out (Jess calendar created, D147) → weekly windows drawn and adjusted by dragging,
  all rules soft by default → brain dump by voice, or an import started there → first plan → default routines on one
  card (morning brief, evening wrap, weekly review) → one-sentence trust explanation → backups (create the bucket,
  optional outside heartbeat, save the updated recovery kit).
- **Models come early** because the brain dump, chat and help with every later step (§18c) need one (D71).
- **Recovery kit:** one file with what's needed to restore Jess (the vault key, and later the backup bucket access).
  Jess explains in one sentence why it matters (without it, your saved connections and keys can't be restored after
  losing the server), shows the one command that writes it on your server (the key never passes through the app), asks
  you to store it in your password manager and to type the short check code from its last line, which proves the current
  kit is saved. If skipped, an inbox card stays until it's saved. Whenever its contents change, Jess asks you to save
  the new version.
- **Import** what you have elsewhere: a skill of Jess's (§17), used in a chat on any day, from as many places as you
  like (D177). It has no screen of its own. Onboarding offers it beside the brain dump, and goes on without waiting for
  it.
  - **Give Jess a dump:** a zip or files, in any structure. For another assistant (Hermes, OpenClaw…), Jess gives you a
    prompt to paste there, so it exports everything it has, with a README. Once an app is connected (§18b), Jess can
    read from it instead; an import never needs a connection.
  - **It comes in parts.** Jess looks at what is there, groups what belongs together ("Weekly review: 1 skill, 3
    scripts, 1 job") and says in the chat what it found and what it may cost. Then it works in the background, one part
    at a time, and each finished part is one Inbox card: what Jess would do with each thing and why, its questions about
    that part, and Keep. Tasks come first. Parts can be answered in any order, on any day.
  - **At most 3 parts wait for you at once.** The next ones are prepared as you answer, with what your answers taught.
  - **Nothing is added before your yes,** and each part has one Undo. The import is treated as untrusted.
  - **Tasks:** the open ones, with their dates, repeats, priorities and steps as far as the source gives them.
  - **Notes come over whole, tidied before they enter the brain:** duplicates merged, people and companies on their
    pages, links and a short summary added, empty or outdated ones left out, each with why. Jess never rewords what you
    wrote. It asks who wrote them (D178): yours count as said by you, save web clippings and what looks like a prompt
    injection. What another assistant remembered stays its claim, and what would go in the core facts is shown to you
    one by one.
  - **Scripts and skills are never copied as they are:** each is dropped (obsolete or covered by Jess), made a tested
    script on the lowest rung that works, or kept as a skill. Only those you keep are rewritten, and nothing imported
    runs until it passes its tests.
  - Scheduled jobs → proposed routines, off until their parts are ready and you saw one run; rules → proposed changes to
    how to work with you, and schedule rules.
  - **Importing again** shows only what is new or changed. What you refused stays refused, and what you changed in Jess
    is never overwritten. It isn't a sync: it happens when you ask.
  - **A task to clean up** is offered for each import: archive or delete what came over where it was, or stop the old
    assistant's jobs. Jess can do it, with your yes, where it is connected.
- **New after you've finished:** a setup step added by a later release arrives as one Inbox card, "Set it up" or "Skip
  for now". The same card can suggest trying a new feature, only for the few that are really worth it. Each is shown
  once, in the Inbox only, never as a notification; a skipped one stays in Settings. Which ones exist is fixed in the
  release, not chosen by a model.
- Works for someone with no system today (brain dump path) as well as for power users.
- The first weeks afterwards: plans get closer to what you really do from the first answers (§9c, D202). Questions that
  can wait are Inbox cards that never notify.
- No password typed into Jess's chat; nothing sent, booked or deleted during onboarding.

## 5. Capture and triage

- **Two ways in** (D108). The Jess bar is for talking to Jess. The **+** beside it, or its key, is for adding: type a
  line, press Enter, and it is saved at once while the field empties for the next. You never wait for Jess, with or
  without a network. It sorts in the background and the details appear on the task. A long text pasted there is taken as
  one note. Things to do said in a chat are sorted the same way.
- **Shortcuts while typing:** `#` for a project, `@` for a label, `p1` to `p4` for the priority, with suggestions. What
  you set this way, Jess never changes. Dates aren't detected as you type: Jess reads them when it sorts (D109).
- **By voice** (D110): tap the mic, speak, then Send, or Read first to correct the text. Holding it works as in
  WhatsApp. A recording is deleted once its text is ready; the text is kept with what came out of it. With no network,
  no credit or no answer from the model, it waits on the device, says so, and goes by itself later.
- **From another app on Android** (D113): share a page, a text or a picture to Jess. Holding Jess's icon offers Add and
  Record.
- Dump anything: text, voice, screenshot, a file of any kind, quick capture from phone (works offline, sent when back
  online). Documents and other outside material go through ingestion (§5b).
- Jess sorts each item: next action, Jess's, together, waiting, scheduled, project, someday, reference, drop.
- **What is clear is added at once** (D105), without your OK. Jess shows how it understood each item (what it is, mode,
  estimate), with Change on each and Undo all.
- **What is unclear is never guessed.** Jess asks; until you answer, it isn't planned and waits in the Inbox, also after
  its decide-by time.
- **A screenshot, a photo or anything shared from another app is outside material** (§5b, §18): what Jess finds in it is
  proposed, and one tap accepts it all. What you allowed it to add without asking (§3, D134) is added.
- **One review per dump**, however many questions it has: Jess asks only what it really can't tell, all together, and
  each can be skipped. A skipped one stays in the Inbox.
- **Projects:** Jess uses the ones you have. It creates one only when you clearly name it; when something only looks
  like a project, it asks.
- Jess adds labels you already have, and can suggest a new one (§4).
- Duplicate check by the thing, not the title.
- No orphans: every captured item ends up slotted, parked, or explicitly deferred.

## 5b. Ingesting outside sources

Capture (§5) handles dumps made of separate items. A **source** is different: one messy piece of outside material (a
meeting transcript, an email thread, a document) that can touch several items, projects and people at once. A lunch can
cover five topics that affect five projects.

- **Sources are kept, but out of the way.** Every source gets a record: where it came from, when, who was there, and
  which parts led to which items and notes. The raw content is never loaded into the brain or into an agent's context by
  default. Items and the brain hold only clean extracts with a link back to the passage. An agent opens the original
  only to dig deeper, and doing so marks its run as having read outside content (§18).
- **Link or copy, per connector.** Providers trusted to keep the original (Gmail, Drive) are only linked, attachments
  included. Everything else is copied into Jess's source store when ingested: transcripts from note-taking apps,
  uploaded documents, photos of paper documents, pasted text, and any provider whose history expires. You choose when
  connecting; Jess suggests a default.
- **Kept forever for now.** Jess has no retention rule yet.
- **Searchable.** When you ask about or refer to a conversation ("what did the banker say about rates?"), Jess searches
  the sources and answers with a link to the passage.
- **What Jess does with a source:**
  1. Splits it into topics.
  2. Sorts each topic: nothing to do; a fact for the brain (stored as claimed by that source); a task for you; a task
     for Jess; a promise you made; a promise someone made you (becomes waiting-on with a nudge date); work Jess offers
     to do (e.g. "research this paper and compare its numbers with your projections?"); reference only.
  3. Matches each topic to what already exists. Updating an existing item, project or person comes first; a new
     candidate under a project next; a new project last. Most topics are discussions of existing items, and most
     conversations also surface new items, if only the follow-ups someone said out loud.
- **The source is never the item.** A lunch is where things were said; what comes out of it are updates to existing
  items and new candidates, each linked back to the passage it came from.
- **One review card per source**, grouped by project, with defaults and batched answers. Topics with nothing to do are
  shown collapsed so you can rescue one. Work Jess offers that isn't urgent is a card in the Inbox (§9a).
- **Trust follows the ladder per source kind:** e.g. once you always accept updates to existing items from meeting
  transcripts, Jess applies them directly with an undo.
- **Any file can be added** (D149) and is kept. Jess reads PDF, pictures, text, Word, Excel, PowerPoint, saved emails
  and recordings by itself. For another kind it writes code to read it, in the sandbox; until it can, it says so.
- **When it runs is up to you.** Ingestion runs as routines you ask for ("go through my notes after every meeting",
  "read my email every evening") or on demand ("go through this transcript"). Ordinary email triage (§14) stays light. A
  thread is gone through when you label it "Jess", when you ask, or when Jess sees that it is about several things,
  offers it and you accept. To be judged in use.
- **Confidentiality works per topic:** a reply to client A that uses topic 2 of a lunch carries only topic 2, not topic
  4 about client B (§18).
