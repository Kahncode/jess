# Grok Bot (xAI / "SpaceXAI"): competitor notes for Jess

Researched 2026-12-13. Facts and options only, no spec decisions.

## 1. Name check

- "Grokbot" = **Grok Bot**, xAI's team of always-on agents. Press calls the company "SpaceXAI" and the product is also sold through Cursor. Old docs.x.ai URLs now redirect to docs.grok.com, and some help pages sit on cursor.com. Sources: https://grok.com/news/introducing-grok-bot , https://venturebeat.com/ai/spacexais-grok-bot-turns-agents-into-persistent-digital-coworkers-that-can-operate-your-apps-for-120-per-month/
- Confirmed. No other likely "Grokbot" was found.

## 2. What it is

- A team of always-on AI agents. Each has a cloud computer, signs into the user's tools, and works across apps, inboxes and websites, including ones "without an API or MCP". Bots finish jobs end to end and return only when something needs approval or judgment. https://grok.com/news/introducing-grok-bot
- There are a **primary Bot** (starred), additional personal Bots, and **Team Bots**. A "chief-of-staff" Bot can oversee specialist Bots for areas such as inbox, expenses, recruiting and bug fixes. Bots message each other and pass work in group chats.

## 3. Open source or closed; pricing; maturity

- **Closed** and hosted.
- **Launched 11 Aug 2026** as a beta: "an internal prototype opened to the public". Desktop (macOS, Windows, Linux) and iOS; Android coming.
- **Pricing (sources conflict, which may reflect plan changes over time):**
  - At launch (VentureBeat): Cursor Ultra at $200/mo, Cursor Premium Teams at $120/seat/mo, and SuperGrok Heavy ($300/mo) subscribers.
  - grok.com launch post: SuperGrok, SuperGrok Plus and SuperGrok Heavy; Cursor Pro, Pro+ and Ultra; Cursor Teams. Usage is said to be separate from Grok and Cursor plans.
  - Nov 2026 (ColdIQ): included in X Subscription Premium ($30), Super ($100) and Ultra ($200). It shares **one weekly pool** with Grok Build and the Grok apps. https://coldiq.com/university/grok-bot/grok-bot-usage-limits
- **Model:** chosen automatically on the backend. There is no model picker.

## 4. Architecture

- **Computer/sandbox:**
  - All of a user's Bots **share one cloud computer**: files, browser sessions and CLI credentials.
  - The docs say separate Bots are **not a security boundary**. Deleting a Bot does not remove shared files or sessions.
  - Local-computer access is set per desktop: Ask every time (default), Always allow, or Never allow.
  - Source: https://docs.grok.com/grok-bot/approvals-security-and-privacy
