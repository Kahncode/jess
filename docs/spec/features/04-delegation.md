# Jess — Features: Delegation, trust, working together, decisions and capacity (§9, §9a, §9b, §9c)

Part of the features spec. `§n` = features section, whichever file it is in; the [spec README](../README.md) maps
sections to files and explains the other citations.

## 9. Delegation: working agreement and trust

- **Kept simple, three parts:** (1) **"How to work with me"**: one plain document, global plus optional per space;
  method, tone, preferences as sections. (2) **Trust**: a list of action → ask / tell / silent; Jess proposes changes,
  you tap accept. (3) **Schedule rules**: the windows editor (settings, not a document). Jess drafts and maintains them;
  you can edit them.
- **Trust ladder**, three levels: **ask me**, **tell me after**, **just do it**. A card that asks suggests an answer,
  and no answer means no. Money always asks, and deleting never goes past "tell me after".
- **"Don't ask again" is a tick on the approval card.** It says exactly what it allows ("Don't ask again to email
  Marta", "Don't ask again to move events with guests in Work") and sets "tell me after". It is never offered for money,
  nor on a card with a warning. You see and take back what you allowed in Settings, What I can do alone. Adding what
  Jess finds in outside material has no such card, so there it offers once, after several yeses in a row (§3, D134).
- **The passkey confirms spending**, and nothing else on this ladder: approving anything else, or allowing it for good,
  is a tap.
- **When Jess asks (D119).** What decides is who is affected and who asked:
  - **Only you, and it can be undone** (a task, the plan, an event of yours without guests, a mail draft): asked for in
    a chat, Jess does it at once, with Undo. As Jess's own idea, in a routine or background work, it asks, except for
    replans and what you allowed.
  - **Someone else, or it can't be undone** (an event with guests, a send, a share): Jess asks, unless you allowed it.
    Asking for it in a chat doesn't replace the card, which is built from the real action.
  - Your settings, schedule rules and spending cap always change through a card or their own page.
- **Taking work is on the ladder too** (D124). Whether Jess may take a kind of work for itself (prepare a bill it found
  in the mail, compare offers for an errand of yours) starts at "ask me", with the same tick: "Don't ask again to
  prepare bills". Work it has taken starts as soon as its queue and the budget allow, and stops where an action needs
  you. So Jess comes with the work prepared: "The invoice is here and the amount matches the quote. Pay it now, or
  Thursday at 10:00?" Refusals and corrections lower how often it offers that kind.
- **Jess finds the kinds of work itself (D195).** There is no list to choose from. Jess looks at your tasks and at what
  comes in, offers what it could do, and names that kind of work in plain words. The next time, it first looks whether
  the work fits a kind it knows. After five yeses in a row to one kind in one space, it offers once to stop asking. What
  it learned is in Settings, What I can do alone, each with its level.
- **The same rule holds for your own tasks (D196),** those you never get to included (§11): Jess prepares what it may,
  offers what it may not yet, and leaves alone what you refused. The task stays yours: what Jess made is on it, and only
  you finish it.
- **While it works, Jess asks only what it can't settle itself:** a decision that is yours, something only you know, or
  two readings that lead to different results. Never to confirm a step or to report progress. The question is one card,
  and Jess goes on with its other work meanwhile.
- **When it can't do the work,** it says why, keeps what it found on the task, and offers to give it back. When the
  result isn't right, say so in the chat: Jess does it again, and that counts as a correction.
- **No budget per task:** what Jess spends by itself is held by the limits of §21, nothing more (D197).
- Approval cards expire and default to no. "Go" on a draft is not "send" [user-c §7].
- **"No" is final, for that action on that thing.** No to deleting an event says nothing about moving it, or about
  deleting another. Jess doesn't propose it again, or a reworded version of it, and the task continues without it or
  ends as "stopped because you declined…". **"No, because…"** or a correction ("no, cc Anna instead") is a new
  instruction: Jess revises and shows a new card. Jess can ask again about the same thing only in reply to something you
  wrote after your no; a routine or background work never can.
- **Approvals never hold work hostage.** When a routine or background job needs your approval, the action waits as a
  card in your inbox and the job ends; it resumes from where it stopped once you answer.
- **What was approved is what happens.** If the thing an approval was about changes before Jess acts (you edited the
  event or the draft yourself), Jess asks again instead of acting on a stale approval.
- **Jess never raises the same issue twice.** Once you've dismissed something, it comes back only if something material
  changed (a deadline moved, a new option appeared, a condition changed).
- **Activity**: a simple timeline of what Jess did, each entry opening why it was allowed, cost and "show work". A
  filter shows what you did yourself, which is also where you undo an older change of yours. Iterate with use.
- **Automations** is the one place for everything Jess does by itself: what runs now, and every routine, condition,
  follow-up and reminder, with its next time, last result and cost. Each can be run now, skipped once, paused or changed
  by talking. A new routine stays off until it has run once and you've seen the result. Your own repeating tasks aren't
  here: they are in your lists, like any task [§3].
- **Stop, as buttons (chat also works):** **Stop** ends one chat turn or one running job, and what it had not yet done
  is refused. **Pause** holds one automation or a whole space (skip next, pause until…), while reminders you set
  yourself still arrive; what a pause skips is not caught up later. There is no global stop and no freeze (D97).
- **On one task:** its page lists what Jess will do there next, each step with Skip. "Pause Jess here" stops Jess
  working, chasing and reminding on that task, which keeps its planned time. "I'll do it" makes you the owner; "Give it
  to Jess" does the opposite.
- **Speech to text** everywhere: mic in the Jess bar and in Add; tap, then Send or Read first, or hold to send (§5,
  D110). A long voice dump becomes one capture review. Transcribed on the server (cloud model by default, self-hosted
  Whisper as an option); costs visible in Activity.
- Jess never marks your tasks done without telling you; anything it closes is listed for a check.

## 9a. Talking about a card, and working together

- **There is no session with Jess (D194).** What isn't urgent, an idea, an offer or finished work with a choice to make,
  is a card in the Inbox. It never notifies, and it can be left for later.
- **The Inbox groups its cards by when they are needed (D210),** in days of your home time zone:
  - **Today:** to decide by the end of today, or already late.
  - **This week:** to decide by the end of Sunday, or within the three days after today, whichever is later. On a Friday
    that goes through Monday, so what Monday needs is seen before the weekend. A few cards with no time of their own are
    here too, such as the weekly review's.
  - **No rush:** everything else.
- **"Talk about it" is on every Inbox card.** It opens a chat with that card in it, and the same chat again the next
  time. The card stays while you talk, and can be answered there or in the Inbox. Once it is answered, the next card of
  the Inbox follows, so you can go through all of them in one chat.
- **Code opens that chat and moves it on.** No model is called until you write something, or your answer gives Jess
  work.
- **A task you do together** (owner "together") is planned like yours. Jess prepares its part before the time comes. At
  that time you get a notification, which opens a chat on the task with what is prepared beside it. If you don't come,
  the task slipped, like any other (§12).

## 9b. Decisions, chats and items

- **Decisions are screens, not messages.** Each decision is a card built from a fixed set of templates (choose, approve,
  confirm, fill in), filled by Jess and rendered by code, beside what is needed to decide: the email, the note, how each
  time fits the day.
- **No generated interface (D48).** Every screen's frame is fixed and built by code. What differs is data (tasks,
  connections, rules) and text Jess writes as Markdown. A part of a page shows only when there is something in it.
