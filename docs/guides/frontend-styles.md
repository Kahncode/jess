# Styles and components

How the look is written. Part of the [front-end guide](frontend.md); the rules are in [DESIGN.md](../design/DESIGN.md).

## Styles and layers

All of Jess's CSS is in cascade layers, so a user's theme, in none, overrides it whatever its specificity (§1.19). The
order is declared once, at the top of `index.css`:

```css
@layer tokens, theme, base, components, utilities;
```

| Layer | Holds |
| --- | --- |
| `tokens` | `web/design/tokens.css`, imported, never copied |
| `theme` | Tailwind's theme variables (nearly empty: see below) |
| `base` | Tailwind's preflight, then the body, headings, focus ring, and the reduced-motion rule |
| `components` | `components.css`, then the screens' stylesheets, in the order [below](#the-components-layer) |
| `utilities` | Tailwind's utilities, for layout inside a page |

### The components layer

`components.css`: a component's look, in a readable class (`.btn`, `.item`, `.approval`, D51).

Then, in this order:

- `screens.css`: the frame's and the screens' shared patterns (`.frame`, `.menu`, `.panes`, `.list-row`, `.settings`),
  from the mockups' `shell.css` and `jess.css`, for the window's width rather than a drawn phone.
- `plan.css`: Projects, the item page and the Week (`.p-*`), from the mockups' `plan.css` and `plan-2.css`.
- `timeline.css`: Projects on a timeline, from the mockups' `plan.css`.
- `today.css`: Today, the brief and the wrap (`.today-*`, `.day-*`, `.brief`), from the mockups' `daily.css`.
- `review.css`: the weekly review (`.review-*`), from the same.
- `chats.css`: the Jess bar, Chats and a guide's help (`.chats`, `.talk`, `.composer`), from the same.
- `capture.css`: adding things (`.add-*`, `.added`, `.mic`, `.voice`), from the same.
- `brain.css`: the Brain (`.brain`, `.tree`), from the mockups' `jess.css`.
- `sources.css`: a source open (`.source`, `.passage`).

