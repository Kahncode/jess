# Jess — Features: Views, channels, notifications and themes (§19b, §22, §23)

Part of the features spec. `§n` = features section, whichever file it is in; the [spec README](../README.md) maps
sections to files and explains the other citations.

## 19b. Views strategy

- A few versatile views rather than many special ones: **list**, **graph on a timeline** (dependencies laid out over
  time, Gantt-like, with unscheduled items in a side lane), **week**, and the **item page**. No board view.
- Every view filters by space, project, life area, owner, status, window, goal. Filters can be saved, or created by
  asking Jess ("show me Home stuff").
- Dedicated dashboards (e.g. per life area) are built only once they prove useful.
- **Week view** uses your Google calendars' own colours for familiarity; task blocks are outlined and clickable, travel
  is hatched, windows show as faint background bands, time off and trips are shown as bands across the days, with a
  slack strip per day.
- **Dates, times, amounts and the first day of the week follow your browser's locale** (D49), wherever you are; only the
  time zone changes when you travel (§7b). Settings has an override, for a browser set to a language whose dates you
  don't want.
- **Keyboard shortcuts** for lists and answers work on any keyboard layout and can all be changed in Settings. Approvals
  never share a key with questions.
- **Desktop first, fully usable on the phone.** Every screen works on the phone in some form; the phone shows a day view
  by default instead of the week.

## 22. Channels and notifications

- **Home is the Jess app** (installable, desktop and phone) with push notifications.
- **Only these can notify you:** a decision whose deadline would pass before your next check-in; a failure of something
  you depend on; something you asked to be told about, at a time ("remind me at 5") or when it happens ("when the parcel
  ships"); your check-in times; a task you do together with Jess starting. Everything else waits in the inbox for your
  next check-in.
- **Quiet hours** are the time outside your windows, in your current time zone (§7b); there is nothing else to set
  (D162). Only your reminders and your check-ins come through, since you chose their time. The rest, failures included,
  goes out when they end. During time off, only what your time-off rules let through reaches you.
- **How much Jess interrupts is up to you** (D157): which of these kinds may, "Less of this", and a daily limit only if
  you set one. Over your limit, the rest waits in the Inbox, and the last one says how many wait and by when. Reminders
  and check-ins never count.
- Notifications that come close together are grouped into one. If the app is open on a device, you see it there instead
  of a push on every device.
- Every notification opens its card directly, and Activity can tell you why you were pinged.
- **"Less of this"** works at once (D154): that sort of matter waits for your next check-in from then on, with Undo.
  Settings lists what you turned down. Reminders don't offer it.
- **On a locked screen** a notification says what it is about; each device can hide the details (D155).
- **Doors in, not homes:**
  - Email: Jess reads your mailbox directly; an optional "Jess" label turns a thread into a task. An address of Jess's
    own waits: [jess-mailbox-notes.md](../backlog/jess-mailbox-notes.md).
  - Slack, several workspaces, each bound to a space (DMs and threads map to chats, decision cards as Slack messages;
    Jess only posts where you asked). Slack DM can also be an extra notification channel.
  - Discord as a stretch goal, not built at first.
  - WhatsApp and LinkedIn messages (D131), through the connection you choose: a bridge on your own server for WhatsApp,
    or Unipile for both. Jess reads them as it reads mail, and a reply it wrote is a card with Send. Connecting says
    plainly what you risk: the bridge is unofficial and WhatsApp may restrict the account; Unipile is a third party that
    sees the messages. Without a connection, a message is still prepared for you to send (§13).
- **Jess speaks** (D132): any reply or briefing can be read aloud, and you can hold a spoken conversation, hands-free.
  What needs approval still needs a tap.

## 23. Themes

- A **theme** is your own look for Jess: CSS files, plus any fonts and images they use. It can change anything CSS can,
  including colors, fonts, spacing and animations, on every screen you see once signed in. Light and dark are **modes**;
  a theme can style both.
- Jess ships one look and no other themes. You write your own, with your own agent or by asking Jess, which has a
  built-in skill for it.
- **Settings → Theme:** light or dark; and for your own theme, upload files, Preview, Keep, or turn the theme off. A
  preview goes back by itself after 15 seconds unless you press Keep, so a theme that hides the buttons can't lock you
  out. Jess can only change the draft: you preview and keep it.
- Adding `?theme=off` to the address opens Jess without the theme, whatever state it is in.
- **The result is your responsibility.** Jess doesn't check a theme's contrast, readability or content (D50).
- **A theme can rename the assistant** (D61): its `theme.json` may give a name, a logo and an app icon. Once you are
  signed in, the name replaces "Jess" everywhere you see it, the page's title, the installed app's name and icon,
  notifications and how the agent refers to itself in its messages included, and the logo replaces Jess's wherever it
  appears. A preview shows the draft's name and logo in that tab alone, and they go back with the rest of it; a theme
  turned off, or `?theme=off`, brings back Jess and its logo. The sign-in screen, setup codes and a passkey's name
  always say Jess, as do the server's commands. A `theme.json` that doesn't hold (an unknown key, a name too long or
  with markup, a file that isn't in the theme) is refused at upload, saying why.