- **One tap answers (D47).** Tapping an option is the answer: it applies at once, the next question opens, and a line
  says what happened, with Undo. There is no submit step, and **leaving a screen never does anything**. Answers that
  code can apply (move a block) run without any AI turn; answers for Jess given close together go to it in one turn.
- **Approvals are one tap too, with a way back.** Something that leaves Jess (a send, an invitation) is held for 10
  seconds after the yes, with Undo, then goes out even if the app is closed. An approval never shares a key or a
  position with the question before it, so answering fast can't approve by accident.
- **Decide-by times.** Every decision gets a "decide by" before it would become an emergency, and appears in the
  check-in before that. Jess pushes a notification only when the next check-in would be too late. Same-day calendar
  conflicts are resolved in the morning brief.
- **Chats are transient; items are durable.** A chat may link to zero, one or several items. An item has an update log
  (status, knowledge, comments from you and Jess), never the chat transcript. Jess writes to the linked items and the
  brain during the turn, as soon as what you say should change them; in a long chat it also does so before older
  messages get compressed, so nothing is lost on the way. A chat never ends and can be written in again at any time
  (D98). A new chat on an item starts from the item's state, not from previous chats. Transcripts stay searchable in
  Activity.
- **What a chat changes by itself:** items, labels, blocks on the Jess calendar, replans and your own events without
  guests apply at once, with one Undo for the turn. Events with guests, schedule rules, settings and the spending cap
  change only through a card you tap (D93, D119).
- **In a chat:** the Jess bar starts a new chat, linked to the task or project on screen. A message sent while Jess
  replies steers the reply: Jess reads it at its next step, or as the next turn when no step is left (D102). Stop takes
  the place of Send while nothing is typed. A question shows as a card in the chat and the Inbox; typing something else
  drops the card. Deleting a chat removes its messages, not what it changed or cost.
- **An answer a parked job waits on** can be undone for 10 seconds, then the job resumes. After that you undo what the
  job changed, not the answer (D94).
- **Chat never waits:** open as many chats as you like; long work started from a chat runs in the background and reports
  back. Closing the app doesn't stop a reply; reopening shows where it got to.

## 9c. Realistic capacity and coaching

- Jess learns **how much you actually get done**, not how much fits in the calendar. It compares planned vs done per
  day, per kind of work and per window, and how long things really take you (per mode and per project).
- **It asks, and it sees.** There is no timer. Jess sees what was not done, and the blocks moved, extended or split, and
  the wrap asks about a few tasks: "took longer / about right / quicker".
- **It gets better from the first answers (D202).** There is no learning month. One task changes little, and each
  further one counts for more, so the plan improves from the first week and never jumps on a single bad day.
- **Jess's length is the one planned with (D201),** also where you gave one yourself: people judge their own time badly.
  What you said is kept and shown beside it ("you said 1 h, I plan 1 h 30").
- It separates slips caused by outside events (a meeting added, an emergency) from overcommitment; trips and time off
  don't count against you.
- The solver plans to your **realistic capacity with a buffer**, never above the daily limit you set (§7), so the plan
  stops needing constant rescheduling.
- All of this is computed by scripts (statistics), not by the AI.
- **Coaching is a role Jess takes as much as you want (D203).** It is a part of a routine (§10), in the weekly review to
  start with: what the numbers say about your week, and what to try in the next one. You move it, change its words, put
  it in another routine or turn it off. It is never a notification, nor a card of its own. You can ask for it in a chat
  at any time.
- **How it coaches is a skill:** factual, tied to dated evidence, never shaming. It follows your words in "How to work
  with me".
