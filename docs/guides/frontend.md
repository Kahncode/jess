# Front-end conventions

How the web app in `web/` is laid out and written. The target design is in the [technical spec](../spec/technical/01-backbone.md) (§1.11, §1.16, §1.19) and [D51](../spec/decisions.md); the look is in [DESIGN.md](../design/DESIGN.md), which you read before any UI change.

## Tools

React, TypeScript, Vite, Tailwind v4, TanStack Router and Query, ESLint and Prettier, Vitest with Testing Library (D51). pnpm, at the version `web/package.json` pins (`packageManager`), installed through `corepack enable pnpm`. The PWA part (manifest, service worker) is `vite-plugin-pwa`. Every command below runs from the repository root, on Windows, macOS and Linux:

| Command | Does |
| --- | --- |
| `pnpm --dir web install --frozen-lockfile` | Installs the dependencies (`scripts/setup.py` does it too) |
| `pnpm --dir web dev` | The app on <http://localhost:5173>, reloading on change; the API addresses go to the API (below) |
| `pnpm --dir web lint` | ESLint, then Prettier's check. `pnpm --dir web format` rewrites the files |
| `pnpm --dir web typecheck` | TypeScript |
| `pnpm --dir web test` | Vitest |
| `pnpm --dir web build` | Type check, then the built app in `web/dist/` |

CI runs lint, typecheck, test and build in the `web` job, behind `ci-ok`.

## Layout

| Path | What it is |
| --- | --- |
| `web/design/` | The design system: `tokens.json` (the source), `tokens.css` (generated), the fonts and logo masks in `assets/`, the app icons in `icons/`. Written by `scripts/design_system.py` and `scripts/app_icons.py`, never by hand. ESLint and Prettier skip it |
| `web/index.html` | The page. It loads `/mode.js` first, then the app |
| `web/public/` | Copied to the build as it is: `mode.js` only |
| `web/src/main.tsx` | Starts the app: the service worker, TanStack Query, the router |
| `web/src/router.ts` | Every route, and the not-found screen |
| `web/src/routes/` | One file per screen |
| `web/src/lib/` | Code with no UI, such as reading the API's readiness |
| `web/src/styles/index.css` | The one stylesheet: layers, tokens, Tailwind, fonts, base and component styles |
| `web/tests/` | Tests of the build and the page, not of one module: the built CSS, `mode.js` |
| `web/vite.config.ts` | Vite, the dev server's proxy, the manifest and the service worker, and Vitest |

Imports use the `@/` alias for `web/src/`.

## Addresses

The app and the API share one origin. The API owns `/api/...` (every future route goes under it), `/health`, `/ready` and, in development, `/docs`, `/redoc` and `/openapi.json`. The app owns every other address.

- **Development:** Vite serves the app and forwards the API's addresses to the API, at `JESS_API_URL` (default `http://127.0.0.1:8080`, where `python -m jess api` listens). The list is `API_PATHS` in `vite.config.ts`.
- **Production:** the API serves the built app from its own image (`jess/api/web_app.py`, enabled by `web.dist` in the settings). A route of the API always wins. Any other address gets a file of `web/dist/` if one has that path, a 404 if its last segment has a dot (a missing script must not get the page), and the page otherwise, where the router takes over. An unknown address under `/api` is a 404, as without the app.
- **Caching:** the hashed files under `/assets/` are cached for a year (`immutable`); everything else, the page, `sw.js`, `mode.js` and the manifest included, is `no-cache`, so a new version is seen at the next load.
- **Nothing from another server:** fonts, icons and images are files of the app; nothing loads from a CDN. The page's `Content-Security-Policy` is `default-src 'self'`, so the browser refuses what would. No inline script: it would need the policy loosened.

## Styles and layers

All of Jess's CSS is in cascade layers, so a user's theme, in none, overrides it whatever its specificity (§1.19). The order is declared once, at the top of `index.css`:

```css
@layer tokens, theme, base, components, utilities;
```

| Layer | Holds |
| --- | --- |
| `tokens` | `web/design/tokens.css`, imported, never copied |
| `theme` | Tailwind's theme variables (nearly empty: see below) |
| `base` | Tailwind's preflight, then the body, headings, focus ring, and the reduced-motion rule |
| `components` | A component's look, in a readable class: `.logo`, `.wordmark`, later `.btn`, `.approval` (D51) |
| `utilities` | Tailwind's utilities, for layout inside a page |

Outside any layer: `@font-face` (a layer doesn't apply to it) and Tailwind's `@property` rules. `web/tests/styles.test.ts` builds the stylesheet and fails on any other rule outside a layer.

The reduced-motion rule is `!important`: in a layer, `!important` beats an unlayered `!important`, so the device's setting wins over a theme.

## Tokens in Tailwind

Tailwind's theme names the tokens with `@theme inline reference`, and its own colors, fonts, radii, shadows and spacing are removed. So:

- A utility is the token's variable itself: `bg-accent` is `background-color: var(--accent)`, `p-4` is `padding: var(--space-4)`. Changing the variable, in the dark mode or in a theme, changes every utility that uses it. `web/tests/styles.test.ts` checks it for the accent.
- Only the design system's values exist: `bg-red-500` or `p-5` builds nothing.
- Type sizes have no utility: the tokens are a size and a line height together (`--text-title: 30px/36px`), used in `font:` by the base and component classes.

A new token goes into `tokens.json`, then `uv run scripts/design_system.py`, then a line of the `@theme` block if a utility needs it.

## Modes

The mode is `data-mode="light"` or `"dark"` on `<html>`. `web/public/mode.js` sets it before the first paint, from the choice saved in `localStorage` under `jess-mode`, else light. It is a blocking classic script, first in the page's `<head>`, before any style; `web/tests/mode.test.ts` checks both. The Theme settings page (M1) saves the choice under the same key.

## Fonts and images

Besley and Source Sans 3 are `@font-face` rules in `index.css` pointing at `web/design/assets/`; Vite copies them into the build with a hash. The logo is `.logo`: its two masks filled with `--accent` and `--ink`, so it follows the mode and a theme. The app icons are copied from `web/design/icons/` to `/icons/` by a small plugin in `vite.config.ts`, which also serves them in development.

## Installing and offline

- **Manifest:** built by `vite-plugin-pwa` from `vite.config.ts`: the name, `standalone`, the light paper as its colors (read from `tokens.json`), and the 192 px, 512 px and maskable 512 px icons.
- **Service worker:** it precaches the app shell (the page, scripts, styles, fonts, logo), so the app opens with the server stopped after one visit. It caches nothing else: no runtime caching, and a navigation to an API address goes to the network. Offline data (Today, Inbox, queued answers) comes in M1.
- **Updates:** a new version's service worker takes over as soon as it is installed and reloads the page (`registerType: "autoUpdate"`); old caches are deleted. Nobody clears anything.

## Tests

The testing rules of the run apply: a test earns its place. Vitest, with jsdom for the app and Node for the build tests (`// @vitest-environment node` at the top of the file).

- Screens are tested through the router (`createAppRouter` with a memory history), with `fetch` stubbed: `src/router.test.tsx`.
- Logic with branches gets its own table of cases, beside its file: `src/lib/readiness.test.ts`.
- Rules about the built output (layers, tokens) build it in the test: `web/tests/styles.test.ts`.
- What serves the app is tested in Python: `tests/test_web_app.py`. CI also starts the image and fetches `/`, an app address and an unknown API address.
