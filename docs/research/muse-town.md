# Context: Meta Muse and Town (brief)

Researched 2026-12-13. Brief notes for context, since several open-source projects describe themselves as "alternatives to Muse, Dots and Town".

## Meta Muse (closed, Meta)

- A personal AI agent powered by **Muse Spark**. It runs in its own **"Muse Secure VM"** with a dedicated cloud computer and browser, and is **goal-first rather than chat-first**. It launched 8 Sep 2026. Source: https://www.tomsguide.com/ai/meta-muse-vs-chatgpt-dots-i-compared-the-new-ai-agents-and-theyre-not-as-similar-as-they-look
- **Pricing:** free tier plus $20 and $100/mo plans. US and Canada only. iOS, Android and web; Meta has since added Mac app control, its own email address, AI glasses support and the "Muse Charm" companion device.
- **Proactivity:** keeps working after you close the app and returns when something changes or needs approval.
- **Approvals:** "Sentinel" separates read access from write access, and the agent checks in before consequential actions. Checkout uses Link by Stripe.
- **UX:**
  - Users set its name, avatar and communication style.
  - A **Feed** and **Goals** views, and you can watch its browser work.
- **Connectors:** Asana, Slack, Shopify, Stripe, Zoom, QuickBooks, Notion and Meta business accounts.
- Reviewers see it as running on less capable models than Dots, suited to triage, reminders and task management. https://www.mindstudio.ai/blog/chatgpt-dots-vs-muse-grok
- **Controversy:** a Hacker News thread raised claims that Muse read a journalist's iMessages, as cited by https://andrew.ooo/posts/openmuse-review-copilotkit-open-source-personal-agent-meta-muse-alternative/
- **For Jess:**
  - The Goals and Feed split is a UX idea: goals as first-class objects, and a feed as a low-noise activity log instead of chat pings.
  - The read/write separation (Sentinel) matches the read-only-by-default pattern Dots uses.

## Town (closed, Town)

- An **email-native** personal assistant. Each user gets a "Townie" with its own @town.com address that triages the inbox, runs scheduled routines, connects to 50+ apps, prepares meeting briefings and researches people, and builds working memory about the user.
- Cloud-only, with no self-hosting or custom skills.
- **Pricing:** free tier limited to 30 chats a month, then $15–$199/mo on a **credit model** with pay-as-you-go overage.
- **Funding:** $55M Series A (a16z and Forerunner, June 2026).
- Source: https://www.vellum.ai/md/blog/best-town-alternatives (a competitor's comparison, so the framing is critical). Product: https://www.town.com
- **For Jess:**
  - "The agent has its own address / identity" is a pattern, and Telegram plays this role for Jess.
  - Credit-based metering with visible overage is one budget model to compare.

## Open questions

- Muse's memory model and notification behaviour were not covered by the sources found.
- Town's approval workflow is undocumented in the sources found.
