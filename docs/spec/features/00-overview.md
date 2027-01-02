# Jess — Features: Overview and principles (§1, §2, §19c, §20)

Part of the features spec. `§n` = features section, whichever file it is in; the [spec README](../README.md) maps
sections to files and explains the other citations.

## 1. What Jess is

A security-first, tasks-first personal assistant that asks little. Your control center for tasks, projects, goals, time,
email and follow-ups. It emulates the relationship with a human personal assistant (delegation, check-ins, a shared
to-do list) without pretending to be a person.

### What Jess is not
- Not a coding agent or app builder.
- Not general computer use. It never touches your computer; desktop agents do that.
- Not a chatbot companion: no personality or role-play by default (an optional soul file exists for those who want one).
- Not a generic agent framework or plugin platform.
- Not a replacement for your apps; it works through Google, Slack, etc.
- Never takes orders from what it reads (emails, web pages, documents, imports).
- Never holds your passwords or card numbers where the AI can see them.
- Never sends your private information to someone it isn't meant for.
- Doesn't ask permission for everything, but never does anything risky without it.

## 2. Principles

1. **Tasks first.** Everything becomes an item in Jess's own system. Chat is an interface, not the store. Commitments
   ("check back Thursday") are items, not chat history.
2. **Scripts first (hard rule, not user-configurable).** Every job uses the lowest rung that works: (1) script only, (2)
   script + one narrow AI decision with typed output, (3) agent run, only for exploration. A fully scriptable job never
   spawns an agent. **Anything that can be scripted is a script from the start**, never a prose skill first, and Jess's
   scripts live in one shared, well-architected codebase (§17). Repeated agent work is pushed down the ladder. The AI
   never places time slots; a solver does [user-c §3.3].
3. **Code enforces, prose advises.** Rules that must hold live in code. Prose that must hold (a time-off description, a
   strict line in "How to work with me") is turned into rules you see and confirm, and code acts on those (D106). Hermes
   shows the failure mode: rules restated in capitals in every prompt, broken repeatedly, finally moved to code [user-c
   §10.1].
4. **Clean conversation.** Jess answers when you talk to it. Every piece of work ends as an answer, a question, or
   "stopped because…". Tool calls, transcripts and costs are hidden behind "show work" on each reply (nod reference).
5. **Asks little, learns how you delegate.** No hard settings matrix; a working agreement that evolves (§9).
6. **Security you can feel.** Risky actions show a card built by code from the real action. Outside content can never
   instruct Jess.
7. **Keep it simple.** It must stay maintainable by one person.
8. **No insecure defaults.** No security setting ever defaults to the less safe option; anything that weakens protection
   is something you turn on, knowingly. (In Hermes, the egress proxy, container sandbox, write staging and skill scan
   all ship switched off.)

## 19c. Technical decisions

Resolved in the technical spec ([technical/](../technical/00-overview.md)): architecture, vault, models and providers,
checker, brain, browser and search, speech to text, wallet, scheduler, time engine, trips and time off, notifications,
API and front end, file ownership, monitoring, CI, import, storage and backups, connectors. Remaining open points are
listed there under "Backlog and spikes".

## 20. Build order

- Milestones, their order and the stretch goals are in
  [00-implementation-plan.md](../../plan/00-implementation-plan.md). Voice, design system and mockups are settled first
  (design gate) before implementation.
