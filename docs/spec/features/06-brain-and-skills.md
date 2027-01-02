# Jess — Features: The brain, always-on context, skills and scripts (§16, §17)

Part of the features spec. `§n` = features section, whichever file it is in; the [spec README](../README.md) maps
sections to files and explains the other citations.

## 16. The brain (knowledge)

- Three separate stores: **work state** (items, Jess's database), **knowledge** (people, companies, projects, decisions,
  notes: the brain), **working agreement** (rules and preferences).
- **One brain** for everything, behind an interface (remember, recall, link, correct, forget) so the engine can change.
  GBrain indexes it.
- Browsable and editable: the brain is a folder of linked Markdown files (wikilinks, frontmatter). Jess's app has a file
  browser: every folder and file, with search, editing, history and links, and skills, scripts and project files in the
  same tree. Your edits are picked up and never overwritten. Files written by Jess are always readable and editable by
  you (no file-ownership surprises).
- **Search** shows the matching files as you type. Enter asks Jess for an answer, which names the files it was read from
  and says when none has it.
- Every page type has a fixed shape: a short summary Jess keeps rewritten, key facts, then collapsed history. People
  mostly ask Jess; browsing is for checking and correcting.
- **A fact is a line of plain text** you can read and edit: "Prefers email over calls (you said, 03/11/26)". A line you
  write or change is something you said. What Jess worked out has Confirm and Delete on its page, and never raises a
  card.
- **Every fact says how Jess knows it**, and Jess acts on that: **you said it** (strong); **Jess inferred it** (weaker:
  stays tentative until you confirm it or it comes up again, and is never stated to others as fact); **someone else
  claims it** (an email, a document, a website: never treated as something you said). Nobody is expected to check
  sources back; the confidence is what gets used.
- Sources are stored as metadata, not shown or loaded by default; used for conflicts, to keep outside claims separate
  from what you said, and for the confidentiality check (§18).
- Each fact has one owner system; Jess links instead of copying (e.g. CRM owns contacts). Raw outside sources follow
  §5b: linked when the provider keeps them, copied into the source store otherwise, never into the brain.
- Facts from outside content are stored at once as "claimed by source X", never as something you said. After reading
  outside content, Jess asks before it corrects or deletes a fact or changes the core facts (D136).
- Correction means deletion, not a "this is wrong" note [user-c §6].
- **A weekly routine keeps the brain in order** (D172), apart from the one for skills and scripts. It mends dead links
  and merges duplicate pages Jess wrote, with Undo. It never changes a line you wrote. Two facts that contradict each
  other are shown on their page, for you to choose.

### 16b. Always-on context
Search only finds what something asks for, so a few things are in Jess's mind in every conversation. Two parts, each
with a size cap:
- **Your part:** the working agreement ("how to work with me", which holds the method) and the optional soul file. You
  write and edit them in Settings → How to work with me; Jess can propose changes.
- **Jess's part: a core facts page.** A short page (about half a page) of the most important facts about you, kept by
  Jess, visible and editable by you. When it's full, Jess tidies it (merges, drops what's stale) instead of letting it
  grow. It is at the top of the Brain, and nowhere else. It is private: Jess doesn't send what it says to others unless
  you ask, and warns you when a text would (D139).
- **What goes where:**
  - **Core facts:** who you are, true across all kinds of work, needed by most conversations (name, languages, close
    people, role and companies, home city and time zone, how you like to be addressed).
  - **Structured rules:** anything the planner or another part of Jess acts on (windows, working hours, travel modes,
    trust rules). These live in code-readable settings, not in prose.
  - **Working agreement:** how Jess should behave (tone, method, what to ask about).
  - **Skills and scripts:** how to do one specific kind of job (§17).
  - **Brain:** everything else, found by search when relevant.
  - The test: would most conversations go wrong without it → core facts; does code act on it → structured rule; is it
    how to do a job → skill or script; otherwise → brain.

