# Design system

The rules for how Jess looks and moves. Read this before designing, planning or changing any UI. See it working, in both
modes, in the component gallery: `pnpm --dir web dev`, then <http://localhost:5173/gallery> (development builds only).

| File | What it is |
| --- | --- |
| `DESIGN.md` | This file: the rules and their reasons |
| [tokens.json](../../web/design/tokens.json) | Every value, light and dark: the one source |
| [components.css](../../web/src/styles/components.css) | The components' look, plain CSS: the one source, for the app and the mockups |
| [web/src/components/](../../web/src/components/) | The components in React, the icons ([icons.svg](../../web/src/components/icons.svg)) and one icon per action ([actions.ts](../../web/src/components/actions.ts)) |
| [web/src/pencil/](../../web/src/pencil/) | The pencil and its moments |
| [web/src/gallery/](../../web/src/gallery/) | The gallery: every component and state, every pencil moment, colors, type and measured contrast, in both modes, at phone width and with reduced motion. Development builds only |
| [mockups.html](../../web/design/mockups.html) | The core screens, desktop and phone, with their states: the reference for the screens. Generated from `components.css` and `src/` |
| `web/design/tokens.css` | The tokens as CSS variables, for the app to import. Generated |
| [icons/](../../web/design/icons/) | The app icons. Generated |
| [design_system.py](../../scripts/design_system.py) | Writes `mockups.html` and `tokens.css`. `--check` fails when one is stale or a contrast pair is too low; [mockups.test.ts](../../web/tests/mockups.test.ts) fails when a script of the page throws or uses a name nothing defines |

**To change something:** edit `tokens.json` or `components.css`, run `uv run scripts/design_system.py`, and look at the
gallery in both modes. A new component or variant goes into the gallery in the same change as the code.

**To change a mockup:** edit its script in `web/design/src/mockups/`, run `uv run scripts/design_system.py`, then
`pnpm --dir web test`, which reads the built page. The scripts load in alphabetical order and share their top-level
names; what several groups of screens use goes in a `<group>-0-kit.js`, which loads before every screen.

**Where it comes from:** fact's design system (`docs/web/design/DESIGN.md` in the fact repository). Jess keeps its
structure: one accent, flat bordered surfaces, one radius, the spacing scale, the status colors and the pencil. The
paper, the fonts, the sizes and the motion are Jess's own ([D43 to D45](../spec/decisions/d001-d050.md)). The voice is
in [voice.md](../brand/voice.md).

## Principles

1. **One warm thing on cool paper.** Terracotta is the only accent. Every other color means a state.
2. **One component per meaning.** Reuse before adding. A new variant goes into the component and the gallery, never a
   one-off in a page.
3. **Only the named values in code.** No raw colors, no spacing off the scale.
4. **Finishing feels good.** The pencil marks what you did: ticked, struck, chosen, dropped.
5. **Serious things stay still.** Approvals, failures and dense text have no pencil and no bounce.
6. **Mostly empty screens.** Show what needs a decision and what is next; the rest is one tap away.

## Color

Values and roles are in `tokens.json`. Light is the default; dark is available, with the same roles.

- **Terracotta** is a fill or a pencil mark (`accent`), text (`accent-ink`) or a chosen option (`accent-soft`). Never
  use `accent` for small text.
- **Amber (`status-soon`) means "look now"**: a close decide-by time, the inbox count, a warning on an approval. A card
  that simply needs an answer is not amber: nearly everything in the inbox does, so amber would mean nothing.
- **Brick (`status-failed`)** is failures and deleting. With red-green color blindness it is hard to tell from
  terracotta in dark, so a filled brick button never sits beside a filled terracotta one.
- A status color always comes with its word. A dot is never alone.
- Contrast: 4.5 for text, 3 for marks and outlines. The pairs are in `tokens.json` and the script checks them.

## Type

Two families, self-hosted: **Besley** for headings and the wordmark, **Source Sans 3** for everything else. No third
font: code and tool output use the device's own monospace font, and only behind "show work".

| Style | Size / line | Font | Use |
| --- | --- | --- | --- |
| Title | 30 / 36 (24 / 30 on a phone) | Besley 600 | The page's `h1`, once |
| Section | 20 / 28 | Besley 600 | `h2` |
| Question | 17 / 24 | Besley 600 | `h3`: the question on a card |
| Body | 16 / 24 | Source Sans 3, 400 | Everything else. Never under 16 in a field: iOS zooms in |
| Small | 14 / 20 | Source Sans 3, 400 | Notes, durations, labels (500) |

