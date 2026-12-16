# Saner.ai: competitor research for Jess

Researched 2026-12-13. Sources are web pages fetched through a summarising tool, so quotes are as returned and may contain small transcription errors. This covers Saner.ai, not SecPod's "Saner" vulnerability product.

## 1. What it is

- Marketed as "The AI Personal Assistant for ADHD". Its meta description calls it "the first ADHD-friendly AI personal assistant". (https://www.saner.ai/)
- The hero copy is: "Just talk. Saner manages your notes, emails, tasks automatically, and tells you what to do first." The CTA is "Start free", with "No learning curve or credit card required." underneath. (https://www.saner.ai/)
- It combines a notes and knowledge workspace, a task system, an Inbox, a Timeline/Calendar, and a chat assistant called **Skai**. It runs on web, iOS, Android and as a Chrome extension. (https://www.saner.ai/pricing)
- Social proof: "Loved by 200k+ professionals" and "Built by a dedicated team and a founder with ADHD." (https://www.saner.ai/)
- Closed source, single-user SaaS, with some shared notes. No public API or MCP server was found. The help centre index has no API or MCP article (https://help.saner.ai/), and Product Hunt reviewers ask for "API or IFTTT input options" (https://www.producthunt.com/products/saner-ai/reviews?page=2). "External AI access" on the pricing page means using third-party models inside Saner, not access from outside.
- Maturity: launched around 2024 (OpenAI community post: https://community.openai.com/t/saner-ai-a-personal-ai-assistant-for-adhders-notes-emails-todo-list-gpt-internet-browsing-in-one-place/673847). It has a Product Hunt "1.0" launch (https://www.producthunt.com/p/saner-ai/saner-ai-1-0), an App Store app (https://apps.apple.com/app/id6738684403) and a full help centre.

## 2. Pricing (https://www.saner.ai/pricing)

| Plan | Price | Usage | Storage | Support |
|---|---|---|---|---|
| Free | $0, "For everyone" | "Limited", "basic usage" | about 100 tasks & notes | Community |
| Starter | $8/mo yearly, $12/mo monthly, "The basic plan for newbies" | about 20x more | about 1,000 | Team |
| Standard | $16/mo yearly, $20/mo monthly, "Recommended", "Most popular plan for professionals" | about 50x more | about 100,000 | "Founders" |

- Every plan has the same features. Tiers differ only by usage and storage ("Everything in Free, with more usage"), with the caveat "Usage must be reasonable and comply with our policies."
- External models (Google, OpenAI, xAI, Anthropic, DeepSeek) are picked per chat from a selector in the Ask AI bar. They use **credits**, metered per model per 1M tokens, and per-model prices are shown in Settings. The help page names what drives cost: "longer conversations, longer messages, and more complex queries". (https://help.saner.ai/articles/2255650-external-ai-models-and-external-ai-models-credit-system, https://help.saner.ai/articles/6292262-external-ai-credit-billing)
- Budget control for the user is limited to plan tiers and credits. No per-task spend check-in was found.

## 3. Landing page messaging and UX language (the tone liked for Jess)

The page is built on short imperative verbs, pain points quoted in the user's own words, and a "you decide" control promise.

**Pain points ("Sound familiar?")**, written in the first person:
- "I don't know what to do first."
- "If I can't see it, it doesn't exist."
- "I know I saved it somewhere."
- "Someone's waiting on a reply I forgot."
- "Every app needs me to set it up first."

**Answer:** "No worries Saner manages your day."

**Three-verb feature loop:**
- **"Dump it."** "Talk or type. Connect/Import in minutes."
- **"Sort it."** "Turn words into dated tasks." / "Suggest notes, tags, and folders."
- **"Get it done."** "Stay a step ahead." / "Plans changed? Just say so."

**Proactivity lines:**
- Smart inbox: "AI scans your schedule to surface actionable priorities before your day begins."
- Daily Brief: "Skai checks in with helpful updates and insights - before you ask."

**Comparison table ("How we compare")** against AI chat apps and to-do/calendar apps:
- "What you get back": an AI chat gives "An answer in a chat", a to-do app gives "Whatever you typed in", Saner gives "Real tasks with dates, on your calendar."
- "Who remembers to check in": "You", "You", then "Saner, on your schedule."
- "Your notes & tasks": "Scroll away in chats", "Built for errands, not a workspace", then "One lasting workspace."
- "Control": Saner's cell is "Plans and reminds. You decide." The fetched competitor cells ("You copy and paste" and "Can buy, book and send for you") look garbled or swapped between columns. Check this against the live page.
- "AI models": "One company's" for both competitors, "Many models" for Saner.

**Sample assistant copy on the page** shows the target tone: short, concrete, and it acts then reports.
- Replan: "The proposal still fits before 3 PM. I set aside 1–1:45 PM and moved bookkeeping to tomorrow."
- Mobile chat: "Focus on tomorrow's slides. But book the dentist first, the clinic closes at noon."
- Daily brief: "The menu boards are the first decision to tee up." This comes with suggestion chips: "Plan the Northstar proposal", "Show my open tasks".
- Nudge (more cheerleading in tone): "Let's open that box, uncover some amazing insights. Time to switch on deep work mode and make some progress!"

**Closing CTA:** "Still work on your messiest day." / "Bring the inbox, the scattered notes and the half-finished to-do list. Starting is free."

**Privacy block:** "Your data stays yours." / "AES-256-GCM encryption" / "No selling your data" / "No model training."

**FAQ questions** (answers were collapsed in the fetch): "Do I need ADHD to use it?", "How does it plan my day?", "How is it different from ChatGPT, Claude, or Muse?", "Does it train AI on my notes?"

## 4. Feature deep-dive

### Capture and brain dump
- "Type or voice-dump everything on your mind into the AI chat - no formatting needed." (https://help.saner.ai/articles/9124770-braindump-in-sanerai)
- The AI "Detects tasks and reminders", "Extracts dates, times, and priorities", and "Suggests a clear, organized task list and plan."
- Flow: Ask AI, then dump, then review the **AI suggestion box**, then click a task to edit its name, due time or reminders, then **Apply All**. "You stay in control and can review or edit everything before it's saved."
- Other capture routes: Chrome extension, voice notes, file imports (Markdown, PDF, Word, audio such as "Lecture 04.mp3", whiteboard photos with OCR), and imports from Notion, Apple Notes, Evernote, Obsidian and Mem. (https://www.saner.ai/, help centre Import collection)

### Inbox and "smart inbox"
- (https://help.saner.ai/articles/6163391-how-the-inbox-works) "When an item appears in your Inbox, AI reviews it." It suggests "**only what's useful** - not everything by default."
- Suggestions come in two groups: **Action** (extracted action items, e.g. "tasks or follow-ups you may want to do from your emails") and **Organization** (clearer title, tags, folder).
- One-click processing: **Apply and Done** applies the suggestions you edited and marks the item processed. Other controls: **Active / Done** tabs, a **Later** bell (snooze), and a 3-dot menu with **Ask AI**, **Feedback** and **Archive**.
- This is effectively a GTD "process inbox" step with AI pre-filling the clarify and organise decisions.

### Email to task and action-item extraction
(https://help.saner.ai/articles/7664121-how-to-get-automatically-extracted-action-items)

There are three paths:
1. **Daily proactive insights.** Skai reviews recent notes, tasks and emails and sends possible action items and follow-ups unprompted. Timing and review frequency are configurable.
2. **On demand in chat**, e.g. "What are the action items from my meeting with Alex?"
3. **Inbox suggestions.** Review, edit, then apply, which "turn[s] the suggestion into a task instantly."

Email sources are Gmail and Outlook. Saner reads email but does not send it (see Skai limits below).

### Tasks and projects
- Task view groups tasks into **Overdue / Today / Later**. There are Board and List views, pinned "Urgent" tags, recurring tasks, and tasks linked to notes.
- Projects: a project is a **project note**, "the single source of truth for the project", holding tasks, subtasks and context. Large projects get a folder. Filtering the Task View by folder gives a per-project view. (https://help.saner.ai/articles/2865222-manage-projects)
- Projects are lightweight: there are no project entities, statuses or goals beyond notes and folders. AI breakdown of projects is mentioned only loosely, in the daily workflow article.

### Daily planning
(https://help.saner.ai/articles/3312925-daily-workflow-on-sanerai)
- **Morning:** the Home Screen shows a personalised day plan built from tasks, calendar, notes and recent activity. It covers what's urgent and suggested "quick wins", and you talk to the AI to adjust.
- **Midday:** a calendar view plus the **Focus Box**. Drag the day's most important tasks into it, or ask the AI to prioritise.
- **During the day:** capture by voice note, Timeline or Inbox.
- **Evening:** **Nightly Review**, "auto-prepared by the AI": what was done, what's pending, and what's coming tomorrow.

### Skai (the assistant)
- "Just chat to search notes, manage emails, and schedule tasks." (https://www.saner.ai/)
- Can do: summarise, generate structured text, analyse notes, emails, PDFs and DOCX files, and connect ideas across notes. It can search the web and internal content. (https://help.saner.ai/articles/6423351-what-skai-can-and-cant-do-yet, https://help.saner.ai/articles/2416603-online-search-and-internal-search)
- Can't do yet: send emails or messages through third-party tools, browse or scrape sites, make purchases, control local apps, change local files, or analyse spreadsheets.
- Approval model: "changes only happen when you explicitly apply them". Skai suggests and the user applies. The landing page puts this as "Plans and reminds. You decide."
- "Personalize Your AI" settings exist (https://help.saner.ai/articles/1458627-personalize-your-ai). How memory works is not documented publicly.

### Proactivity, reminders and notifications
- Proactive AI: scheduled updates on the home screen, including "daily summaries of your work", "overdue tasks that need attention", and insight digests. Set up via Settings > My AIs > **Proactive Settings**, "set a schedule for proactive updates". "How proactive Skai is depends on how you configure it." (https://help.saner.ai/articles/9256941-proactive-ai-on-sanerai)
- Reminders arrive as Chrome browser notifications and iOS/Android push. No email channel is mentioned. (https://help.saner.ai/articles/9795603-reminders)
- There is a Notification Hub (https://help.saner.ai/articles/6358178-notification-hub) and Configure Notifications settings (https://help.saner.ai/articles/9033170-configure-notifications).
- Scheduling is a user-set schedule, so it works like cron. Event-triggered proactivity is limited to Inbox triage of new items.

### Calendar and timeline
(https://help.saner.ai/articles/1505799-timeline-and-calendar)
- The Timeline has two modes: **Daily Notes** (one note per day) and **Calendar** (Google events plus Saner tasks), each with Day, Week and Month views.
- Two-way Google Calendar sync. Saner tasks can be synced to Google Calendar. Outlook Calendar is supported, but its sync direction isn't stated.
- The landing page replan example ("I set aside 1–1:45 PM and moved bookkeeping to tomorrow") suggests the AI can do time-blocking, but the help docs don't document drag and drop or time-blocking.

### Integrations
Gmail, Google Calendar, Google Drive, Slack, Outlook Mail and Calendar, Notion, Apple, Evernote, Obsidian, Mem, Microsoft To Do, Todoist and TickTick, plus imports. (https://www.saner.ai/) Most of these are imports or read connectors. There is no outbound API, webhooks or MCP.

### Onboarding
- "No learning curve" and "Every app needs me to set it up first" are pitched as the problem it solves.
- The help centre has "How to Start (P1–P3)" and "Onboarding and Sample Notes", so a new workspace comes pre-filled with sample content. (https://help.saner.ai/articles/6715991-onboarding-and-sample-notes)

### ADHD positioning and tone
- The product is positioned around reducing set-up and decision load: "tells you what to do first", "If I can't see it, it doesn't exist". The founder has ADHD. The FAQ says you don't need ADHD to use it.
- Tone is warm, casual and reassuring ("No worries"). Copy is very short and imperative ("Dump it. Sort it. Get it done."). Pain points are in the first person. Some nudges become cheerleading ("amazing insights", "deep work mode").
- Reviewers praise quick capture, an intuitive single-screen UI, semantic search and chat over documents. They ask for API/IFTTT, automatic backup and sync, larger file limits, and more inline AI. (https://www.producthunt.com/products/saner-ai/reviews?page=2)

## 5. Architecture summary (against the Jess brief)

| Dimension | Saner |
|---|---|
| Loop | Chat assistant plus scheduled proactive digests plus AI triage of new Inbox items. Suggest, then apply. |
| Scheduling | User-configured schedule for proactive updates (cron-like). Reminders. Recurring tasks. No user-defined agent jobs. |
| Memory | Notes workspace is the memory, with semantic search and "similar notes". Personalisation settings. Memory internals not documented. |
| Skills | None exposed. No user-created or self-improving skills. |
| Agent vs profile split | Not exposed. One workspace per account, organised by folders and tags. No work/personal profiles found. |
| Multi-user | Single-user accounts plus shared notes. |
| Permissions/sandbox | Read-mostly. No outbound actions (no sending, buying or browsing). Every change needs an explicit Apply. |
| Check-in/approval UX | Suggestion box plus "Apply All" / "Apply and Done". Daily brief plus Nightly Review. "Later" snooze. |
| Budget | Plan tiers plus per-model credits. No per-task cost visibility found. |
| Tasks/calendar | Overdue/Today/Later, Focus Box, project notes, two-way Google Calendar, Daily Notes timeline. |
| Open/closed | Closed SaaS. No API or MCP. |

## 6. Concrete UX patterns Jess could borrow

1. **Three-verb loop as product grammar: "Dump it. Sort it. Get it done."** This maps to Telegram as capture, the task engine as sort, and the heartbeat as do. It could also serve as Jess's command vocabulary.
2. **Brain dump, then a single review card, then "Apply all".** In Telegram this could be one message listing the extracted tasks with dates, plus inline buttons: Apply all / Edit / Discard. One confirmation per dump, not one per task.
3. **"Only what's useful - not everything by default."** Triage proposes only the actions worth taking. Fits a low-noise goal.
4. **Act, then report in one sentence, with the reasoning compressed into facts.** For example: "The proposal still fits before 3 PM. I set aside 1–1:45 PM and moved bookkeeping to tomorrow." State the outcome first, then the change made.
5. **Lead the morning brief with the first decision**, not a list: "The menu boards are the first decision to tee up." Follow it with two or three suggestion chips (Telegram inline buttons).
6. **Bookend the day: a morning plan plus a Nightly Review** (done / pending / tomorrow), "auto-prepared". Both fit the deterministic heartbeat.
7. **Focus Box**: an explicit, small set of today's commitments, separate from the full task list.
8. **Overdue / Today / Later** as the default task view. GTD-lite, with no priority matrices.
9. **"Later" bell** on any inbox item: one-tap snooze back into the queue.
10. **"Plans changed? Just say so."** Replanning in natural language rather than editing forms.
11. **Pain points written in the first person**, e.g. "Someone's waiting on a reply I forgot". Useful as a design checklist for which failures Jess must prevent, such as waiting-for and follow-up tracking.
12. **"Who remembers to check in: Saner, on your schedule."** The assistant owns the follow-up burden. This is the core value proposition of a heartbeat.
13. **Project as a single note** ("single source of truth") holding tasks plus context. This gives the AI full context cheaply.

## 7. What Jess might avoid or treat with caution

- Cheerleading nudges ("amazing insights... deep work mode"). These clash with a terse, low-noise goal.
- Suggest-only with no outbound actions. Saner can't send email or act externally. Jess's external workers go beyond this, so Jess needs a finer approval model than "Apply everything".
- No API or MCP, which closes the product off. Jess is code-first.
- No visible per-task cost. Credits are opaque to users.
- Proactivity is configured as a single schedule. There's no notion of urgency-based interruption or quiet hours in the docs.
- Projects lack goals and status, so there's no "work toward goal autonomously" model.

## 8. Open questions

- How does Skai's memory and personalisation actually work ("Personalize Your AI", "My AIs")? Is there more than one AI or persona? The "My AIs" label hints at several.
- What time does the daily brief arrive by default, and does it push to the phone or only appear on the home screen?
- The comparison table's "Control" row cells look garbled in the fetch. Verify them on the live page.
- Can the AI write time blocks to Google Calendar on its own (the replan example), or only with an Apply step?
- Outlook Calendar sync direction, and whether Slack messages feed the Inbox.
- Credit allowances per plan, and what happens when credits run out (the billing article wasn't fully read).
- FAQ answers were collapsed in the fetch, notably "How does it plan my day?". Worth reading in a browser.
