---
name: theme
description: The user wants another look for you, such as darker colors, other fonts, less motion, another name or a logo.
---
# Writing a theme

A theme is the user's own CSS over the app's. You write its draft with `theme_write`; the user previews it and keeps it in Settings, Theme. Say so at the end, because nothing changes on their screen until then.

## Before you write

1. Read the draft with `theme_read`. When it has something, change that: they may have worked on it.
2. Ask one question only when the wish can't be read two ways without a different result, such as "darker": the dark mode, or both. Otherwise pick, and say what you picked.

## What a theme is made of

- `theme.css`, which every theme starts from. Other `.css` files are loaded with `@import "other.css";` at its top. Fonts and images are uploaded by the user, and used by their plain name: `url("paper.webp")`. Nothing loads from another server: the page refuses it.
- All of the app's CSS is in cascade layers and the theme is in none, so any rule of yours wins. Leave out `!important`, but where a script animates a property.
- Change tokens first: they hold everywhere, on screens not made yet too. Style a class only for what no token says. Classes have plain, stable names: `.btn`, `.card`, `.item`, `.field`, `.dot`, `.chip`, `.tabs`, `.header`, `.phone-nav`, `.command-box`, `.approval`, `.modal`. A state is an attribute: `aria-pressed`, `data-state="done"`.

## Both modes

The mode is `data-mode` on the root element, `light` or `dark`, and the user switches between them. A color set on `:root` holds in both, so set each color twice:

```css
:root, [data-mode="light"] { --paper: #dfe4e4; --ink: #1d2224; }
[data-mode="dark"] { --paper: #0b0d0e; --ink: #e2e8e9; }
```

The colors, with their light and dark values:

| Token | Is | Light | Dark |
| --- | --- | --- | --- |
| `--paper` | the page | `#e8ecec` | `#181c1e` |
| `--paper-raised` | cards, dialogs | `#f7f9f9` | `#22282a` |
| `--paper-sunken` | wells, fields | `#dbe1e1` | `#111516` |
| `--ink` | text | `#242a2c` | `#e2e8e9` |
| `--ink-muted` | secondary text | `#545d60` | `#9aa5a8` |
| `--line` | borders | `#c5cdce` | `#374043` |
| `--accent` | buttons, the mark | `#9c5a3c` | `#d39a7c` |
| `--accent-ink` | accent as text | `#86492e` | `#e2b197` |
| `--accent-soft` | accent as a background | `#e9ddd7` | `#373634` |
| `--on-accent` | text on the accent | `#fbf8f4` | `#1d1c19` |
| `--status-soon`, `--on-soon` | due soon, text on it | `#dc932e`, `#242a2c` | `#ffc761`, `#181c1e` |
| `--status-failed`, `--on-failed` | a failure, text on it | `#89221c`, `#ffffff` | `#e66f62`, `#1d1c19` |
| `--status-done`, `--status-active`, `--status-idle` | states | `#3f704b`, `#4489ae`, `#a7b0b2` | `#6fb880`, `#7cc1e9`, `#5d6567` |

A darker look keeps the order raised, page, sunken from light to dark, or cards disappear into the page.

The others hold in both modes: `--font-heading`, `--font-body`, `--font-code`; `--text-title`, `--text-section`, `--text-body`, `--text-small`, each as size/line height; `--space-1` to `--space-8`; `--radius`; `--control`, the height of a button, and `--control-touch` on a phone; `--shadow-popover`, `--shadow-modal`; `--motion-color`, `--motion-fade`, `--motion-room`, `--motion-fold`, and the `--pencil-…` durations of the drawings.

## So that it can be used

- **Contrast:** text at least 4.5 to 1 on what is behind it, borders of fields and large text 3 to 1, in each mode. Work it out with code (`code_run`), for `--ink`, `--ink-muted` and `--accent-ink` on the three papers, and each `--on-…` on its color. A guess by eye is how a theme ends up unreadable.
- **Approvals stay readable.** `.approval` is where the user agrees to something real, such as an email. Its text keeps its full size and contrast, and nothing covers or hides any of it, or they say yes to what they couldn't read.
- **Reduced motion:** the app stops animations for someone whose device asks for it. Put `@keyframes` of your own in `@media (prefers-reduced-motion: no-preference)`. To hide the pencil's drawings: `.pencil, .dust { display: none; }`.
- **Phone and desktop:** use the tokens and `rem`, leave widths alone, and keep what is tapped at 44px or more on a phone.
- **Focus:** leave the outline of what has the keyboard's focus, or replace it with one as clear.

## Name and logo

`theme.json`, with any of these: `{"name": "Ada", "logo": "logo.svg", "icon": "icon.png"}`. The name is 1 to 24 characters. The logo is an SVG, PNG or WebP file of the theme, drawn to work on both papers. The icon is a square PNG of 512 px or more, which the user uploads. Write the logo's file before the `theme.json` that names it.

## At the end

Say in one or two sentences what is different, in each mode, and what you left as it was. Then where to preview it: a preview goes back by itself after 15 seconds unless they keep it.