The two exceptions at 13 px are the inbox count and the phone's navigation labels. Times, durations and money use
`tabular-nums`, so columns line up. Prose stops at 72 characters.

## Shape and space

- **Radius:** 6 px, and 4 px for marks inside a control. No pills. Only a status dot and a radio are round.
- **Surfaces** are flat with a border. A shadow means it floats: `shadow-popover` for the undo line and menus,
  `shadow-modal` for dialogs.
- **Spacing:** 4, 8, 12, 16, 24, 32.
- **Controls:** 40 px high, 32 px in a dense row, 44 px on a phone. Small marks such as a checkbox have a touch area of
  at least 44 px.

## Layout

- **Desktop:** the wordmark top left with the tabs under it, the android top right, looking at the content (D37). Today
  has decisions on the left and the day on the right.
- **Phone:** the Jess bar and the navigation sit at the bottom, under the thumb. The undo line floats above them. The
  day view replaces the week.

## Screens

The mockups decide the layout of each screen. Tabs: Today, Inbox, Week, Projects. The android opens Jess's menu: Chats,
Automations, Brain, Activity, Settings. On the phone, the tabs sit at the bottom and a detail replaces its list.

**A list beside a pane.** Inbox, Projects, Chats, Automations, Brain, Activity and Settings fill the window: a list on
the left, the opened item beside it, each scrolling on its own. Something is always open, so nothing is a modal or a
page to come back from. `j` and `k` move. Questions answer with `1` `2` `3`, approvals with `y` `e` `n`, so going fast
through questions can't approve anything.

**Keys work on every keyboard.** A letter is the one printed on the key. The digit row counts as digits even where
digits need Shift, as on AZERTY. Every shortcut can be changed in Settings, Keys and formats; two actions can't share a
key, so an approval can never take a question's key. Keys are shown on buttons on a computer, not on a phone, unless
Settings turns them off.

**Dates, times and amounts are never written by hand.** One formatter writes them, in the browser's locale (D49).

**Fixed frame, changing content (D48).** No model builds interface. In the mockups, "Show what builds it" marks each
part: fixed, yours, or written by Jess.

Today shows only what must be decided today. Everything else waits under "Can wait" and in the inbox. What others owe
you is not here: it is a view in Projects, and becomes a question once it has waited too long.

The morning brief is a card over Today until you close it, and says only what the page under it doesn't. The weekly
review is a page of its own, opened from its Inbox card: its parts on the left, the one you're at beside them; on the
phone, one part at a time.

## Components

