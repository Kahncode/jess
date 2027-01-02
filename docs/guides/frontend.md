# Front-end conventions

How the web app in `web/` is laid out and written. The target design is in the
[technical spec](../spec/technical/01-backbone.md) (§1.11, [§1.16, §1.19](../spec/technical/08-interface-and-checks.md))
and [D51](../spec/decisions/d051-d100.md); the look is in [DESIGN.md](../design/DESIGN.md), which you read before any UI
change.

The rest of the guide:

- [Screens](frontend-screens.md): adding a screen, a settings page, an onboarding step or a setup guide, decision cards,
  adding things.
- [Styles](frontend-styles.md): layers, tokens, modes, fonts and images, components, Markdown, the theme.
- [End-to-end journeys](end-to-end.md): the real stack, in a browser.

## Tools

React, TypeScript, Vite, Tailwind v4, TanStack Router and Query, ESLint and Prettier, Vitest with Testing Library (D51).
pnpm, at the version `web/package.json` pins (`packageManager`), installed through `corepack enable pnpm`. The service
worker is `web/src/sw.ts`, with Workbox's modules, built by `vite-plugin-pwa`; the manifest is Jess's own, which the API
serves with the theme's name and icon (see [Installing and offline](#installing-and-offline)). Every command below runs
from the repository root, on Windows, macOS and Linux:

| Command | Does |
| --- | --- |
| `pnpm --dir web install --frozen-lockfile` | Installs the dependencies (`scripts/setup.py` does it too) |
| `pnpm --dir web dev` | The app on <http://localhost:5173>, reloading on change; the API addresses go to the API (below) |
| `pnpm --dir web lint` | ESLint, then Prettier's check. `pnpm --dir web format` rewrites the files |
| `pnpm --dir web typecheck` | TypeScript |
| `pnpm --dir web test` | Vitest |
| `pnpm --dir web build` | Type check, then the built app in `web/dist/` |

CI runs the generated client's check (`uv run scripts/api_client.py --check`), lint, typecheck, test and build in the
`web` job, behind `ci-ok`.

## Layout

