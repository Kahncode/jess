# Jess — Features: Rituals, slow burn, follow-ups, email and files (§10, §11, §12, §13, §14, §15)

Part of the features spec. `§n` = features section, whichever file it is in; the [spec README](../README.md) maps sections to files and explains the other citations.

## 10. Rituals and briefings

- All rituals are routines with defaults offered at onboarding, changed by talking ("I'm off until Jan 6" sets time off, §7b).
- **One briefing for you**, covering everything (work and personal).
- Morning brief (reference sections from Hermes: today, plan, conflicts, slipped, needs you, drafts, waiting, ask me) [user-c §11].
- End-of-day (or start-of-day) wrap: what got done, what slipped with proposed reschedules, first thing next, and the send list.
- Weekly review: Jess does all prep (scores with evidence, capture sorting, slow-burn candidates, drafted objectives); you answer only the decisions; then "plan my week" runs the solver. It opens with last week's objectives, scored, and settles the new week's (§7). Your deletions of Jess's drafted lines count as feedback.
- **The weekly review doesn't go away by itself.** From its time on, it is a card in the Inbox until you do it or skip that week (D125). The Week's Replan works meanwhile.
- **Briefings can be read aloud** (§22).
- Quarterly objectives review: auto-booked, with a prep brief (progress per objective and key result, at-risk items, stalled key results, questions).
- Return briefing after time off (§7b).
- Journal: your template; Jess fills only designated parts and preserves its structure.

## 11. Slow-burn work: your attention is the scarce resource

- Jess's capacity is effectively infinite; yours isn't.
- **Attention budget:** a fixed weekly allowance of your time for slow-burn work (default similar to Hermes's one rot item a week). Jess fills it by age, priority and looming hidden deadlines.
- **WIP limit:** 1–2 slow-burn items active; the rest queue.
- **Jess does everything else between slots** (research, forms, documents) so your slot holds only human steps.
- Items untouched through several reviews are proposed for dropping; leisure is never in this queue [user-c §2].

## 12. Following what you do

- Shared comment thread per item; both of you write.
- Completion detected from signals. Jess closes a task by itself only when code is certain, such as a task to answer a thread that you have answered, and tells you, with Undo; otherwise one-tap "did this happen?" in the wrap.
- Slipped items get reschedule proposals by priority.

## 13. Follow-ups and the send list

- Follow-ups are items with conditions ("chase if no reply by Friday").
- **An email you send that asks for something is followed without a label** (D143). It adds no task: Jess only watches the thread, and says nothing if the answer comes in time.
- **What you're waiting on stays quiet until it has waited too long:** past its nudge date, or past the time that person usually takes (a week if Jess doesn't know). Then it is one question, with the follow-up already written: send it, change it, or wait longer. Until then it is a view, not something on Today.
- When Jess can't act itself, it prepares and hands off: e.g. with no WhatsApp connection (§22), a message drafted, one tap opens it ready to send.
- Hand-offs are batched into a **send list** delivered at a time you choose.

## 14. Email and calendar

- **Jess reads all your mail** (no tagging needed): inbox triage that learns what matters, suggested actions, drafted replies in your voice and the sender's language.
- Mail is drafts-only by default, enforced in code by the credential broker and the narrowest scopes available, not by prompt [user-c §9: an unapproved send happened because the token could send]. You can allow sending; every send still goes through the trust ladder.
- **What Jess may do in your mailbox is up to you, per account** (D141): read and write drafts, always; send, and label and archive, each only if you turn it on. Google is asked only for what you turned on. Jess never deletes mail.
- **A draft is on its card and in Gmail, and it is one draft** (D142). Jess changes that same draft when you ask for a correction, and your own edits in Gmail show on the card. Jess never writes over an edit of yours it hasn't read. Sent from Gmail, its card closes.
- **Everything but Spam and Trash is read**, Gmail's Social and Promotions included: a message or a job offer from LinkedIn lands there.
- **Sorting learns from you** (D144). While it learns, one card a day shows how the day's mail was sorted, to correct with a tap. After 5 days with nothing to correct, it stops. The list stays in Automations, under Sort new mail: each email, what came of it, "It matters" or "It doesn't matter". There is no mail screen.
- **What Jess does with an email follows the trust ladder** (§9), each kind on its own: writing a reply, adding a task, labelling, archiving. Each starts at "ask me".
- **Replies sound like you** (D145), from the page "How you write": a part for everywhere, then one for each place and audience, since you write differently to a client, a colleague and a friend, and by email, on WhatsApp or on LinkedIn. You add and remove parts. Jess fills it from emails you sent and an **interview**, a chat you can start again at any time, which also shows two ways to say the same thing and asks which you would send. When you correct drafts, it offers a line for the page; only you add it. The page holds how you write, never what about.
- **Meeting times:** Jess finds three free times within your hours and the other person's, and writes them in the reply. Nothing is held in your calendar; if one is taken before they answer, Jess tells you.
- **Notes before a meeting** with other people are on the event in Jess's Week, ready that morning: who they are, your last contact, what is open between you. They are never written in the Google event, where the guests would read them. No card and no notification.
- **A meeting agreed but not in the calendar** is a suggested action: when a thread settles a time and no event matches, Jess prepares the event and its invitation, on one card.
- **Labels are for delegation:** "Jess: manage" (Jess drafts every reply and keeps the thread moving; it sends without asking only to someone you allowed by name, D120) and "Jess: follow" (watch for replies, chase when due). Sending still follows the trust ladder, default ask.
- **Inviting people:** Jess can add guests to an event for you, such as booking a call with a client. Invitations reach other people, so they follow the trust ladder and ask by default, even when mail is drafts only.

## 15. Shared work and files

- Each project has a **files area**: documents Jess writes and maintains (plans, research, comparisons) that you read and comment on.
- **Pointers to outside sources**, e.g. a Google Drive folder shared with Jess with narrow rights, like sharing with a colleague.
- **Real files too** (D126): Word documents, slide decks, spreadsheets and PDFs, made or changed when you ask, from whatever you start with: nothing, a past file, a template, a design system.
- **What they should look like** is found where you keep it: the brain, Drive or a git repository. Jess needs no fixed place for it.
- **Jess looks at what it made** before showing it: the pages as images, the formulas calculated.
- **Your edits aren't lost** (D127). Every version of a file is kept, by you or by Jess, and can be brought back. Jess can't save over a version it hasn't read. What it changed is listed with each new version, since code can't promise that a model touched only what you asked.