| Component | Rule |
| --- | --- |
| Button | `primary`: one per screen. Plain: the usual action. `delete`: outlined brick. `final`: filled brick, only in the confirmation of something that can't be undone. Labels are verbs |
| Listen | Reads a text aloud: Listen, then Pause or Resume, and Stop. The first is one button all along, so the keyboard stays on it. One text at a time in the whole app: once its screen is left, a bar under the header has the same buttons. Without a model that reads aloud, there is none |
| Icons on buttons | Every button has an icon before its label, one per meaning, from one list: `ACTION_ICONS` in [actions.ts](../../web/src/components/actions.ts). A button is told its action; it never guesses it from its label. Never two icons for one action, or one icon for two. A button that shows a value ("07:00", "€30 a month") has none |
| Decision card | Question, one line of why, the options, the decide-by time. One tap on an option is the answer; the next question opens. Templates: choose, approve, confirm, fill in. A question that needs no answer has a quiet one under the others, such as Leave it. What an answer can allow for good is a tick, off on every new card and set by no key |
| Undo line | What just happened, with Undo: "Sending to Marta in 10 s". One at a time, at the bottom |
| Approval card | The ink frame with an ink title bar, facts as a list, then a tick "Don't ask again to…" when the action can be allowed and nothing warns, then plain buttons: one tap, no pencil. With a large warning (below), the action's own title moves under it, and only "no" has a key |
| Approval card's frame | **It is reserved** for cards that code builds from a real action: only `ApprovalCard` may use the `approval` class (`web/tests/rules.test.ts`). Nothing that renders model text or outside content may use it, so that text can't pass for an approval. The one exception is the content being approved, such as an email's text: it is quoted on sunken paper, inside the frame |
| Large warning | For when someone may be trying to trick you, and nothing else: an address that doesn't fit (D133), a prompt injection. The title bar is amber, with the warning icon and what is wrong in words ("This isn't Anna's usual address"). Under it the evidence: two values one above the other in large type, the difference underlined and bold, never by color alone, or the passage on sunken paper. Then the options, the safe one first, and no "Don't ask again" |
| Large warning's card | On an approval none of its options is `primary`; on a prompt injection, which approves nothing, "Ignore it" is. The card keeps its own frame: the ink one only on an approval. A smaller doubt stays a pale amber box inside the card |
| Outside content | On sunken paper with its source. Never in Jess's voice or styling |
| Text in Markdown | What you or Jess wrote, in one look: headings as small as a question's, lists, tables, quotes and code on sunken paper. A checkbox is a drawn box, ticked or not, and never a control. An image is a link, a tag its characters. Outside content is never drawn this way |
| Markdown field | A label or a heading, with Write and Preview at its right, then the text on sunken paper. Preview takes the same space on raised paper, and says "Nothing written yet." when empty. No formatting buttons. Save and the other buttons are under it, the screen's own |
| Item row | Checkbox, time, name and note, duration. The next open item's time is circled |
| Fact confidence | Said by you: no mark. Worked out: dashed underline. Claimed by a source: dotted. Always with the words |
| Week blocks | Google events: their own color as a 20% tint, with normal text. Jess's blocks: a terracotta outline, grey once done. At the same time as an event: the outline in the `status-soon` color, with the warning icon. From a calendar that can't be read: a dashed border, and Jess's blocks from today on dashed and grey. Moved by you: a tack before the name. Where a block was before an appointment took its time: a dashed outline, the name struck through. Travel: hatched. Windows: a faint band. Time off: the whole day sunken |
| Timeline | A bar for each item, in the Week's outline: filled once done, `status-active` under way, dashed while it waits on someone. Behind it, how far it can slip, in `status-soon` when that is less than two days, as is the bar's outline with none left. A filled diamond: planned on that day, at no time. A hollow one: due by the end of that day. Thin lines from what each comes after. The names beside it are the list a screen reader and the keyboard use |
| Measure chart | A number over time: its readings as a line in the accent, then, when the target has a date, a dashed line to it. The last value is written on it, and a dated target too, never told by color alone; a screen reader gets one sentence, then each reading. Drawn narrower beside a list or on a phone, so its words keep their size |
| Secret field | Shows when it was saved, and Replace. Replace opens a masked field with Save and Leave it. The value never comes back |
| Code field | Text to take elsewhere as it is: a command, an address, a message, a file. Copy is an icon in its top right corner, never a link or a button beside it. A tick says it was copied |
| Link to another site | In the sentence that needs it, on the page's name: "Open Google, Create a client". Never a button of its own, and never its address in a code field |
| Chat | Your message on sunken paper, Jess's as plain text. "Show work" is closed |
| Others | In the gallery: capture review, connections, budget meter, notification, undo, space switcher, chips |

## Motion

Everything is pencil: strokes, rubbing out, graphite. No flying icons, no confetti, no handwriting font. The logo never
animates: on an empty screen it is simply there. A focused field shows its border and fill, with no pencil.

| Moment | What happens |
| --- | --- |
| Done | The tick is drawn, the name is struck, graphite falls |
| Undo | The marks are rubbed out, with crumbs |
| Choosing | The circle is colored in; the old choice is rubbed out |
| Adding | The line is written in as the list makes room |
| Jess is working | A doodle in place of a spinner |
| Progress | Tally marks beside the count, faint for what is left |
| Next up | A loop around the next open item's time |
| Answering | A tick on the answered card, then it folds away |
| Moving | The old time is struck and an arrow leads to the new one |
| Dropping | The name is scribbled out, then the gap closes |
| Skipping | The name is struck and the line stays; Keep rubs it out |
| Listening | The pencil draws your voice |
| Day finished | Two lines under "That's everything. Good job." and a burst over it |

Rules:

- **It answers at once and never blocks.** The state changes on the tap; the drawing catches up. The next tap doesn't
  wait.
- **Every answer has the same beat**, whether you press an option or a button: 220 ms to mark what you pressed while the
  others step back, then 140 ms for the next question to take its place. An option is marked in pencil, a button by its
  fill. Presses during the beat are ignored, so none lands on a question you haven't seen. Moving through a list with
  `j` and `k` has no animation.
- **Small moments stay under a second.** Only the finished day is bigger, at most once a day.
- **No two marks are the same.** Shapes wobble; the tick has three.
- **The list doesn't move under the finger.** A ticked item stays where it is.
- **Pencil never hides what you need to read.** It may cover only what is done, dropped or on its way out. This is why
  progress is tally marks and not a shaded bar.
