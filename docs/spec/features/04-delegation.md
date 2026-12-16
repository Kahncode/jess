# Jess — Features: Delegation, trust, sessions, decisions and capacity (§9, §9a, §9b, §9c)

Part of the features spec. `§n` = features section, whichever file it is in; the [spec README](../README.md) maps sections to files and explains the other citations.

## 9. Delegation: working agreement and trust

- **Kept simple, three parts:** (1) **"How to work with me"**: one plain document, global plus optional per space; method, tone, preferences as sections. (2) **Trust**: a list of action → ask / tell / silent; Jess proposes changes, you tap accept. (3) **Schedule rules**: the windows editor (settings, not a document). Jess drafts and maintains them; you can edit them.
- **Trust ladder** per action and space: ask → ask with a default → tell after → silent. Jess proposes climbing; money and deletion have ceilings it can't propose past. Raising trust on risky actions needs your passkey.
- **One ladder for everything.** The same ladder decides for things you asked for in chat, for routines and for background work; there is no separate mode for background work. Asking for something explicitly doesn't skip the ladder: while an action's rung is "ask", you still get a card, built from the real action. When you accept a kind of action every time, Jess proposes moving it up.
- Approval cards expire and default to no. "Go" on a draft is not "send" [user-c §7].
- **"No" is final.** A plain no kills that action: Jess doesn't propose it again, or a reworded version of it, and the task continues without it or ends as "stopped because you declined…". **"No, because…"** or a correction ("no, cc Anna instead") is a new instruction: Jess revises and shows a new card. Jess can't ask again about the same thing until you've written something since your no.
- **Approvals never hold work hostage.** When a routine or background job needs your approval, the action waits as a card in your inbox and the job ends; it resumes from where it stopped once you answer.
- **What was approved is what happens.** If the thing an approval was about changes before Jess acts (you edited the event or the draft yourself), Jess asks again instead of acting on a stale approval.
- **Jess never raises the same issue twice.** Once you've dismissed something, it comes back only if something material changed (a deadline moved, a new option appeared, a condition changed).
- **Activity**: a simple timeline of what Jess did, each entry opening why it was allowed, cost and "show work". Iterate with use.
- **Stop, three levels, as buttons (chat also works):** pause a routine or schedule (skip next, pause until…, or a whole space); stop current work (running jobs cancelled, nothing new starts, and actions already on their way are refused, pending decisions kept); freeze (all action permissions revoked at once, everything paused).
- **Speech to text** everywhere: mic in the Jess bar, review before send or hold to send; long voice dumps become one capture review card. Transcribed on the server (cloud model by default, self-hosted Whisper as an option); costs visible in Activity.
- Jess never marks your tasks done without telling you; anything it closes is listed for a check.

## 9a. Working sessions with Jess

- Jess works like a human assistant: when it has ideas, proposals or questions that aren't urgent, it doesn't interrupt. It keeps **its own backlog** (proposals, suggested tasks, candidate routines, trust promotions, skill changes) and **schedules a session with you** to go through it, like a 1:1 with your assistant.
- These sessions are items like any other: Jess schedules them in your windows, preps them, and runs them jointly. Their length and frequency adapt to how much is in the backlog.
- Over time, kinds of proposals you always accept move out of the session and become autonomous (trust ladder); the session shrinks as Jess learns.

## 9b. Decisions, chats and items

- **Decisions are screens, not messages.** Each decision is a card built from a fixed set of templates (choose, approve, confirm, fill in), filled by Jess and rendered by code. Richer generative UI can come later.
- **Answers are batched.** Tapping only records an answer locally. A clearly visible commit bar shows pending answers ("Submit 3 answers"). Answers commit together on Submit, and also automatically when you leave the screen, with an undo, so nothing is lost and you're never blocked. Answers that code can apply (move a block, approve a send) run without any AI turn; the rest go to Jess in one turn.
- **Decide-by times.** Every decision gets a "decide by" before it would become an emergency, and appears in the check-in before that. Jess pushes a notification only when the next check-in would be too late. Same-day calendar conflicts are resolved in the morning brief.
- **Chats are transient; items are durable.** A chat may link to zero, one or several items. An item has an update log (status, knowledge, comments from you and Jess), never the chat transcript. When a chat ends, Jess distills durable outcomes into the linked items and the brain; in a long chat it also does so before older messages get compressed, so nothing is lost on the way. A new chat on an item starts from the item's state, not from previous chats. Transcripts stay searchable in Activity.
- **Chat never waits:** open as many chats as you like; long work started from a chat runs in the background and reports back. Closing the app doesn't stop a reply; reopening shows where it got to.

## 9c. Realistic capacity and coaching

- Jess learns **how much you actually get done**, not how much fits in the calendar. It compares planned vs done per day, per kind of work and per window, and learns how your real effort compares to estimates (per mode and per project), from what happens to blocks and an optional quick "took longer / about right / quicker" in the wrap.
- It separates slips caused by outside events (a meeting added, an emergency) from overcommitment; trips and time off don't count against you.
- The solver plans to your **realistic capacity with a buffer**, not to the free time in the calendar, so the plan stops needing constant rescheduling.
- All of this is computed by scripts (statistics), not by the AI.
- When the numbers drift (chronic slipping, estimates far off, a capacity trend), Jess raises it in your working session and can coach you (coaching is a skill: factual, tied to dated evidence, never shaming).