- **Scheduling: routines** (https://docs.grok.com/grok-bot/skills-routines-and-automations.md):
  - Plain-language schedules, such as "every weekday at 8:00 AM", using a per-account timezone.
  - Or **event triggers**: a Slack channel message, a GitHub event, a Gmail sender. You name one source and the events that matter.
  - A new routine waits for its first scheduled time.
  - A **Test** button runs a routine now, doing real work.
  - Run history shows Running, Succeeded or Failed with reasons. Routines can be paused or resumed.
  - **After a long absence the Bot asks whether to keep routines running, and pauses them if there is no answer.**
- **Heartbeat ("check-ins"):** the primary Bot periodically ("from time to time") reads connected apps (such as Calendar), its chats, memory and routines, looking for work to *offer*. It stays quiet if nothing is worth raising. Notifications can be turned off, but turning off check-ins needs support. https://docs.grok.com/grok-bot/initiative
- **Self-optimisation:** the primary Bot can move its own *report-only* scheduled routines to event triggers, for example polling for new PRs becomes a PR trigger. It tells the user after each move without asking first, and won't move a routine again if the user moves it back.
- **Skills:**
  - A skill is reusable instructions with six parts: when to use it, required inputs and access, the steps, how to validate, what to return, and what needs approval.
  - Created by asking the Bot to save a finished process as a named skill, or by **"Teach a task"**: a recorded browser demonstration of up to 10 minutes produces a draft skill to review and test.
  - Routines learned by demonstration take corrections.
  - Private skills form **one library shared across all of a user's Bots**, or a skill can be saved for one Bot only.
  - On teams, skills can be published to the team, synced and unpublished. No skill version history is described.
- **Memory:** Bots remember conversations, preferences, voice and edge cases, and resume dropped threads. Preferences can be imported from another assistant into the primary Bot. Memory view and edit is on a separate page that was not fetched. https://docs.grok.com/grok-bot/settings-and-notifications
- **Agent vs profile split:**
  - Each Bot has a name, avatar, label and its own routines.
  - The skill library and connected apps are **account-wide**. Disconnecting an app removes it from every Bot.
  - The computer is shared.
  - So Bots act as "personas over one shared environment" rather than isolated profiles.
- **Multi-user:** Team Bots. Routines can be scoped to "Only me" or "Everyone with access". In group chats only the requester can approve.

## 5. Check-in and approval UX

- **Initiative:** the Bot *offers*, for example a "Suggested routine" card with Add or Dismiss. It never sets up a routine by itself. Only the primary Bot reaches out; Team Bots tag you in Slack when they need something. https://docs.grok.com/grok-bot/initiative
- **Auto Review** checks every action. Most run automatically; others show a card with **Allow once / Always allow (saves a rule) / Deny**.
- Rules: "Ask first" rules beat "Allow automatically" rules. Each type is capped at 20 rules of up to 1,000 characters.
- Text in emails or web pages is never treated as the user's request (prompt-injection guard).
- Email from a chat request sends once allowed. Email from routines or background work **waits as a draft** until you press Send.
- Cards raised by background work expire after 30 minutes.
- A card saved in Vault pays without per-payment approval. To require approval, don't save the card.
- **Notifications:** per-Bot on/off. If a Bot needs input, the phone is notified about 3 minutes later unless the user opens that Bot first (desktop-first delivery). No quiet hours are documented.

## 6. Budget controls

- A weekly pool measured in agent steps and tokens, not messages. Routine runs and Test runs consume it.
- Hourly schedules or busy Slack triggers can use a week's pool in a day.
- Limits: routines must be at least 5 minutes apart; 300 runs/hour across all routines and 200 per routine.
- Usage & Billing charts break usage down by Bot or source. The Bot reports its own usage only in the owner's private chat.
- Additional usage comes from prepaid top-ups with a monthly cap. The cap does **not** stop a run already in progress.
- Enterprise gets a spend limit. Source: https://coldiq.com/university/grok-bot/grok-bot-usage-limits

## 7. Tasks and calendar

- Reads Google Calendar during check-ins. Digital Trends reports calendar and reminder management: https://digitaltrends.com/phones/grok-bot-can-now-manage-your-calendar-reminders-and-more
- No GTD or project model was found. Work is organised into chats, routines and Bots.

## 8. UX and tone

- "Digital coworker" framing aimed at business roles (Sales Outbound, Expense Manager and similar).
- One thread is shared across phone and desktop. X Chat follow-ups are in the Bot's own words.

## 9. What Jess could borrow or avoid (options)

**Borrow:**
- Separate **offering work** from **doing work**: the heartbeat proposes, the human accepts.
- Background email goes to draft only.
- Automatically pause routines when the user is absent.
- Automatically convert polling to event triggers, limited to report-only routines and announced after the fact.
- The six-part skill template, which explicitly includes "what needs approval".
- Skill creation from a demonstration or from a finished task.
- Ask-first rules beat allow rules, with a small capped rule set.
- Treat web or email text as non-instructions.
- Approval cards that expire.
- Usage broken down by Bot or routine, plus minimum schedule intervals and rate limits.

**Avoid / watch:**
- One shared computer and credentials across Bots, which "is not a security boundary". Weak if Jess wants hard work/personal/family isolation.
- Check-ins that the user cannot turn off.
- A spend cap that doesn't stop in-flight runs.
- Account-wide connectors that cannot be scoped per Bot.

## 10. Open questions

- How often do check-ins run, and how are they chosen?
- How is memory scoped per Bot (the "What a Bot remembers" page was not fetched)?
- Pricing and metering conflict between sources (separate usage vs a shared weekly pool).
- Is there a native Telegram channel? None was found; X Chat, Slack and the apps were.