- **Never on** approvals, failures, warnings, briefings, tables or the week grid.
- **Reduced motion:** every mark appears finished. The device's setting, or `data-motion="reduced"` on the root element
  (the gallery's switch).
- **Sound** (a pencil scratch) is off by default. Phones that can vibrate give a short tap.

## Themes

A user can replace this look with their own CSS ([features §23](../spec/features/09-views-and-channels.md),
[tech §1.19](../spec/technical/08-interface-and-checks.md)). The rules in this file are for Jess's own interface; a
theme may break any of them. To keep themes practical to write, the front end follows these:

- **Tokens are named for their role, never their value:** `accent`, not `terracotta`. Every color, font, size and
  duration in a component comes from a token, including the durations and easings JavaScript uses: the pencil reads them
  when it draws. `web/tests/rules.test.ts` fails on a raw color, font, duration or easing in the components' CSS or
  code.
- **Class names are readable and stable** (`.btn`, `.item`, `.approval`), never hashed. State is in attributes
  (`aria-pressed`, `data-state="done"`), so CSS can style it.
- **All of Jess's CSS is in cascade layers**, tokens and Tailwind's utilities included, so any theme rule wins.
- **Tailwind's utilities are for layout inside a page. A component's look is in its own class**, in plain CSS, so a
  theme has a name to style.
- **The mode is `data-mode` on the root element**, `light` or `dark`. A theme that sets a color on `:root` sets it in
  both; `[data-mode="dark"]` sets dark alone.

**The assistant's name and logo** (D61). A theme's `theme.json` may rename the assistant and give it a logo and an app
icon. Jess's interface never spells "Jess" in its copy once signed in: it takes the name from the theme
(`useAssistant`). The wordmark is the name in lowercase (`text-transform`, so a theme can keep its own case). A custom
logo is a plain image in place of the pencil logo, `.logo` or `.pencil-image` sized as Jess's and fitted whole
(`object-fit: contain`), so it shows on desktop and phone, in both modes, as drawn: its colors are its own, not the
tokens'. A logo that works in both modes is the theme's job.

**Animations.** CSS can change every duration, easing, color and stroke width, hide the pencil
(`.pencil, .dust { display: none }`) and add its own `@keyframes` on a state. Where JavaScript animates a property, the
theme's rule needs `!important` to win. The shapes of the strokes are drawn in JavaScript, so CSS can hide them but not
redraw them.

## Pencil images: one drawing, colored by tokens

A generated image is a **source** and is never shipped. It has three colors: a flat cream background, graphite lines and
one green accent. A script splits it into two masks, and the page fills each with a token:

| Mask | Holds | Filled with |
| --- | --- | --- |
| `<name>-line.webp` | How strongly each pixel is pencil | `--ink` |
| `<name>-accent.webp` | How much of it is the accent, whole under the lines | `--accent` |

So one image follows the mode and the user's theme, and a change of accent needs no new image.

**How:** each source is `brand/pencil/<name>.jpg` (or `.png`), starting with [logo.jpg](../../brand/pencil/logo.jpg).
[pencil_masks.py](../../scripts/pencil_masks.py) writes its two masks, cropped to the drawing, to `web/design/assets/`,
where the app and the mockups read them; `--check` fails in CI when one is missing, stale or orphaned, and the
pre-commit hook writes them. `PencilImage` ([pencil-image.tsx](../../web/src/components/pencil-image.tsx)) stacks two
elements masked by them, filled with `--accent` and `--ink`. The code comes from fact; for Jess it has one output folder
and fills the accent with `--accent`, and `ACCENT_SPAN` is 0.5, so a pale green leaves no blotches.

The prompts are in [image-prompts.md](../brand/image-prompts.md).

## App icon

The icon is the logo itself, cropped to the head, with the disc's terracotta running to the edges. It is the same at
every size: no separate simple drawing.

- [app_icons.py](../../scripts/app_icons.py) makes every file in `web/design/icons/` from the logo's masks and the light
  colors. Run `uv run scripts/app_icons.py` after changing either, then `design_system.py`. `--check` fails when an icon
  is stale.
- Up to 64 px, the pencil lines are darkened so they don't fade. Nothing else differs.
- `icon-maskable-512.png` is a looser crop, for Android only: a phone may cut it to a circle, and the face has to stay
  whole.
- Corners are square in the files. The device rounds them.