Outside any layer: `@font-face` (a layer doesn't apply to it) and Tailwind's `@property` rules.
`web/tests/styles.test.ts` builds the stylesheet and fails on any other rule outside a layer.

The reduced-motion rule is `!important`: in a layer, `!important` beats an unlayered `!important`, so the device's
setting wins over a theme.

## Tokens in Tailwind

Tailwind's theme names the tokens with `@theme inline reference`, and its own colors, fonts, radii, shadows and spacing
are removed. So:

- A utility is the token's variable itself: `bg-accent` is `background-color: var(--accent)`, `p-4` is
  `padding: var(--space-4)`. Changing the variable, in the dark mode or in a theme, changes every utility that uses it.
  `web/tests/styles.test.ts` checks it for the accent.
- Only the design system's values exist: `bg-red-500` or `p-5` builds nothing.
- Type sizes have no utility: the tokens are a size and a line height together (`--text-title: 30px/36px`), used in
  `font:` by the base and component classes.

A new token goes into `tokens.json`, then `uv run scripts/design_system.py`, then a line of the `@theme` block if a
utility needs it. One a theme may set, or whose value changes, goes in
[the `theme` skill](scripts.md#changing-a-skill-that-comes-with-jess) too.

## Modes

The mode is `data-mode="light"` or `"dark"` on `<html>`. `web/public/mode.js` sets it before the first paint, from the
choice saved in `localStorage` under `jess-mode`, else light. It is a blocking classic script, first in the page's
`<head>`, before any style; `web/tests/mode.test.ts` checks both. The Theme settings page saves the choice under the
same key.

## Fonts and images

Besley and Source Sans 3 are `@font-face` rules in `index.css` pointing at `web/design/assets/`; Vite copies them into
the build with a hash. The logo is `.logo`: its two masks filled with `--accent` and `--ink`, so it follows the mode and
a theme; a theme's own logo replaces it with an `<img class="logo">` of the same size (`Logo`,
`web/src/components/nav.tsx`). The app icons are copied from `web/design/icons/` to `/icons/` by a small plugin in
`vite.config.ts`, which also serves them in development.

## Components

- **One look, one source.** A component's look is a readable class in `components.css`, state is in attributes
  (`aria-pressed`, `aria-current`, `data-state`), and Tailwind's utilities only lay things out. `mockups.html` is built
  from the same file.
- **Data in, callbacks out.** A component takes typed, already formatted data and callbacks, and fetches nothing. A
  button is told its `action`, which gives its icon.
- **The state first, the drawing after.** A tap changes the state at once; the pencil draws afterwards from `useDrawn`,
  and the next tap never waits. A component's `Marks` stops its timers and animations and removes its marks when it
  unmounts.
- **Only tokens.** No raw color, font, duration or easing in `components.css`, `src/components/` or `src/pencil/`: a new
  value is a token first. `web/tests/rules.test.ts` checks it, and that only `ApprovalCard` uses the approval frame,
  filled by `approve-card.tsx` alone (D44).
- **The gallery** (`/gallery`, development only) shows every component and state, every pencil moment, the colors, type
  and contrast, with switches for the mode, the phone's width and reduced motion. A new component or variant goes into
  it in the same change. `web/tests/build.test.ts` checks it isn't in a production build.
- **Themes.** `web/tests/styles.test.ts` checks that an unlayered theme (`web/tests/fixtures/theme.css`) can change the
  colors and fonts, a button's look, hide the pencil and animate a done item.

## Markdown

One parser, one renderer and one field serve every screen (D211). Never write another, or a pattern that reads Markdown.

| For | Use |
| --- | --- |
| What Jess wrote, on a card or in a chat | `<Markdown text />` (`web/src/components/markdown.tsx`): one paragraph is its text alone, so it sits inside a line |
| A text that stands by itself, such as notes | `<Markdown page text />`: always blocks. `other`, another version of it, marks the blocks the two don't share |
| One line of a page, such as a fact | `<MarkdownLine text />`: its marks, never a list or a heading |
| A row where marks don't fit, or a label | `plainText` (`web/src/lib/markdown.ts`); of the Brain, `plainLine` for a fact and `plainPassage` for a passage found |
| Writing it | `<MarkdownField label value onChange />` (`web/src/components/markdown-field.tsx`): the draft, the save and its refusals stay the screen's |

- **Dates and amounts** are written before parsing: `<Markdown text={written(format, text)} />`.
- **A link to a page of the Brain**, `[[Marta]]`, is one only under `PageLinks` (`web/src/components/page-links.ts`),
  which says which pages there are; a page that isn't there is its name. Without `PageLinks` it stays as typed.
- **Outside words never go through it:** an email, a file, a web page, a passage or release notes are React's text.
- **Nothing else is drawn:** the elements are a fixed set, built in React. A link opens only an `http`, `https` or
  `mailto` address. The security test is in `markdown.test.tsx`; a screen that uses the renderer needs none of its own.
- **Its look** is `.md` and `.md-field` in `components.css`. In the mockups, `Md` of `text-0-kit.js` draws both.

## The user's theme

`web/src/lib/theme.ts` holds the theme of the tab: one `<link id="jess-theme">`, last in the head, to the live
`theme.css` while the theme is on, or to the draft's during a preview. Only the frame starts it (`useTheme`,
`web/src/shell/use-theme.ts`), so the sign-in screen never loads a theme.

- A preview's 15 seconds are a timeout of that module, never an effect of a component or an event a stylesheet can stop;
  Keep in the preview's bar (`web/src/shell/theme-preview.tsx`) ends it.
- `?theme=off` is read in `main.tsx`, before the router changes the address, and kept in sessionStorage.
- Nothing in a component may wait for a theme or read one of its styles.

### The assistant's name and logo

**The assistant's name and logo** come with the theme (D61): `useAssistant()` of `web/src/lib/theme.ts` gives the name,
and the addresses of the logo and icon (null for Jess's own), from the live theme's `theme.json`, the draft's name and
logo during a preview, and Jess's own when no theme is shown, on the sign-in screen and with `?theme=off`. The same
module sets the page's title and icon links.

Copy that names the assistant takes the name from it, never a literal "Jess": `web/tests/rules.test.ts` fails on one
outside `lib/theme.ts` and the screens before sign-in. The wordmark is the name, lowercased by CSS.
