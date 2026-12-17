# Jess — Features: Views, channels and notifications (§19b, §22)

Part of the features spec. `§n` = features section, whichever file it is in; the [spec README](../README.md) maps sections to files and explains the other citations.

## 19b. Views strategy

- A few versatile views rather than many special ones: **list**, **graph on a timeline** (dependencies laid out over time, Gantt-like, with unscheduled items in a side lane), **week**, and the **item page**. No board view.
- Every view filters by space, project, life area, owner, status, window, goal. Filters can be saved, or created by asking Jess ("show me Home stuff").
- Dedicated dashboards (e.g. per life area) are built only once they prove useful.
- **Week view** uses your Google calendars' own colours for familiarity; task blocks are outlined and clickable, travel is hatched, windows show as faint background bands, time off and trips are shown as bands across the days, with a slack strip per day.
- **Dates, times, amounts and the first day of the week follow your browser's locale** (D49), wherever you are; only the time zone changes when you travel (§7b). Settings has an override, for a browser set to a language whose dates you don't want.
- **Keyboard shortcuts** for lists and answers work on any keyboard layout and can all be changed in Settings. Approvals never share a key with questions.
- **Desktop first, fully usable on the phone.** Every screen works on the phone in some form; the phone shows a day view by default instead of the week.

## 22. Channels and notifications

- **Home is the Jess app** (installable, desktop and phone) with push notifications.
- **Only these can notify you:** a decision whose deadline would pass before your next check-in; a failure of something you depend on; something you asked to be told about, at a time ("remind me at 5") or when it happens ("when the parcel ships"); your check-in times; working sessions with Jess starting. Everything else waits in the inbox for your next check-in.
- **Quiet hours** follow your windows and your current time zone (§7b); held notifications go out when they end. During time off, only what your time-off rules let through reaches you. A **daily cap** (default 5) limits interruptions; reminders you asked for don't count.
- Notifications that come close together are grouped into one. If the app is open on a device, you see it there instead of a push on every device.
- Every notification opens its card directly; "less of this" teaches Jess, and Activity can tell you why you were pinged.
- **Doors in, not homes:**
  - Email: Jess reads your mailbox directly; an optional "Jess" label turns a thread into a task. An own address for Jess stays optional.
  - Slack, several workspaces, each bound to a space (DMs and threads map to chats, decision cards as Slack messages; Jess only posts where you asked). Slack DM can also be an extra notification channel.
  - Discord as a stretch goal, not built at first. No unofficial WhatsApp clients.
