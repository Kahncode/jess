# Dots (OpenAI "dots" in ChatGPT): competitor notes for Jess

Researched 2026-12-13. Facts and options only, no spec decisions.

## 1. Which "Dots"? (name check)

- **Most likely meant: OpenAI "dots"**, always-on agents inside ChatGPT, announced at DevDay on 29 Sep 2026. This is the product that comparison articles and "open-source alternatives to Muse, Dots and Town" lists refer to. Sources: https://techcrunch.com/2026/09/29/openai-launches-dots-its-bubbly-agentic-avatar/ , https://kdnuggets.com/top-5-open-source-alternatives-to-openai-dots
- **Dot by New Computer**: a personalized AI companion app. It announced it was shutting down in Sep 2025, so it is not a live competitor. https://techcrunch.com/2025/09/05/personalized-ai-companion-app-dot-is-shutting-down
- **Dot.com / "Musk-owned Dot"**: one comparison says Dot.com redirects to Grok.com. No product of its own. https://www.mindstudio.ai/blog/chatgpt-dots-vs-muse-grok
- There is also an **"OpenDots"** open-source clone, mentioned only as a related link on https://www.scriptbyai.com/openduet-claude-duet-alternative/ . Not researched further.
- Note: OpenAI writes the name in lowercase ("dots"). Press uses "Dots" or "ChatGPT Dots".

## 2. What it is

- An always-on, proactive agent that lives inside ChatGPT. OpenAI calls dots "remarkably capable, always-on agents built to handle everything". Each one runs on **GPT-6 Astra** and pursues user-defined goals continuously in the background with minimal oversight. https://techcrunch.com/2026/09/29/openai-launches-dots-its-bubbly-agentic-avatar/
- Each user starts with one **primary dot** that they can name. **Specialist dots** have their own identity, credentials and tools for one defined job, such as procurement or invoices. These were previewed for employers. https://siliconangle.com/2026/09/29/openai-launches-dots-always-on-ai-agents-in-chatgpt-with-their-own-cloud-computers/
- One review says it replaces the model picker and decides by itself between chat, Codex (for code) and background tasks. https://www.mindstudio.ai/blog/chatgpt-dots-vs-muse-grok

## 3. Open source or closed; pricing; maturity

- **Closed** and hosted by OpenAI.
- **Pricing:** one dot is included with ChatGPT Pro and Business Premium. Tom's Guide lists Pro 100 from $100/mo, Pro 200 and Pro 500 tiers, and Business Premium at $125/user/mo. Free and Plus are excluded. https://www.tomsguide.com/ai/meta-muse-vs-chatgpt-dots-i-compared-the-new-ai-agents-and-theyre-not-as-similar-as-they-look . Bloomberg Tax reports a new $500 tier. https://news.bloombergtax.com/daily-tax-report/openai-unveils-always-on-ai-agent-dots-new-500-paid-tier
- **Usage:** dot conversations don't count toward ChatGPT usage limits, but tasks a dot starts in Codex or ChatGPT Work do. https://thenextweb.com/news/openai-dots-always-on-ai-agents-cloud-computers-devday . SiliconANGLE says usage was free for the first month and later terms were not disclosed. https://siliconangle.com/2026/09/29/openai-launches-dots-always-on-ai-agents-in-chatgpt-with-their-own-cloud-computers/
- **Maturity:** launched 29 Sep 2026, so about 2.5 months old. Not available to Pro users in the EEA, Switzerland or the UK. Enterprise, Edu and Healthcare get an admin-enabled beta.

## 4. Architecture

- **Loop/runtime:** each dot has its **own cloud computer and browser**, which the user can open at any time to watch. With permission, a dot can also work on the owner's laptop. A dot can work on several projects at once. https://thenextweb.com/news/openai-dots-always-on-ai-agents-cloud-computers-devday
- **Scheduling:**
  - It works toward goals "around the clock".
  - When idle it does **"proactive research"**, looking for ways to help using **read-only** app access.
  - It reacts to events. In OpenAI's internal use, a reported Slack bug starts an investigation right away (SiliconANGLE).
  - It runs recurring tasks, for example checking a rental site every 30 minutes. These appear in a tasks view and can be edited by chat (MindStudio).
- **Memory:** it learns preferences from feedback, and context carries across channels. The public sources found give little detail on how memory is stored or edited. The help-center privacy FAQ (https://help.openai.com/en/articles/20001529-dots-privacy-security-and-safety-faqs) could not be fetched.
- **Skills:** KDnuggets mentions "reusable skills" in passing. There are 4,000+ apps through plugins. No details on how skills are created or improved.
- **Agent vs profile split:** one primary dot per user plus specialist dots. Each specialist has its own identity, credentials and tools, which is the closest thing to "profiles". Teams of dots working together are planned for later.
- **Multi-user:** Business and Enterprise. Microsoft Agent 365 governance integration is in progress.
- **Permissions/sandbox:**
  - Separate cloud computer; laptop access is opt-in.
  - Saved passwords are used without exposing them to the model.
  - A monitoring system can pause or stop a dot.

## 5. Check-in and approval UX

- Built-in rules decide when a dot acts alone and when it asks. **Custom Rules** let the user allow, block or require approval for specific actions.
- **Auto-review** checks actions that could affect accounts or share information.
- Sensitive tasks, such as changing a password, always stay with the user. https://thenextweb.com/news/openai-dots-always-on-ai-agents-cloud-computers-devday
- Updates come asynchronously. A dot asks for input when it hits a boundary, for example preparing an invoice and then waiting for approval before sending it.
- It drafts and archives email but sends nothing without explicit permission (MindStudio).
- It proactively flags urgent items, for example a flight delay before the airline's email was read, and builds a weekly "personal scratchpad" agenda.

## 6. Budget controls

- Plan tier sets capacity. No per-task or per-goal budget controls were found in public sources. The "ultra fast" mode on the top tier costs about 6x more (MindStudio).

## 7. Tasks and calendar

- Connectors include Gmail, Google Calendar, Slack, Notion, GitHub, Granola, Todoist and iMessage (MindStudio).
- There is a tasks view for recurring and background tasks.
- No native GTD or project model was found.

## 8. UX and tone

- Bubbly, cartoonish avatar: small floating cartoon figures (TechCrunch).
- Channels: ChatGPT on web, desktop and mobile; Slack; Teams; voice calls. Texting is "coming soon" or in beta.

## 9. What Jess could borrow or avoid (options, not decisions)

**Borrow:**
- Proactive research that is **read-only by default**, with writes gated.
- Three-way rules (allow / block / ask) plus an auto-review classifier for actions that touch accounts or share data.
- A short list of actions that always need the human, such as passwords.
- "Open the agent's computer" so the user can watch or audit its work.
- One primary agent plus specialists, each with its own credentials and tools. This could map to work, personal and family profiles.

**Avoid / watch:**
- Little transparency on memory and on cost per task.
- The persona is cartoonish, which is the opposite of the low-noise style Jess wants.

## 10. Open questions

- How does the dots memory model work (viewable, editable, scoped per dot)? The help FAQ could not be fetched.
- Is there a skill-authoring or self-improvement loop? There is no evidence beyond "reusable skills".
- How often does proactive research run, and how is it throttled?
- The pricing tiers conflict between sources ($100/$200/$500 vs "one dot included"), and pricing after the first month is unclear.