| Path | What it is |
| --- | --- |
| `web/design/` | The design system: `tokens.json` (the source), `tokens.css` (generated), the fonts and pencil masks in `assets/`, the app icons in `icons/`, and `mockups.html` with its sources in `src/`. Written by `scripts/design_system.py`, `scripts/pencil_masks.py` and `scripts/app_icons.py`. ESLint and Prettier skip it |
| `web/index.html` | The page. It loads `/mode.js` first, then the app |
| `web/public/` | Copied to the build as it is: `mode.js` only |
| `web/src/main.tsx` | Starts the app: the service worker, TanStack Query, the router |
| `web/src/sw.ts` | The service worker: the app's shell offline, what other apps share, Background Sync, and notifications ([below](#installing-and-offline)) |
| `web/src/router.ts` | The route tree: the frame and its screens, Sign in, the gallery, the not-found screen |
| `web/src/screens.ts` | The registry: every screen and settings page, which the router and the navigation read |
| `web/src/routes/` | The screens, [folder by folder](#the-screens-folders) |
| `web/src/shell/` | The app's frame and what every screen shares: the routes it hangs from, the navigation and Jess's menu, the Settings frame, the live stream, the shortcuts, the undo line, the answers to decision cards and their queue, the space switcher, the formatter's context, links written as addresses followed without a reload (`useFollow`), the focus of a small form that opens in a page (`useFocusInside`, `focus.ts`: into the form, then back to where it was), what signing out does (`signed-out.ts`), [adding things](frontend-screens.md#adding-things-and-the-microphone) (`adding/`) |
| `web/src/api/` | The API's types, generated (`schema.ts`), and the typed client (`client.ts`) |
| `web/src/components/` | The component library: typed data and callbacks in, nothing fetched. The icons (`icons.svg`) and one icon per action (`actions.ts`) |
| `web/src/guides/` | The setup guides: what a guide is (`guide.ts`), one file per thing to set up, and all of them (`all.ts`) ([how](frontend-screens.md#adding-a-setup-guide)) |
| `web/src/pencil/` | The pencil: the shapes, the strokes, the moments of DESIGN.md's Motion, and `Marks`, which reads every duration and easing from a token and removes what a component drew when it unmounts |
| `web/src/gallery/` | The gallery at `/gallery`: every component, state and moment, in development builds only |
| `web/src/lib/` | Code with no UI, [file by file](#the-code-with-no-ui) |
| `web/src/styles/index.css` | The one stylesheet: layers, tokens, Tailwind, fonts, base styles, and `components.css` imported in the components layer |
| `web/src/styles/components.css` | The components' look, plain CSS, also built into `mockups.html`: the one source |
| `web/tests/` | Tests of the build and the page, not of one module: the built CSS and a theme over it, the production build, `mode.js`, the rules on the components' sources, the mockups page's scripts |
| `web/e2e/` | The [end-to-end journeys](end-to-end.md): the real stack, in a browser |
| `web/vite.config.ts` | Vite, the dev server's proxy, the manifest and the service worker, and Vitest |

Imports use the `@/` alias for `web/src/`.

### The screens' folders

The screens: one file, or a folder (`activity/`), each.

- The settings pages in `settings/`.
- The onboarding's wizard and steps in `setup/`.
- What both show in a folder of its own:
  - Connecting an account in `connect/`.
  - The windows editor in `windows/`.
  - Picking a model in `models/`.
  - Costs and the field of a limit in `costs/`.
  - What Jess made of a note in `added/`.
  - A source and the links to its passages in `sources/`.
  - What you bring over from elsewhere in `imports/`.
  - What a routine is made of and when it runs in `routines/`.
  - How you write in `writing/`.
  - Skills and scripts in `library/`, which the Brain shows.
  - The filters of a view and the views you keep in `views/`, which the list and the week share.
- The scheduling rules are in `rules/`, whose words a project's page uses too.

### The code with no UI

Code with no UI:

- Writes (`api.ts`, with the CSRF header and an idempotency key kept across retries).
- The formatter (`format.ts`).
- The hours of a week as they are drawn and dragged (`hours.ts`).
- Whether the window is a phone's (`phone.ts`).
- The read-only state of an update (`updating.ts`).
- Passkeys (`passkeys.ts`, the browser's `navigator.credentials`).
- The session and what ending it forgets (`session.ts`).
- Where signing in goes on to (`return-to.ts`).
- Leaving for another site's sign-in and coming back (`leaving.ts`).
- The device's database (`device-db.ts`).
- What it keeps for offline (`offline.ts`) and what was added until it is sent (`captures-kept.ts`, `captures-send.ts`).
- The files brought over, sent in pieces (`dump-send.ts`).
- The microphone (`recorder.ts`).
- The words said aloud (`spoken.ts`, `say-date.ts`) and their sound (`reading.ts`).
- The screen kept on meanwhile (`screen-on.ts`).
- What other apps share (`shared-in.ts`).
- The `#`, `@` and `p1` of a line (`shortcuts.ts`).
- Pictures (`pictures.ts`).
- The one parser of [Markdown](frontend-styles.md#markdown) and a text's words alone (`markdown.ts`).
- The user's theme in this tab (`theme.ts`).

## Addresses

The app and the API share one origin. The API owns `/api/...` (every future route goes under it), `/oauth/...` (where a
provider sends the browser back after a sign-in), `/health`, `/ready` and, in development, `/docs`, `/redoc` and
`/openapi.json`. The app owns every other address.

- **Development:** Vite serves the app and forwards the API's addresses to the API, at `JESS_API_URL` (default
  `http://127.0.0.1:8080`, where `python -m jess api` listens). The list is `API_PATHS` in `vite.config.ts`.
- **Production:** the API serves the built app from its own image (`jess/api/web_app.py`, enabled by `web.dist` in the
  settings). A route of the API always wins. Any other address gets a file of `web/dist/` if one has that path, a 404 if
  its last segment has a dot (a missing script must not get the page), and the page otherwise, where the router takes
  over. An unknown address under `/api` is a 404, as without the app.
- **Caching:** the hashed files under `/assets/` are cached for a year (`immutable`); everything else, the page,
  `sw.js`, `mode.js` and the manifest included, is `no-cache`, so a new version is seen at the next load.
- **Nothing from another server:** fonts, icons and images are files of the app; nothing loads from a CDN. The page's
  `Content-Security-Policy` is `default-src 'self'`, so the browser refuses what would. No inline script: it would need
  the policy loosened.

## Signing in

Every address but `/sign-in` (and `/gallery` in development) needs a session: the root route's `beforeLoad`
(`web/src/shell/frame-route.ts`) asks `GET /api/session` once, through TanStack Query (`SESSION_QUERY_KEY`), and sends
anyone without one to `/sign-in?next=<the address>`. When the live stream is refused, the frame asks again, and goes to
sign in once the session has ended.

Signing in writes `true` there, then goes on to `next` only if it is an address of this site (`returnTo`). The router
gets the app's `QueryClient` as its context: `createAppRouter(queryClient, history?)`.

In development, Jess's address is `http://localhost:5173`, Vite's: passkeys made there work only there.

## The API

The types of the API are generated from its OpenAPI document: `uv run scripts/api_client.py` writes
`web/src/api/schema.ts` (with `openapi-typescript`, from `pnpm --dir web install`). Run it after changing a route or a
model the API answers; CI's `web` job fails when the file doesn't match (`--check`). Never edit it.

- **Reads:** `api.GET("/api/spaces")` from `web/src/api/client.ts`, typed by the path; `dataOf` gives the data or throws
  an `ApiError` with the status and the `error` code.
- **Shown before it is read:** a screen that shows what a press did from its own state, until the data has it, drops
  that state after `await readAgain(client, key)` (`web/src/shell/live.ts`), never after `invalidateQueries` alone: its
  promise is done before the components have the new data, so the old would show for a moment.
- **Writes:** in a screen, `useWrite()` (`web/src/shell/undo-context.ts`):
  `await write((init) => api.POST("/api/spaces", { body, ...init }))`.
  - `init` carries the CSRF header and an idempotency key, the same each time the write is sent again after the network
    failed (`withKey`, `web/src/lib/api.ts`); the undo line then shows the change's summary, with Undo;
    `write(call, (written) => line)` shows a line of the screen's own instead, in the voice's words from what came back
    (Activity keeps the summary).
  - A refusal throws an `ApiError`.
  - Outside a screen (signing in), `write(path, body)` of `web/src/lib/api.ts`.
- **During an update** the API refuses writes with 503 `updating`: every write's answer passes `noteAnswer`, and the
  frame says "I'm updating" (`web/src/lib/updating.ts`). A screen does nothing of its own.

## Secrets

A key or a login is typed in a `SecretInput`, or in a `CodeInput` when it is one field of a larger form (both in
`web/src/components/field.tsx`), and saved with `saveValue()` (`web/src/lib/secure-field.ts`), which opens a secure
field and posts the value to its one-time path; `handOver()` does it for a value that is passed on and kept nowhere.
Never put a value in a query, in the saved Inbox, in an answer to a card or in any other request.

## Shortcuts

Screens name actions, never keys: `useShortcut("next", () => …)` (`web/src/shell/shortcut-registry.ts`) runs while the
component is shown; the newest registration of an action wins.

- The actions and their default keys are `DEFAULT_KEYS` in `web/src/shell/keys.ts`; a new action gets its default there,
  unique. The user's own keys come from the settings (`shortcuts`) and win over the defaults.
- A letter matches the key's printed letter, a digit the digit row's place (so `1` needs no Shift on AZERTY), and a
  letter of another script falls back to the key's place.
- Nothing fires while typing in a field or with Ctrl, Alt or Cmd, and Enter on a focused button or link presses it
  rather than firing a shortcut.
- A button shows its key with `useShortcutKey(action)`, in a `<kbd>`, which a phone hides, and so does the frame when
  Settings turns keys on buttons off (`keys_shown`): only hidden, so a screen may still find a button by its key.
- Shortcuts register when the component commits, so a key pressed as soon as it shows already works.

## Live queries

The app keeps one stream open, `/api/events` (`web/src/shell/live.ts`). A change names the tables it wrote; the app
refetches every query that reads one of them. So a query that shows data from the API declares its tables:

```ts
export const spacesQuery = liveQuery({
  queryKey: ["spaces"],
  queryFn: async () => dataOf(await api.GET("/api/spaces")),
  tables: ["spaces"],
});
```

Every change writes `change_sets` too, so a query on Activity says `["change_sets"]`; `*` refetches on any change. After
a gap the stream can't replay, everything is refetched. Nothing else to do: a change made in another tab, or by the
worker, shows without a reload.

## Formats

The formatter, `web/src/lib/format.ts`, writes every date, time and amount on a screen (D49): ESLint refuses `Intl` and
`toLocale…String` anywhere else but in `web/src/lib/say-date.ts`, which writes in words the dates of what is
[read aloud](#listen), and `web/src/lib/time-zones.ts`, which lists the time zones and compares their clocks.

In a screen, `useFormat()` (`web/src/shell/format.tsx`) gives it in the browser's language, or `en-<region>` with the
region override:

- `format.time(at)`, `format.day(at)` (Today, Yesterday, the weekday, `Tue 22/12`, `14/01/27`).
- `format.monthDay(at)` (`22/12`, `14/01/27` in another year), `format.when(at)`, `format.ago(at)`.
- `format.amount(value, "EUR")`, `format.dollars(cost)` (what models cost: `$13.90`, `$20`, `under $0.01`),
  `format.price(value)` (a model's price, two figures: `$0.053`).
- `format.month(day)` (`December`), `format.size(bytes)` (`1.2 GB`, `12 kB`, 1000 at a time).
- `format.distance(meters)` (`400 m`, `1.4 km`), `format.firstDayOfWeek()`.

For a calendar:

- `format.longDay(at)` (`Tuesday 22/12`), `format.columnDay(day)` (a column's head), `format.hour(9)` (`09:00`, or
  `9 AM`), `format.timeOfDay(570)` (`09:30`, from minutes since midnight).
- `format.weekdayName(0, "short")` (`Mon`), and `format.clock(at)`, the hours a clock shows then (9.5 at 09:30), which
  places an event and is never shown.
- `format.moment(day, minutes)` is its reverse, the moment of a place on a day: use it for a time picked or dragged, as
  it holds on the days the clocks change (a skipped hour gives the one after it).

It writes by the device's clock. Inside `<InYourTime>` (`web/src/routes/trips/in-your-time.tsx`), `useFormat()` writes
each moment by the clock of where you will be then, trips included: use it for a screen that shows the days to come, as
the Week does. `useHomeFormat()` (`web/src/routes/trips/zones.ts`) writes by home's clock alone.

To write a date with no time (`YYYY-MM-DD`), give the formatter `format.moment(day, 12 * 60)`, never `${day}T12:00:00`:
that is noon by the device's clock, which may be another day by the clock the formatter writes.

The words around them are Jess's ([voice.md](../brand/voice.md), Mechanics).

For a screen that follows the clock, `useNow()` (`web/src/shell/now.ts`) gives the time, moving on as each minute begins
and when the app is looked at again, so the day changes at midnight without a reload. The Week and Today use it.

Text a model wrote goes through `written(format, text)` (`web/src/lib/markers.ts`), which writes its
[marked dates, times and amounts](../as-built/chat.md#the-agent-loop) with the same formatter.

## Listen

`<Listen id text what />` (`web/src/shell/listen.tsx`) reads a text of Jess's aloud, with its Pause and Stop, and shows
nothing until a model that reads aloud is picked. `id` names the text in the whole app, `text` is as Jess wrote it,
Markdown and markers included, and `what` says what it is to a screen reader ("this reply"). `web/src/lib/spoken.ts`
makes the words one says and cuts them in parts; `web/src/lib/reading.ts` plays one text at a time, whatever the screen.
Test with `fakeSound()` and `sound(seconds)` of `web/src/test/fake-sound.ts`.

## The undo line and the space switcher

- **Undo line:** the last write sent through `useWrite` shows its summary with Undo, and its key, `z` by default, for 10
  seconds; it acts on the last action only (D53). Activity undoes older ones with `useUndo()`.
  - `useSay()` shows a line of its own, with an Undo of its own (an answer not sent yet).
  - `useDone()` shows a change made another way, with Undo by its change set, and counts down to `heldUntil` when what
    it did waits.
  - A line with a change set is kept in the tab, so it survives a reload; one of `useSay()` isn't.
  - A screen with a place for the line (the Inbox's foot) gives it with `useUndoSlot()` as a ref; elsewhere it floats at
    the bottom.
- **Space switcher:** `<SpaceSwitcher />` (`web/src/shell/space-switcher.tsx`) in a list's filters, and `useSpace()`
  (`web/src/shell/space.ts`): the space chosen on this device, or null for all. Every list filters by it.
- **A view's filters:** never write another filter for a view of items. `useView` and `<ViewBar />`
  (`web/src/routes/views/`) give it the address, the filters and the views you keep; `finder()` says which items match
  ([as built](../as-built/views.md)).

## Installing and offline

- **Manifest:** Jess's own is `MANIFEST` in `vite.config.ts`, built into `web/dist/manifest.webmanifest`: the name,
  `standalone`, the light paper as its colors (read from `tokens.json`), and the 192 px, 512 px and maskable 512 px
  icons. The page links to `/api/manifest.webmanifest` (`crossorigin="use-credentials"`), which the API serves from it
  with the theme's name and icon for a signed-in session (`jess/api/manifest.py`), so `vite-plugin-pwa` writes none
  (`manifest: false`). In development, with no built app, that address is a 404.
- **Service worker:** `web/src/sw.ts` (`strategies: "injectManifest"`: the build writes the list of files into it, and
  `/sw.js`). It is Jess's own rather than a generated one because it also takes what is shared and sends what waits. It
  precaches the app shell (the page, scripts, styles, fonts, logo), so the app opens with the server stopped after one
  visit.
  - At runtime it keeps only the live theme's files and the manifest (`/api/theme/live/` and
    `/api/manifest.webmanifest`, network first, cache `jess-theme`); a navigation to an API address goes to the network.
  - The data read offline is in IndexedDB, not in the service worker: see
    [offline answers](frontend-screens.md#decision-cards-and-offline-answers).
- **Shared by other apps:** the manifest's `share_target` posts to `/share`, which the service worker alone answers
  (`web/src/lib/shared-in.ts`): it keeps what came and goes to `/today?add=shared`. Any page can post there, so it must
  only ever queue, as outside material. The manifest's `shortcuts` open `/today?add=typing` and `?add=recording`.
- **Notifications:** `web/src/lib/pushed.ts` shows what is pushed and answers a press. What came goes through `toldOf`
  (`web/src/lib/told.ts`), here and in the app's own notice: it checks its shape and that its address is in the app. Ask
  the browser for permission only through `allowHere` (`web/src/lib/push-device.ts`), from a press; a screen uses
  `useHere` (`web/src/routes/settings/use-here.ts`), which calls it and follows what the browser allows, and shows
  `<Blocked>` (`this-device.tsx`, beside it) when it can't show any. Test with `pushBrowser` of
  `web/src/test/fake-browser.ts`.
- **Updates:** a new version's service worker takes over as soon as it is installed and reloads the page
  (`registerType: "autoUpdate"`); old caches are deleted. Nobody clears anything.

## Tests

The [testing rules](testing.md) apply: a test earns its place. Vitest, with jsdom for the app and Node for the build
tests (`// @vitest-environment node` at the top of the file).

- Screens are tested through the router (`renderAt` of `src/test/app.tsx`, a memory history), with the API and the live
  stream faked (`serve` and `fakeEventSource` of `src/test/fakes.ts`; a path may have `*` for a segment):
  `src/router.test.tsx`, `src/routes/activity/activity.test.tsx`. The Inbox's tests use a stateful Jess
  (`src/test/fake-jess.ts`) that can be out of reach, updating, signed out or refusing an answer.
- Wait for what the screen shows (`findBy…`, `waitFor`), never for an amount of time. How long a wait lasts before it
  gives up is set once for all tests (`src/test/setup.ts`, and `testTimeout` in `vite.config.ts`), far above what a page
  takes on a busy machine, so it only catches a hang. Never set one for a single test, never raise it to get a flaky
  test through, and never use `vi.waitFor` or `vi.waitUntil`, which give up after 1 s whatever is set (ESLint refuses
  them).
- A fake gets the address as it was sent: decode an id taken from `url.pathname` (`decodeURIComponent`), as a server
  does. Otherwise an id with a space matches nothing, and the screen shows the change only until it reads the data
  again.
- `inboxTests()` (`src/test/inbox.ts`) sets the date to noon UTC. Where the words follow the local hour, set a local
  time instead, `vi.setSystemTime(new Date(2026, 11, 17, 12))`, so the test passes in any time zone:
  `src/routes/today/today.test.tsx`.
- IndexedDB is `fake-indexeddb`, empty for each test (`src/test/setup.ts`).
- Logic with branches gets its own table of cases, beside its file: `src/lib/format.test.ts`, `src/shell/keys.test.ts`.
- Rules about the built output (layers, tokens) build it in the test: `web/tests/styles.test.ts`.
- What depends on the styles, such as a closed dialog being hidden, renders the component with the real stylesheet,
  imported with `?inline`, and reads the computed style: `src/components/confirm.test.tsx`.
- What serves the app is tested in Python: `tests/test_web_app.py`. CI also starts the image and fetches `/`, an app
  address and an unknown API address.
