# As built

What exists in the code today, separate from the [spec](../spec/README.md), which describes the target. When the two
differ, the [plan](../plan/00-implementation-plan.md) says whether the difference is a later milestone.

| Part | Built |
| --- | --- |
| [Backend](backend.md) | The API and the worker: processes, database, jobs, host tools, health checks, CI, releases, the onboarding, live updates, the data repository and the user's theme |
| [Routes](routes.md) | Routes of the API and of the admin API, by area; not every one |
| [Tables](tables.md) | Tables of the database, by area; not every one |
| [Items, commands and decision cards](commands.md) | The rules of items, the command layer with its commands, decision cards, and what sits beside a card in the Inbox |
| [The time engine](time-engine.md) | Routines and their wakes, repeating series, reminders and conditions, and Automations |
| [Signing in and secrets](secrets.md) | Passkeys, setup codes and sessions, and the `secrets` container with its encrypted vault, its broker and the recovery kit |
| [Accounts, calendars and places](calendars.md) | Connected Google accounts, the copy of their calendars, what Jess writes in them, and places |
| [Backups](backups.md) | The backups on the server and in your bucket, going back to a time, the restore test, and the outside heartbeat |
| [Runs of models and agents](runs.md) | What a run is and records, Stop, the queue, the tools with their grants, and the cards for what needs your tap |
| [Effects, approvals and trust](effects.md) | Whether Jess acts, asks or refuses, how each effect is made once, and the checks it goes through |
| [Chat](chat.md) | Chats with their turns and streams, questions to you, compaction, and work handed to the background |
| [Jess's own tasks](own-tasks.md) | What starts a run on a task, what holds it, how it ends, and its part of a task you do together |
| [Work Jess offers](work-offers.md) | What Jess looks at on your tasks, what it offers, and when it begins by itself |
| [Other people's words](outside-words.md) | Whose words each source holds, the check for orders to Jess, and the reader |
| [Models](models.md) | Calling models through `secrets`, their prices and roles, what they cost, and the look for better ones |
| [How to work with me](agreement.md) | The soul file, and how to work with you, for you and for a space |
| [Brain](brain.md) | Linked Markdown pages with facts that say how Jess knows them, their search, and the weekly tidying |
| [People and companies](people.md) | Who is around you, when they can be reached, and when you last spoke |
| [Mail](mail.md) | What Jess may do in each account's mailbox, and how new mail is found |
| [Sorting new mail](mail-sorting.md) | Which emails need you, what each calls for, and what is learned from your corrections |
| [Notes before a meeting](meeting-notes.md) | What a meeting is about and what is open with those who come, made in the morning |
| [After a meeting](after-meetings.md) | The notes of a meeting that ended, found and gone through on one card |
| [How you write](writing.md) | The page of how you write for each place and audience, the interview that fills it, and what a draft is given |
| [Following up on emails](mail-follow-ups.md) | An email nobody answered asked again on one card, and what an answer ends by itself |
| [Writing and sending emails](mail-replies.md) | A reply or a new email, written as a draft and sent only by your yes or a rule |
| [Routines](routines.md) | Routines made of parts you choose, when they run, and what each run showed |
| [The morning brief and the evening wrap](brief-and-wrap.md) | What each part shows, the send list, and how both are turned on |
| [Views](views.md) | The one filter of the list and the week, the views you keep, and views made by asking |
| [The next step](next-step.md) | What to do next in anything with something under it |
| [The weekly review](weekly-review.md) | What came of last week, the loose ends, and next week's objectives and plan |
| [The goals review](goals-review.md) | Every three months, the goals for the year and the next quarter's objectives |
| [Trips and your time zone](trips.md) | The time zone you are in, the trips found in your calendar, and what a trip changes in your plan |
| [What you never get to](slow-burn.md) | The tasks and projects nothing happened to for 4 weeks, and what Jess prepares on them |
| [Goals](goals.md) | A number for every goal, how it is read, and where it should be by now |
| [Captures](captures.md) | What you add, typed, spoken, as a picture or shared, and how it is sorted |
| [Notifications](notifications.md) | What may interrupt you, and how a notification reaches a device |
| [Sources](sources.md) | The files you add and the threads of emails linked: read, found again and gone through |
| [The files of a project](project-files.md) | The files kept with a project, every version of them, and where they are kept |
| [Drive](drive.md) | What Jess sees in each account's Drive, and how files there are changed |
| [Imports](imports.md) | A dump of what you had elsewhere, or an app you connected, gone through one part at a time |
| [Weekly objectives](weekly-objectives.md) | Items chosen for a week, apart from their due date, and the Week's Objectives tab |
| [Scheduling](scheduling.md) | Windows, opening hours and scheduling rules, the solver, days longer than your limit, and what is learned of how long things take; a project over time, and how far each item can slip (M18) |
| [Travel](travel.md) | How long it takes to get somewhere, which way you go, and the travel blocks in your calendar |
| [Planning the week](replanning.md) | The replan, the first plan, planning between replans, and new times for what slipped |
| [Days and the week](days-and-week.md) | Free times to offer for a meeting, what the Week reads, and a day |
| [Time off](time-off.md) | Being off in a space, from an event of your calendar or asked for in a chat, what is planned then, what is still fine in your words, and public holidays |
| [Services](services.md) | Any app you ask to connect, as an MCP server or an API, with its tools and its health |
| [Keys for your other agents](agent-keys.md) | What another agent may do by MCP or the API, with a key of its own |
| [Sandbox](sandbox.md) | Where Jess runs programs: the `sandbox` container, its limits, and what a run can't do |
| [The way out of the sandbox](egress.md) | What each run may reach, keys given as placeholders, and the record of what was reached |
| [Code and files](workspaces.md) | The files of a task, and the tools that run code on them |
| [The script library](scripts.md) | The code Jess writes for you: its checks, versions and packages, and the changes that wait for you |
| [Skills](skills.md) | Written ways of doing what needs judgment: their limits, checks, corrections and parking |
| [Learning from its work](learning.md) | What you ask for again, scripts and planning rules that break, and looking back on work |
| [The upkeep of scripts and skills](upkeep.md) | What Jess wrote, kept in order each week |
| [Searching and reading the web](web-research.md) | A question looked up by a researcher that knows nothing else of yours |
| [Doing something on a website](website-actions.md) | One approved thing done in a browser of its own: the card, the run, how its end is decided, and what a page can't do |
| [Tell me when](watching.md) | A page or a connected app looked at each hour until something happens there |
| [Research before a task](task-research.md) | What a task planned for the day needs found out, looked up the night before |
| [Going out from home](home-route.md) | Searches and pages that go through a computer at your home, by Tailscale |
| [Stack](stack.md) | The production Compose file with its networks, and the end-to-end stack with its journeys |
| [The security self-check](self-check.md) | What `jess doctor --security` checks on a running server |
| [Installer](installer.md) | `jess install` on a new server, and `jess restore` from the bucket and the recovery kit |
| [Updater](updater.md) | `jess update` and its rollback, `jess go-back`, and the monthly `jess restore --test` |
| [Front end](frontend.md) | The installable web app: design tokens, fonts, modes, the component library and its gallery, served by the API (M0); Sign in, the app's frame with live data, formats, shortcuts and the undo line, and Activity (M1); the spend meter and what things cost (M6); Why I could in Activity (M8) |
| [Front end: Today, the weekly review, the Inbox and notifications](web-today.md) | The Inbox, with answers given offline (M1), and its cards: the recovery kit's check code, failed copies and restore tests, old backups (M3), accounts that can't be read (M4), the plan (M5), approvals with the "Don't ask again" tick, prompt injection warnings and effects Jess can't be sure of (M8), mail (M10) and the work Jess takes (M15); Today, where the app opens (M5), with the brief and the wrap, the weekly review and notifications (M11) |
| [Front end: Projects and the Week](web-plan.md) | Projects and the item page, with Repeat and Remind me, its times moved or skipped one by one (M2), and choosing where a task happens (M4); a project on a timeline (M18); the Week, with the events of every account (M4), and planning on it: Replan, what didn't fit, moving blocks, travel, windows and the time left (M5); Settings, Schedule rules, with the windows editor, how full a day gets, getting around and the rules (M5); the work Jess takes, on a task's page (M15) |
| [Front end: chats, adding things and sources](web-chats.md) | Chats, the Jess bar and Help me with this on the setup guides (M6); adding things with the +, typed, spoken, as a picture or shared from Android, kept on the device until sent, the mic, pictures in Help me with this, and the review of what Jess made of a note (M7); files of any kind added or shared, the review of what a file or a thread holds, and a source's page, open at a passage (M10) |
| [Front end: the Brain and automations](web-brain.md) | Automations (M2), with Stop this on a running one (M6), mail in "Sort new mail" (M10) and what a routine uses (M12); a routine's page; the Brain (M9); skills and scripts in it, with the changes that wait, and Settings, Skills and scripts (M12) |
| [Front end: Settings, the onboarding and setup guides](web-settings.md) | You, Spaces, Keys and formats, Theme with the user's own theme, Devices (M1); Backups, with the bucket's and the heartbeat's setups and the setup guides (M3); your windows and the first plan in the onboarding (M5); models and their limit, and How to work with me (M6, M7); What I can do alone and the onboarding's Trust step (M8); the model for brain search (M9); bringing things over, in Chats, the Inbox and the onboarding (M13); the work Jess takes (M15) |
| [Front end: Connections](web-connections.md) | The keys and logins and the reconnect checklist (M3); connecting Google accounts, in Settings and the onboarding, their health with Reconnect and Remove, and the Google Maps key's setup (M4); what Jess may do in an account's mail, in the setup guide, the onboarding and Settings, and the Inbox card for an account without it (M10); connecting an app by asking for it, your other agents, and browsing from home |