### 16c. People
Jess keeps track of the people and companies around you, as a light CRM (D128).
- **A page each**, in the brain: who they are, what you know, what is open between you.
- **When they can be reached:** hours you give on their page or in a chat, in their time zone. Hours read in an email
  are a claim, and count once you confirm them.
- **One history across channels:** mail, meetings, messages and what you tell Jess.
- **Everyone you wrote to is added** (D146), with their address, not newsletters or automatic senders. When you connect
  mail, Jess asks how far back to look: 3 months, a year, everything or not at all. It reads only names, addresses and
  dates, with no model, so it costs nothing.
- **A page comes with the first thing to say.** Until then, a person is a name, an address and a history.
- **Last contact** is worked out by code from that history, never guessed.
- **Keep in touch:** a rhythm you choose for a person ("every 6 weeks"), counted from the last contact. When it is due,
  it is a follow-up like any other (§13).
- **A CRM you already use** stays the owner of its data: Jess reads it through its connector and links to it.
- **Not now:** sales pipelines, deals with stages and amounts, teams. This is a direction Jess is meant to grow in, not
  one it avoids: [crm-notes.md](../backlog/crm-notes.md).

## 17. Skills and scripts

- **Scripts first.** Anything that can be scripted is a script from the start, never a prose skill first. Skills
  (SKILL.md, Hermes style, loaded on demand) are only for work that genuinely needs judgment or language.
- **One shared, well-architected codebase.** Jess's scripts live in one Python codebase with shared modules and reuse,
  not a collection of isolated one-off scripts. Same standards as Jess's own code: linting, type checks, tests. Jess
  learns its own skills and scripts; this self-learning loop is core to Jess.
- **A code curator** (a routine, part of Jess) keeps that codebase healthy: merges duplicates into shared modules,
  refactors, keeps dependencies and standards current, and fixes failing tests. It works only on the code Jess writes
  for you; Jess's own internal code is built and maintained outside Jess (in fact) and Jess never modifies it.
- **Anything that can be worked out by code is**, and most of that code ends with the task. **The second time you ask
  for the same thing, Jess offers to keep it** (D170): "Make this a script?", or a skill when it needs judgment, often a
  script with a short skill around it. It asks each time. After non-trivial or corrected work it improves the scripts
  and skills involved.
- **When a script breaks, Jess fixes it** (D171), runs it again and says so. You hear about it as a problem only when it
  can't, with a choice such as leaving that one out.
- **You are never asked to review code.** A change that needs your yes is said in plain words, with an example of before
  and after.
- **When new work is used for real:** a new or changed script is used only once its tests and checks pass, like any code
  change; no pull-request reviews for the user. A prose skill can be used straight away but is treated with caution, and
  is mended after failing twice in a row; skills that run in routines or act on the world first need a recorded example
  checked.
- **Jess uses its own changes at once (D198),** and Activity says what is different, with Undo. It asks, with a card in
  the Inbox, only when a change comes from outside content or can't be put together with yours. When three fixes in a
  row don't help, it stops and asks.
- **Learning from outside content stays a draft.** When the work Jess learns from had read outside content (an email, a
  web page, an import), the resulting skill or script change lands as a draft for review, never live.
- **A new script needs your yes in one case:** it reads your data and wants to reach a service you haven't allowed yet.
  You are asked once per service. What a script then does outside Jess, such as a send, asks as always (§9).
- A curator also regularly merges duplicate skills, parks those unused for 90 days, and pushes stable skills down into
  scripts (frequency and autonomy adjustable).
- Code Jess writes lives in git, with tests; git history allows "revert what you changed" by asking.
- Installing outside skills is a conversation; they land in quarantine first. Imported skills and scripts are
  re-evaluated and refactored into the shared codebase, never taken as they are (§4b).
- Skills and scripts are browsable and editable in the app. Those shipped with Jess too: when a new release changes one
  you changed, Jess puts the two together, yours first, and says what is new (D173, D198).
