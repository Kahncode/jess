# Front end, as built

The installable web app in `web/`, with the design system's foundations and one screen. How to work on it: [the front-end guide](../guides/frontend.md).

- **Tools:** React 19, TypeScript, Vite 8, Tailwind v4, TanStack Router and Query, ESLint and Prettier, Vitest with Testing Library, `vite-plugin-pwa`; pnpm 12.
- **Components:** every component of DESIGN.md's Components table in `web/src/components/`, with the pencil and its moments in `web/src/pencil/`, and their look in `web/src/styles/components.css`, from which `mockups.html` is also built. Not yet: the pencil's sound (off by default, and the setting to turn it on is M1), keyboard shortcuts across a screen (M1).
- **Gallery:** `/gallery` in development builds only: every component and state, every pencil moment, colors, type and measured contrast, with switches for the mode, the phone's width and reduced motion.
- **Pencil images:** `scripts/pencil_masks.py` makes the masks of `brand/pencil/` into `web/design/assets/`; `PencilImage` shows them.
- **Screens:** `/`, the logo, the "jess" wordmark and the API's readiness in words; any other address, a not-found screen. No sign-in, no API client yet (M1).
- **Styles:** every rule in a cascade layer (`tokens`, `theme`, `base`, `components`, `utilities`) except `@font-face`; the tokens imported from `web/design/tokens.css`; Tailwind's utilities resolve to the tokens' variables. Besley and Source Sans 3 self-hosted.
- **Modes:** light by default, dark when saved under `jess-mode`, set before the first paint. Nothing saves a choice yet: the Theme settings page is M1.
- **Installable:** a manifest with the app icons, and a service worker that precaches the app shell and nothing of the API. A new version takes over at the next load.
- **Served:** by the API in the image (`web.dist`), with long caching for hashed files only, the page for app addresses, and a `default-src 'self'` content security policy. In development, Vite proxies the API.
- **CI:** the `web` job (lint, type check, Vitest, build) and the `stack` job fetching `/`, an app address and an unknown API address, behind `ci-ok`.
