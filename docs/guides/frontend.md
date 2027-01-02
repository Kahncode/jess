# Front-end conventions

How the web app in `web/` is laid out and written. The target design is in the [technical spec](../spec/technical/01-backbone.md) (§1.11, §1.16, §1.19) and [D51](../spec/decisions.md); the look is in [DESIGN.md](../design/DESIGN.md), which you read before any UI change.

## Tools

React, TypeScript, Vite, Tailwind v4, TanStack Router and Query, ESLint and Prettier, Vitest with Testing Library (D51). pnpm, at the version `web/package.json` pins (`packageManager`), installed through `corepack enable pnpm`. The service worker is `web/src/sw.ts`, with Workbox's modules, built by `vite-plugin-pwa`; the manifest is Jess's own, which the API serves with the theme's name and icon (see [Installing and offline](#installing-and-offline)). Every command below runs from the repository root, on Windows, macOS and Linux:

| Command | Does |
| --- | --- |
| `pnpm --dir web install --frozen-lockfile` | Installs the dependencies (`scripts/setup.py` does it too) |
| `pnpm --dir web dev` | The app on <http://localhost:5173>, reloading on change; the API addresses go to the API (below) |
| `pnpm --dir web lint` | ESLint, then Prettier's check. `pnpm --dir web format` rewrites the files |
| `pnpm --dir web typecheck` | TypeScript |
| `pnpm --dir web test` | Vitest |
| `pnpm --dir web build` | Type check, then the built app in `web/dist/` |

CI runs the generated client's check (`uv run scripts/api_client.py --check`), lint, typecheck, test and build in the `web` job, behind `ci-ok`.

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
| `web/src/routes/` | The screens: one file, or a folder (`activity/`), each; the settings pages in `settings/`; the onboarding's wizard and steps in `setup/`; what both show in a folder of its own: connecting an account in `connect/`, the windows editor in `windows/`, picking a model in `models/`, costs and the field of a limit in `costs/`, what Jess made of a note in `added/`, a source and the links to its passages in `sources/`, what you bring over from elsewhere in `imports/`, what a routine is made of and when it runs in `routines/`, how you write in `writing/`, skills and scripts in `library/`, which the Brain shows. The scheduling rules are in `rules/`, whose words a project's page uses too |
| `web/src/shell/` | The app's frame and what every screen shares: the routes it hangs from, the navigation and Jess's menu, the Settings frame, the live stream, the shortcuts, the undo line, the answers to decision cards and their queue, the space switcher, the formatter's context, links written as addresses followed without a reload (`useFollow`), the focus of a small form that opens in a page (`useFocusInside`, `focus.ts`: into the form, then back to where it was), what signing out does (`signed-out.ts`), adding things (`adding/`, [below](#adding-things-and-the-microphone)) |
| `web/src/api/` | The API's types, generated (`schema.ts`), and the typed client (`client.ts`) |
| `web/src/components/` | The component library: typed data and callbacks in, nothing fetched. The icons (`icons.svg`) and one icon per action (`actions.ts`) |
| `web/src/guides/` | The setup guides: what a guide is (`guide.ts`), one file per thing to set up, and all of them (`all.ts`) ([below](#adding-a-setup-guide)) |
| `web/src/pencil/` | The pencil: the shapes, the strokes, the moments of DESIGN.md's Motion, and `Marks`, which reads every duration and easing from a token and removes what a component drew when it unmounts |
| `web/src/gallery/` | The gallery at `/gallery`: every component, state and moment, in development builds only |
| `web/src/lib/` | Code with no UI: writes (`api.ts`, with the CSRF header and an idempotency key kept across retries), the formatter (`format.ts`), the hours of a week as they are drawn and dragged (`hours.ts`), whether the window is a phone's (`phone.ts`), the read-only state of an update (`updating.ts`), passkeys (`passkeys.ts`, the browser's `navigator.credentials`), the session and what ending it forgets (`session.ts`), where signing in goes on to (`return-to.ts`), leaving for another site's sign-in and coming back (`leaving.ts`), the device's database (`device-db.ts`), what it keeps for offline (`offline.ts`) and what was added until it is sent (`captures-kept.ts`, `captures-send.ts`), the files brought over, sent in pieces (`dump-send.ts`), the microphone (`recorder.ts`), the words said aloud (`spoken.ts`, `say-date.ts`) and their sound (`reading.ts`), the screen kept on meanwhile (`screen-on.ts`), what other apps share (`shared-in.ts`), the `#`, `@` and `p1` of a line (`shortcuts.ts`), pictures (`pictures.ts`), the one parser of [Markdown](#markdown) and a text's words alone (`markdown.ts`), the user's theme in this tab (`theme.ts`) |
| `web/src/styles/index.css` | The one stylesheet: layers, tokens, Tailwind, fonts, base styles, and `components.css` imported in the components layer |
| `web/src/styles/components.css` | The components' look, plain CSS, also built into `mockups.html`: the one source |
| `web/tests/` | Tests of the build and the page, not of one module: the built CSS and a theme over it, the production build, `mode.js`, the rules on the components' sources, the mockups page's scripts |
| `web/e2e/` | The [end-to-end journeys](#end-to-end-journeys): the real stack, in a browser |
| `web/vite.config.ts` | Vite, the dev server's proxy, the manifest and the service worker, and Vitest |

Imports use the `@/` alias for `web/src/`.

## Addresses

The app and the API share one origin. The API owns `/api/...` (every future route goes under it), `/oauth/...` (where a provider sends the browser back after a sign-in), `/health`, `/ready` and, in development, `/docs`, `/redoc` and `/openapi.json`. The app owns every other address.

- **Development:** Vite serves the app and forwards the API's addresses to the API, at `JESS_API_URL` (default `http://127.0.0.1:8080`, where `python -m jess api` listens). The list is `API_PATHS` in `vite.config.ts`.
- **Production:** the API serves the built app from its own image (`jess/api/web_app.py`, enabled by `web.dist` in the settings). A route of the API always wins. Any other address gets a file of `web/dist/` if one has that path, a 404 if its last segment has a dot (a missing script must not get the page), and the page otherwise, where the router takes over. An unknown address under `/api` is a 404, as without the app.
- **Caching:** the hashed files under `/assets/` are cached for a year (`immutable`); everything else, the page, `sw.js`, `mode.js` and the manifest included, is `no-cache`, so a new version is seen at the next load.
- **Nothing from another server:** fonts, icons and images are files of the app; nothing loads from a CDN. The page's `Content-Security-Policy` is `default-src 'self'`, so the browser refuses what would. No inline script: it would need the policy loosened.

## Signing in

Every address but `/sign-in` (and `/gallery` in development) needs a session: the root route's `beforeLoad` (`web/src/shell/frame-route.ts`) asks `GET /api/session` once, through TanStack Query (`SESSION_QUERY_KEY`), and sends anyone without one to `/sign-in?next=<the address>`. When the live stream is refused, the frame asks again, and goes to sign in once the session has ended. Signing in writes `true` there, then goes on to `next` only if it is an address of this site (`returnTo`). The router gets the app's `QueryClient` as its context: `createAppRouter(queryClient, history?)`. In development, Jess's address is `http://localhost:5173`, Vite's: passkeys made there work only there.

## The API

The types of the API are generated from its OpenAPI document: `uv run scripts/api_client.py` writes `web/src/api/schema.ts` (with `openapi-typescript`, from `pnpm --dir web install`). Run it after changing a route or a model the API answers; CI's `web` job fails when the file doesn't match (`--check`). Never edit it.

- **Reads:** `api.GET("/api/spaces")` from `web/src/api/client.ts`, typed by the path; `dataOf` gives the data or throws an `ApiError` with the status and the `error` code.
- **Shown before it is read:** a screen that shows what a press did from its own state, until the data has it, drops that state after `await readAgain(client, key)` (`web/src/shell/live.ts`), never after `invalidateQueries` alone: its promise is done before the components have the new data, so the old would show for a moment.
- **Writes:** in a screen, `useWrite()` (`web/src/shell/undo-context.ts`): `await write((init) => api.POST("/api/spaces", { body, ...init }))`. `init` carries the CSRF header and an idempotency key, the same each time the write is sent again after the network failed (`withKey`, `web/src/lib/api.ts`); the undo line then shows the change's summary, with Undo; `write(call, (written) => line)` shows a line of the screen's own instead, in the voice's words from what came back (Activity keeps the summary). A refusal throws an `ApiError`. Outside a screen (signing in), `write(path, body)` of `web/src/lib/api.ts`.
- **During an update** the API refuses writes with 503 `updating`: every write's answer passes `noteAnswer`, and the frame says "I'm updating" (`web/src/lib/updating.ts`). A screen does nothing of its own.

## Adding a screen

The navigation is built from `web/src/screens.ts`, so a screen is listed only once it exists, and never before (the plan, First use).

1. Write it in `web/src/routes/<screen>/`, from its approved mockup. Its route is a child of `frameRoute` (`web/src/shell/frame-route.ts`), so it is in the frame and needs a session.
2. Export it as a `Screen` (`web/src/shell/registry.ts`): the route, its other addresses if any (`more`, such as the whole page of a project, `/projects/<id>`), and its entry: the label, the address, the icon, a tab or Jess's menu, and its `order` among them (the comment of `ScreenEntry` gives each screen's).
3. Add it to `SCREENS` in `web/src/screens.ts`. The router adds its route, the header and the phone show its tab or menu entry, and `/` opens the first tab.
4. When it shows one task or project, call `useItemOnScreen(id)` (`web/src/shell/chats-context.ts`), `null` while none is open: a chat started from the Jess bar is then about it.
5. Show words that may be someone else's (an email, an event, a name) as text, and a link that comes with them with `<OutsideLink>` (`web/src/components/outside-link.tsx`): it is a link only at an `https` address.

`web/src/routes/activity/screen.tsx` is the example; `web/src/routes/projects/screen.tsx` has a second address. Test the screen through the router (`renderAt` of `web/src/test/app.tsx`, with `serve` and `fakeEventSource` of `web/src/test/fakes.ts`).

## Adding a settings page

A page is a `SettingsPage` (`web/src/shell/registry.ts`): its id (its address, `/settings/<id>`), its title, the line under it in the phone's list, and its component, which shows the page's content only: the frame gives the list, the title on a phone and Back. Add it to `SETTINGS_PAGES` in `web/src/screens.ts`, in the order of `setup-settings.js`. A page reached from another one gives that page's id in `under`: it is not in the list, where the other stays marked, and it shows `<PageFrame back=…>` (`web/src/routes/settings/connect-page.tsx`), as `home-route.tsx` does. To ask before leaving a page with text not saved, show `<AskBeforeLeaving unsaved={…} />` (`web/src/shell/ask-before-leaving.tsx`), which also asks before another `?open=` of the same screen; `<LeaveIt>` is the button that closes what is being written. Settings joins Jess's menu with its first page. The pages are in `web/src/routes/settings/` (`pages.ts` lists them); a setting changes with `useChangeSettings()` (`data.ts`), which shows the change on the undo line and gives every screen the new settings at once.

## Secrets

A key or a login is typed in a `SecretInput`, or in a `CodeInput` when it is one field of a larger form (both in `web/src/components/field.tsx`), and saved with `saveValue()` (`web/src/lib/secure-field.ts`), which opens a secure field and posts the value to its one-time path; `handOver()` does it for a value that is passed on and kept nowhere. Never put a value in a query, in the saved Inbox, in an answer to a card or in any other request.

## Adding an onboarding step

The onboarding (features §4b) is a list of steps, `SETUP_STEPS` in `web/src/routes/setup/steps.ts`, fixed in each release. A milestone that sets something up adds its step there, in the same change, and nothing else in the app: the wizard, its count, Back and Skip, where it continues, Settings, You and the Inbox's card read the list, and none of them names a step.

1. Write its screen in `web/src/routes/setup/<step>-step.tsx`, from its approved mockup: what Jess says (`<Say>`), the card, then `<StepEnd go="…" />`, inside a `<form>`. What has forms of its own, such as the windows editor, goes beside that form, never in it. The wizard gives the count, Skip and Back around it. Its form sends with `useStepSubmit(send, refusal)` (`web/src/routes/setup/step.ts`): `send` writes through the API, as every write does, then the wizard goes on; throwing a `StepRefused` stays, saying why. The screen shows what is there already, so going through it again changes it and never creates it twice.
2. Add a `SetupStep` to `SETUP_STEPS`:

| Field | What it is |
| --- | --- |
| `id` | Stable, never renamed: Jess stores it with what you skipped, and the step's address is `/setup/<id>` |
| `order` | Its place, in the order of §4b: the comment of `SetupStep` gives each step's |
| `title` | Its name in Settings, You |
| `done` | How it knows it is done, read from what it sets up: `doneWhen(query, (data) => …)`, with a `liveQuery`, so every device agrees. When no data tells, as your windows are there from the start and a brain dump is a note like any other, the step's button sends `POST /api/onboarding/confirm` and `done` reads that mark from `onboardingQuery` (`progress.ts`) |
| `skip` | `{}` for Skip for now, `{ label, note }` for other words and a note beside it, `false` when it can't be skipped |
| `screen` | The step's component |
| `news` | The question and line of its Inbox card, for someone who finished before the release that adds it; `false` for a step whose card Jess raises itself |
| `when` | Who the step is for, when not everyone, as `done` is written: until its data says so, it isn't in the wizard, its count or Settings, and finishing doesn't mark it as met |
| `wide` | As wide as a week, for a step drawn on one |

A feature worth trying gets a `Feature` in `FEATURES`, beside it: its id, the card's words, the step that sets it up and, when it isn't for everyone, `when`: what in the data says that it is for you.

**What follows from the list.** `/setup` opens the first step neither done nor skipped, on any device; `/` opens it too until the onboarding is finished, which the last step's button does (`POST /api/onboarding/finish`, with the id of every feature and of every step that is for you). Skip records the step as skipped (`POST /api/onboarding/skip`), and Settings, You lists it with Set up until it is done. Once you finished, the frame sends this release's steps not done and the features that are for you (`POST /api/onboarding/news`), and Jess raises one Inbox card for each you never met, once: "Set it up" opens the step, then the Inbox again; "Skip for now" leaves it in Settings. Sign in is the one step shown without a session (`open`), at `/setup/sign-in`: on a fresh Jess (`GET /api/setup` answers `fresh`), anyone without a session is sent there instead of `/sign-in`.

**Test it** through the router with `fakeOnboarding` of `web/src/test/fake-onboarding.ts`; `web/src/routes/setup/setup.test.tsx` adds a step to the list in a test and finds it in the wizard and on the card. The [end-to-end journeys](#end-to-end-journeys) name the steps: add the new one's id to `STEPS` in `web/e2e/journey.ts`, or the Inbox may offer it as news in the journeys that start signed in, and go through it in `web/e2e/onboarding.spec.ts`.

## Adding a setup guide

A setup guide is for what the user makes on someone else's site: a bucket, a key, an app (features §18c, [tech §5.6](../spec/technical/05-connectors.md)). It is plain data, and `SetupGuide` draws every one.

1. **Define it** in `web/src/guides/`, as a `Guide` (`guide.ts`), and add it to `GUIDES` in `all.ts`. Providers of one thing share their fields and test, and differ in their steps: see `bucket.ts`.
2. **Steps:** one action each, a verb first, with the page to open linked in the sentence (`{ text, href }`). Take the address from the provider's own documentation, HTTPS, and open it before you commit. A value to take there goes in `copy`; what to do once it is there, in `then`; what to bring back, in `fields`, with `secret` for a key, and `hint` when it doesn't stay in the vault.
3. **The test:** a line for each check once it passed, and for each problem the API can answer, its words and the number of the step that fixes it. Its note names that step or links its page; with `again`, the screen puts a button beside it that takes the step again. The types refuse a problem left out. What can't be tested says why (`none`).
4. **The screen** shows `<HelpedGuide guide values results onTest />` (`web/src/routes/chats/guide-help.tsx`: a `SetupGuide` with Help me with this, which tells the chat what `results` found) and, once tested, `<GuideResults test results />`, which shows a problem that stopped several checks once. The secret typed is given to `onTest` and is in no state: send it with `saveValue` ([Secrets](#secrets)), then call `clear`, `onTest`'s second argument, once it is saved. Until then its field keeps it, so a failed test is tried again without typing. When the guide ends elsewhere than in its own test, such as a sign-in, its `end` takes the button's place, and `stopped` tells the help why that failed; findings shown on a page of their own go in `<HelpBeside>`, never inside a form; `after` shows something to choose after a step, by its number; `inside` ends a step itself with what only Jess knows, such as the computers of your tailnet (`home-route-guide.tsx`); `saved` gives what to show in place of a field Jess has already, and `onTyped` tells what is typed in a field, never in a secret one, for links that depend on it, or another field, which `fillIn` (`web/src/lib/fill-in.ts`) fills.
5. **Show it** in the gallery when it uses something no other guide does.

`guides.test.ts` checks every guide: no image, links in HTTPS and never to a code host, and each problem naming a step that exists. Instructions live in the guide, beside the fields they fill, never in a page elsewhere.

To open another site's sign-in, use `leaveFor(address, from)` (`web/src/lib/leaving.ts`): you come back to the page `from`, or to Settings, Connections when it is null. The provider's redirect always opens Settings, Connections, whose route goes on to `from` with what the redirect brought in the address: the page reads it with `connectSearch` (`web/src/routes/connect/search.ts`). Opening Settings any other way forgets `from`.

## Shortcuts

Screens name actions, never keys: `useShortcut("next", () => …)` (`web/src/shell/shortcut-registry.ts`) runs while the component is shown; the newest registration of an action wins. The actions and their default keys are `DEFAULT_KEYS` in `web/src/shell/keys.ts`; a new action gets its default there, unique. The user's own keys come from the settings (`shortcuts`) and win over the defaults. A letter matches the key's printed letter, a digit the digit row's place (so `1` needs no Shift on AZERTY), and a letter of another script falls back to the key's place. Nothing fires while typing in a field or with Ctrl, Alt or Cmd, and Enter on a focused button or link presses it rather than firing a shortcut. A button shows its key with `useShortcutKey(action)`, in a `<kbd>`, which a phone hides, and so does the frame when Settings turns keys on buttons off (`keys_shown`): only hidden, so a screen may still find a button by its key. Shortcuts register when the component commits, so a key pressed as soon as it shows already works.

## Live queries

The app keeps one stream open, `/api/events` (`web/src/shell/live.ts`). A change names the tables it wrote; the app refetches every query that reads one of them. So a query that shows data from the API declares its tables:

```ts
export const spacesQuery = liveQuery({
  queryKey: ["spaces"],
  queryFn: async () => dataOf(await api.GET("/api/spaces")),
  tables: ["spaces"],
});
```

Every change writes `change_sets` too, so a query on Activity says `["change_sets"]`; `*` refetches on any change. After a gap the stream can't replay, everything is refetched. Nothing else to do: a change made in another tab, or by the worker, shows without a reload.

## Formats

The formatter, `web/src/lib/format.ts`, writes every date, time and amount on a screen (D49): ESLint refuses `Intl` and `toLocale…String` anywhere else but in `web/src/lib/say-date.ts`, which writes in words the dates of what is [read aloud](#listen), and `web/src/lib/time-zones.ts`, which lists the time zones and compares their clocks. In a screen, `useFormat()` (`web/src/shell/format.tsx`) gives it in the browser's language, or `en-<region>` with the region override: `format.time(at)`, `format.day(at)` (Today, Yesterday, the weekday, `Tue 22/12`, `14/01/27`), `format.monthDay(at)` (`22/12`, `14/01/27` in another year), `format.when(at)`, `format.ago(at)`, `format.amount(value, "EUR")`, `format.dollars(cost)` (what models cost: `$13.90`, `$20`, `under $0.01`), `format.price(value)` (a model's price, two figures: `$0.053`), `format.month(day)` (`December`), `format.size(bytes)` (`1.2 GB`, `12 kB`, 1000 at a time), `format.distance(meters)` (`400 m`, `1.4 km`), `format.firstDayOfWeek()`. For a calendar: `format.longDay(at)` (`Tuesday 22/12`), `format.columnDay(day)` (a column's head), `format.hour(9)` (`09:00`, or `9 AM`), `format.timeOfDay(570)` (`09:30`, from minutes since midnight), `format.weekdayName(0, "short")` (`Mon`), and `format.clock(at)`, the hours a clock shows then (9.5 at 09:30), which places an event and is never shown. `format.moment(day, minutes)` is its reverse, the moment of a place on a day: use it for a time picked or dragged, as it holds on the days the clocks change (a skipped hour gives the one after it). The words around them are Jess's ([voice.md](../brand/voice.md), Mechanics).

For a screen that follows the clock, `useNow()` (`web/src/shell/now.ts`) gives the time, moving on as each minute begins and when the app is looked at again, so the day changes at midnight without a reload. The Week and Today use it.

Text a model wrote goes through `written(format, text)` (`web/src/lib/markers.ts`), which writes its [marked dates, times and amounts](../as-built/chat.md#the-agent-loop) with the same formatter.

## Listen

`<Listen id text what />` (`web/src/shell/listen.tsx`) reads a text of Jess's aloud, with its Pause and Stop, and shows nothing until a model that reads aloud is picked. `id` names the text in the whole app, `text` is as Jess wrote it, Markdown and markers included, and `what` says what it is to a screen reader ("this reply"). `web/src/lib/spoken.ts` makes the words one says and cuts them in parts; `web/src/lib/reading.ts` plays one text at a time, whatever the screen. Test with `fakeSound()` and `sound(seconds)` of `web/src/test/fake-sound.ts`.

## The undo line and the space switcher

- **Undo line:** the last write sent through `useWrite` shows its summary with Undo, and its key, `z` by default, for 10 seconds; it acts on the last action only (D53). Activity undoes older ones with `useUndo()`. `useSay()` shows a line of its own, with an Undo of its own (an answer not sent yet). `useDone()` shows a change made another way, with Undo by its change set, and counts down to `heldUntil` when what it did waits. A line with a change set is kept in the tab, so it survives a reload; one of `useSay()` isn't. A screen with a place for the line (the Inbox's foot) gives it with `useUndoSlot()` as a ref; elsewhere it floats at the bottom.
- **Space switcher:** `<SpaceSwitcher />` (`web/src/shell/space-switcher.tsx`) in a list's filters, and `useSpace()` (`web/src/shell/space.ts`): the space chosen on this device, or null for all. Every list filters by it.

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
| `components` | `components.css`: a component's look, in a readable class (`.btn`, `.item`, `.approval`, D51); then `screens.css`: the frame's and the screens' shared patterns (`.frame`, `.menu`, `.panes`, `.list-row`, `.settings`), from the mockups' `shell.css` and `jess.css`, for the window's width rather than a drawn phone; then `plan.css`: Projects, the item page and the Week (`.p-*`), from the mockups' `plan.css` and `plan-2.css`; then `today.css`: Today, the brief and the wrap (`.today-*`, `.day-*`, `.brief`), from the mockups' `daily.css`; then `review.css`: the weekly review (`.review-*`), from the same; then `chats.css`: the Jess bar, Chats and a guide's help (`.chats`, `.talk`, `.composer`), from the same; then `capture.css`: adding things (`.add-*`, `.added`, `.mic`, `.voice`), from the same; then `brain.css`: the Brain (`.brain`, `.tree`), from the mockups' `jess.css`; then `sources.css`: a source open (`.source`, `.passage`) |
| `utilities` | Tailwind's utilities, for layout inside a page |

Outside any layer: `@font-face` (a layer doesn't apply to it) and Tailwind's `@property` rules. `web/tests/styles.test.ts` builds the stylesheet and fails on any other rule outside a layer.

The reduced-motion rule is `!important`: in a layer, `!important` beats an unlayered `!important`, so the device's setting wins over a theme.

## Tokens in Tailwind

Tailwind's theme names the tokens with `@theme inline reference`, and its own colors, fonts, radii, shadows and spacing are removed. So:

- A utility is the token's variable itself: `bg-accent` is `background-color: var(--accent)`, `p-4` is `padding: var(--space-4)`. Changing the variable, in the dark mode or in a theme, changes every utility that uses it. `web/tests/styles.test.ts` checks it for the accent.
- Only the design system's values exist: `bg-red-500` or `p-5` builds nothing.
- Type sizes have no utility: the tokens are a size and a line height together (`--text-title: 30px/36px`), used in `font:` by the base and component classes.

A new token goes into `tokens.json`, then `uv run scripts/design_system.py`, then a line of the `@theme` block if a utility needs it. One a theme may set, or whose value changes, goes in [the `theme` skill](scripts.md#changing-a-skill-that-comes-with-jess) too.

## Modes

The mode is `data-mode="light"` or `"dark"` on `<html>`. `web/public/mode.js` sets it before the first paint, from the choice saved in `localStorage` under `jess-mode`, else light. It is a blocking classic script, first in the page's `<head>`, before any style; `web/tests/mode.test.ts` checks both. The Theme settings page saves the choice under the same key.

## Fonts and images

Besley and Source Sans 3 are `@font-face` rules in `index.css` pointing at `web/design/assets/`; Vite copies them into the build with a hash. The logo is `.logo`: its two masks filled with `--accent` and `--ink`, so it follows the mode and a theme; a theme's own logo replaces it with an `<img class="logo">` of the same size (`Logo`, `web/src/components/nav.tsx`). The app icons are copied from `web/design/icons/` to `/icons/` by a small plugin in `vite.config.ts`, which also serves them in development.

## Installing and offline

- **Manifest:** Jess's own is `MANIFEST` in `vite.config.ts`, built into `web/dist/manifest.webmanifest`: the name, `standalone`, the light paper as its colors (read from `tokens.json`), and the 192 px, 512 px and maskable 512 px icons. The page links to `/api/manifest.webmanifest` (`crossorigin="use-credentials"`), which the API serves from it with the theme's name and icon for a signed-in session (`jess/api/manifest.py`), so `vite-plugin-pwa` writes none (`manifest: false`). In development, with no built app, that address is a 404.
- **Service worker:** `web/src/sw.ts` (`strategies: "injectManifest"`: the build writes the list of files into it, and `/sw.js`). It is Jess's own rather than a generated one because it also takes what is shared and sends what waits. It precaches the app shell (the page, scripts, styles, fonts, logo), so the app opens with the server stopped after one visit. At runtime it keeps only the live theme's files and the manifest (`/api/theme/live/` and `/api/manifest.webmanifest`, network first, cache `jess-theme`); a navigation to an API address goes to the network. The data read offline is in IndexedDB, not in the service worker: see below.
- **Shared by other apps:** the manifest's `share_target` posts to `/share`, which the service worker alone answers (`web/src/lib/shared-in.ts`): it keeps what came and goes to `/today?add=shared`. Any page can post there, so it must only ever queue, as outside material. The manifest's `shortcuts` open `/today?add=typing` and `?add=recording`.
- **Notifications:** `web/src/lib/pushed.ts` shows what is pushed and answers a press. What came goes through `toldOf` (`web/src/lib/told.ts`), here and in the app's own notice: it checks its shape and that its address is in the app. Ask the browser for permission only through `allowHere` (`web/src/lib/push-device.ts`), from a press; a screen uses `useHere` (`web/src/routes/settings/use-here.ts`), which calls it and follows what the browser allows, and shows `<Blocked>` (`this-device.tsx`, beside it) when it can't show any. Test with `pushBrowser` of `web/src/test/fake-browser.ts`.
- **Updates:** a new version's service worker takes over as soon as it is installed and reloads the page (`registerType: "autoUpdate"`); old caches are deleted. Nobody clears anything.

## Decision cards and offline answers

- **Rendering:** `web/src/routes/inbox/card.tsx` draws a card from its typed payload: choose, confirm and fill in with `DecisionCard`, approve with `ApprovalCard` alone (D44), which only `approve-card.tsx` fills, from the payload and never from `beside`, a routine that keeps failing (kind `runs.failed`) and a script Jess couldn't mend (`scripts.stuck`) with `FailureCard`, an account that can't be read or whose sign-in ends soon with `AccountCard` (`account-card.tsx`), a text that seems to give orders with `InjectionCard` (its passage plain text, never Markdown), and an effect Jess can't be sure of with `FailureCard` (both in `effect-cards.tsx`, with what is beside them and beside an approval). Each `ButtonAnswer` names its `action`, which gives its icon; one with `onOpen` opens something ("Change it", "Replace the key") and answers nothing, so the card stays. Mail's cards that aren't approvals are in `mail-cards.tsx` and `mail-day.tsx`, what sits beside them in `mail-aside.tsx`; `Changeable` (`text-change.tsx`) lets a card's text be written again in its place. What was found in outside material (kind `captures.proposals`) is a `FoundCard`, filled by `found-card.tsx`, with a Skip for each thing; while its things can't be read, it is the plain `DecisionCard`. What a card's kind keeps beside it (`beside` in `GET /api/decisions`) is drawn by `web/src/routes/inbox/beside.tsx` (an account's by `account-card.tsx`, the plan's by `plan-cards.tsx`, with its words in `plan-words.ts`, a change of model's by `model-aside.tsx`, with its words in `model-words.ts`, the home route's by `home-route-aside.tsx`, the work Jess takes by `work-cards.tsx`), except the schedule rule a line of yours would be, drawn in the card itself by `web/src/routes/rules/offered.tsx`, its words and foot by `time-words.ts`; its icon and line in a list by `row-words.ts`. Add what sits beside a new kind to `CardAsides` (`asides.tsx`), which the Inbox and [a chat about a card](../as-built/chat.md#about-an-inbox-card) both show: it draws nothing for the other kinds. A template it doesn't know says so and has no answer. Plain text is text; Jess's Markdown goes through `<Markdown>` (`web/src/components/markdown.tsx`), which makes elements, never HTML, headings and tables included, and links only to `http` and `https`.
- **On another screen:** `ShownCard` (`shown-card.tsx`) draws a card with why its answer came back, and `useAnswerCard(back)` (`use-answer-card.ts`) answers it and opens what the answer asks for, coming back to `back` after a setup step. The Inbox uses them, and so does `Answers` (`web/src/routes/today/answers.tsx`), which draws cards in place in Today and in Settings, How to work with me: an answer does the same in each. `/inbox?open=<card id>` opens the Inbox on a card.
- **Answering:** `useAnswers().answer(card, answer, label)` (`web/src/shell/answers-context.ts`, provided by the frame). The answer is kept in IndexedDB with its idempotency key and the card's version (`web/src/lib/offline.ts`), then sent; the line shows Jess's summary with Undo, or, when what the yes allows waits (`held_s`), the card's title and the seconds left. What can't go now (offline, updating) waits, says "Saved here", and goes in order when the device is back online, when Jess is back, or when the app opens again; Undo before that takes it out of the queue. A refused one (`stale_decision`, `calendar_unread`, a pasted key, or an answer that no longer fits) comes back in `refused`, with why. One sent whose card is still open (`open`) came too late to be done: the Inbox is read again, and the card shows what can be answered now.
- **Keys:** questions answer with `one` `two` `three`, approvals with `yes` `change` `no`: two lists of actions, so they never share a key; `talk` opens the chat about the open card. A card asking for a yes that opens in place of an answered one, in the Inbox or in a chat, ignores presses for a moment (`ARMING_MS`, `answering.ts`), so a second tap can't approve it. No key sets the tick "Don't ask again"; shortcuts still work while it has the focus, and the space bar ticks it.
- **Read offline:** the Inbox's query and Today's (`networkMode: "always"`) fall back to the last Inbox and the last day saved when Jess can't be reached; the screen then says from when it is. The saved day may be of an earlier one: show its date, never call it today. The last brief and wrap do the same (`lastRunQuery`, `web/src/routes/routines/runs.ts`).
- **Signing out:** when the session is found ended (`sessionEnded`, `web/src/lib/session.ts`), the saved Inbox, day, brief and wrap, the names of projects and labels, the queue of answers, the undo line kept in the tab, and their queries are forgotten. What was added and not sent yet stays ([below](#adding-things-and-the-microphone)).

## Adding things and the microphone

- **From a screen:** `useAdding()` (`web/src/shell/adding/context.ts`, provided by the frame) opens the panel (`show`), adds (`addText`, `addFile`) and records (`record`). `<MicButton>` and `<AddButton>` (`mic.tsx`) are the two ways in; `chat` gives a mic the chat its words go to.
- **On the device first:** never send a capture yourself. `keep` it (`web/src/lib/captures-kept.ts`; `keepFile` for a file, with its content), and `sendKept()` sends it (`captures-send.ts`, a file with `upload.ts`, which says how much went), one text and one file at a time across tabs and the service worker. Its id is made on the device by `newId`, counts up, and is its idempotency key, so sending twice adds once. Never send a file over `MOST_FILE_BYTES`, the most the server can be set to take: far over it, the server stops listening, which looks like a lost connection, and the file would be sent again for ever.
- **A file's or a thread's words** are someone else's, their names included: show them as React's text, never as HTML or Markdown. `PassageLink` (`web/src/routes/sources/passage-link.tsx`) is the way to a passage: in the app for a file, in Gmail for a thread.
- **One database:** every store is in `web/src/lib/device-db.ts`; a new one raises its version there. The service worker opens it too, so nothing it imports may touch the page.
- **Signing out** keeps what was not sent yet, unlike the answers: only this device has it.
- **Tests:** `fakeCaptures` and `fakeMicrophone` (`web/src/test/fake-captures.ts`) are a Jess that can be out of reach and a microphone that hears.

## Tests

The [testing rules](testing.md) apply: a test earns its place. Vitest, with jsdom for the app and Node for the build tests (`// @vitest-environment node` at the top of the file).

- Screens are tested through the router (`renderAt` of `src/test/app.tsx`, a memory history), with the API and the live stream faked (`serve` and `fakeEventSource` of `src/test/fakes.ts`; a path may have `*` for a segment): `src/router.test.tsx`, `src/routes/activity/activity.test.tsx`. The Inbox's tests use a stateful Jess (`src/test/fake-jess.ts`) that can be out of reach, updating, signed out or refusing an answer.
- Wait for what the screen shows (`findBy…`, `waitFor`), never for an amount of time. How long a wait lasts before it gives up is set once for all tests (`src/test/setup.ts`, and `testTimeout` in `vite.config.ts`), far above what a page takes on a busy machine, so it only catches a hang. Never set one for a single test, never raise it to get a flaky test through, and never use `vi.waitFor` or `vi.waitUntil`, which give up after 1 s whatever is set (ESLint refuses them).
- A fake gets the address as it was sent: decode an id taken from `url.pathname` (`decodeURIComponent`), as a server does. Otherwise an id with a space matches nothing, and the screen shows the change only until it reads the data again.
- `inboxTests()` (`src/test/inbox.ts`) sets the date to noon UTC. Where the words follow the local hour, set a local time instead, `vi.setSystemTime(new Date(2026, 11, 17, 12))`, so the test passes in any time zone: `src/routes/today/today.test.tsx`.
- IndexedDB is `fake-indexeddb`, empty for each test (`src/test/setup.ts`).
- Logic with branches gets its own table of cases, beside its file: `src/lib/format.test.ts`, `src/shell/keys.test.ts`.
- Rules about the built output (layers, tokens) build it in the test: `web/tests/styles.test.ts`.
- What depends on the styles, such as a closed dialog being hidden, renders the component with the real stylesheet, imported with `?inline`, and reads the computed style: `src/components/confirm.test.tsx`.
- What serves the app is tested in Python: `tests/test_web_app.py`. CI also starts the image and fetches `/`, an app address and an unknown API address.

## End-to-end journeys

A journey is what a person does, on the real stack: the image, PostgreSQL, the worker and `secrets`, against a fake Google, OpenRouter and push service. `uv run scripts/e2e.py` starts a stack of its own, runs every journey on a computer and on a phone, and removes it (Linux or macOS, Docker); `-- --project desktop task` runs one file on one of them, and `--keep` leaves the stack up at <http://localhost:18080>. The Nightly workflow runs them each night, and by hand from Actions, split over four jobs with a stack each (`-- --shard 1/4`); it isn't part of `ci-ok`.

A journey costs seconds each night: write one for a milestone's main flow, and leave the cases to the screens' own tests above.

1. Add `web/e2e/<what you do>.spec.ts`, and import `test` and `expect` from `./journey`, never from Playwright: each journey then starts from a Jess just installed, a fake Google and a fake OpenRouter just started, so it passes alone and in any order.
2. Take `jess`, a page signed in, the onboarding behind it; or `page`, the same browser before anything is set up. Both have a virtual passkey device. `test.use({ met: … })` leaves out steps of `STEPS`, which `jess` then finds on the Inbox as a step a release added.
3. Find things as a person does, by role and name, and expect what the screen shows: Playwright waits for it. After a save, expect what only the saved screen has, and never the words alone: the field you typed in has them too, and leaving before the answer cuts the save short. Find a reply in a chat by `getByRole("paragraph")`: the list of chats has its last words too. Never sleep, and never wait for what the worker raises by itself, such as the recovery kit's card: it checks every 15 seconds or more, and an expectation waits 10. Where the phone's screen differs, ask `project.name`. Answer a card with `answerCard(button)`: a card that asks for a yes ignores presses for a moment after it takes the place of an answered one, so it presses until the card leaves.
4. For what the journey needs but isn't about, call the API with `write(jess, method, path, body)` and `read(jess, path)`. `openWeek(jess)` opens the Week.
5. Take `google` to change what is there: `putEvent`, `moveEvent`, `putContact`, `putPlace`, `addAccount` (`connect(jess, account)` of `web/e2e/connect.ts` then signs in to it, and `connectAndTest` also waits for its test and its Jess calendar), or what goes wrong with `switch({ switched_off: ["calendar"] })` (or `people`, `gmail`), `switch({ unreachable: [id] })`, `endSignIn()` and `expireSyncTokens()` (`web/e2e/google.ts`). Its first account is the recorded one (`tests/recordings/google/`). `events(calendar)` gives what a calendar holds there: check a plan against it, not only against the screen. For mail, `connect(jess, account, { on: true, send: true })` also asks for the mailbox, `receiveEmail({ sender, subject, text })` has an email arrive, and `drafts()` and `sent()` give what Gmail holds. `ageEmails(days)` makes all of them older. An email there before the account is connected is read and sorted right away; one that comes later waits for the next read, 90 seconds after the last. `web/e2e/letters.ts` has the steps the journeys about mail share: `emailArrives` for an email read and sorted, `openCard` on either screen, and `readMail(jess, connection)` to have the mailbox read now. To let days go by with no answer, call its `passDays(google, days)`: Jess's clock is real, so the emails get older instead, in Gmail and in what Jess keeps of them. What Jess only looks at while recent, such as whether an email you sent asks for something (3 days), comes before that. `web/e2e/mail.spec.ts` and `web/e2e/email-thread.spec.ts` are the examples. Everything in it is invented.
6. For the plan, start from `planningDesk(jess, google)` of `web/e2e/planning.ts`: an account with its Jess calendar, and hours that begin next Monday, so the plan is the same whichever day the journey runs. It pauses the daily check of the plan, which the worker otherwise tries by itself within seconds of the first plan. `replan(jess)` presses Replan and waits for the plan; give any other expectation that waits for one `PLANNED`, a longer timeout. `nextWeek(day, time)` gives a moment of that week: a journey's own dates are in the browser's time zone, which `playwright.config.ts` sets for both. Change something in Google right before Replan: the worker reads an account again 90 seconds after its last read, and would then move a block by itself. To let time pass, set the browser's clock (`jess.clock.install`); Jess's own stays, and for mail `passDays` ages the past (point 5).
7. For what calls a model, take `models` (`web/e2e/models.ts`): `setUp(jess)` saves the key and picks the models, and `next({ calls: "plan_replan" }, { says: "Your week is planned." })` gives what the next calls answer, in order. The tools it calls are Jess's own and really run. A reply with `held` begins, then waits for `release()`: use it to look at Jess while it replies. `wasTold("3,150")` says whether a model was given these words to read, such as a page of the Brain. A call you gave no answer for fails. `web/e2e/chat.spec.ts` is the example. An effect that reaches someone else without a card, because a rule allows it, first asks the safety checker: give its answer, a `final_result`, between the tool's call and the reply, as `web/e2e/effects.spec.ts` does. An email or a message to an address you never confirmed asks one more, after its text is written: whether the address fits the person (`name_fits`, `company_fits`). Without its answer, it takes the next one given. What a model writes for the script library is really checked and run, in the sandbox: `web/e2e/library.ts` has a script to start from (`keepEggs`), `ask` for a question in a new chat, and `CHECKED`, the longer timeout for what waits for the checks. `web/e2e/scripts.spec.ts` and `web/e2e/routine.spec.ts` are the examples. The browser's microphone is a fake one that beeps: `hears("Call the plumber")` gives what the next recording says, then the tool `final_result` what is found in it, as in `web/e2e/note.spec.ts`.

A journey that fails leaves its trace, its screenshot and the containers' logs in `web/test-results/`, and a report in `web/playwright-report/`; the workflow keeps each job's as `failed-journeys-<shard>`. Open a trace with `pnpm --dir web exec playwright show-trace <trace.zip>`. Nothing is tried again: a journey that fails once is fixed at its cause.

**The fake Google** (`tests/fake_google/`) answers the sign-in, the tokens, the calendar list, events (pages, sync tokens and their 410, etags, writes), contacts and their search, mail with its history, labels (put on emails and taken off too), drafts and sending, files in Drive with their search, changes and sharing, and Google Maps. A journey has an email arrive with `POST /control/accounts/{account}/emails`, and reads the drafts at `/control/accounts/{account}/drafts` and what was sent at `/control/accounts/{account}/sent`. `PUT /control/accounts/{account}/files/{file}` puts a file or a folder in its Drive. A new call to Google is added there with the rule Google applies to it, checked in `tests/test_fake_google.py`: a fake that forgives more than Google hides the bug. It doesn't expand repeating events: a journey gives each time as an event, with `recurringEventId`. `secrets` uses it only where `app_environment` is `test` ([as built](../as-built/stack.md#end-to-end-stack)).

**The fake OpenRouter** (`tests/fake_openrouter_server.py`) serves the one of the app's own tests (`tests/fake_openrouter.py`): the key's test, the models with their prices, streamed replies, what is said in recordings, and the sound of what is read aloud. `secrets` uses it under the same condition.

**The fake push service** (`tests/fake_push_server.py`, at `JESS_E2E_PUSH`) stands for the browsers' own. `POST /control/devices` with the key of `GET /api/push` makes a device and gives the subscription to add; `GET /control/devices/{id}/messages` reads what reached it, decrypted; `DELETE /control/devices/{id}` makes it gone. A journey uses it through `Push` (`web/e2e/push.ts`): `Push.in` gives this browser one of its devices, `messages` what reached it, and `press` hands one to the service worker and presses it. Close the app (`about:blank`) before setting what is to be pushed, with `writeClosed` of `web/e2e/journey.ts`: while it is in front, nothing is. It needs `test.use({ channel: "chromium" })`: the headless shell refuses notifications.

## Components

- **One look, one source.** A component's look is a readable class in `components.css`, state is in attributes (`aria-pressed`, `aria-current`, `data-state`), and Tailwind's utilities only lay things out. `mockups.html` is built from the same file.
- **Data in, callbacks out.** A component takes typed, already formatted data and callbacks, and fetches nothing. A button is told its `action`, which gives its icon.
- **The state first, the drawing after.** A tap changes the state at once; the pencil draws afterwards from `useDrawn`, and the next tap never waits. A component's `Marks` stops its timers and animations and removes its marks when it unmounts.
- **Only tokens.** No raw color, font, duration or easing in `components.css`, `src/components/` or `src/pencil/`: a new value is a token first. `web/tests/rules.test.ts` checks it, and that only `ApprovalCard` uses the approval frame, filled by `approve-card.tsx` alone (D44).
- **The gallery** (`/gallery`, development only) shows every component and state, every pencil moment, the colors, type and contrast, with switches for the mode, the phone's width and reduced motion. A new component or variant goes into it in the same change. `web/tests/build.test.ts` checks it isn't in a production build.
- **Themes.** `web/tests/styles.test.ts` checks that an unlayered theme (`web/tests/fixtures/theme.css`) can change the colors and fonts, a button's look, hide the pencil and animate a done item.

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

`web/src/lib/theme.ts` holds the theme of the tab: one `<link id="jess-theme">`, last in the head, to the live `theme.css` while the theme is on, or to the draft's during a preview. Only the frame starts it (`useTheme`, `web/src/shell/use-theme.ts`), so the sign-in screen never loads a theme. A preview's 15 seconds are a timeout of that module, never an effect of a component or an event a stylesheet can stop; Keep in the preview's bar (`web/src/shell/theme-preview.tsx`) ends it. `?theme=off` is read in `main.tsx`, before the router changes the address, and kept in sessionStorage. Nothing in a component may wait for a theme or read one of its styles.

**The assistant's name and logo** come with the theme (D61): `useAssistant()` of `web/src/lib/theme.ts` gives the name, and the addresses of the logo and icon (null for Jess's own), from the live theme's `theme.json`, the draft's name and logo during a preview, and Jess's own when no theme is shown, on the sign-in screen and with `?theme=off`. The same module sets the page's title and icon links. Copy that names the assistant takes the name from it, never a literal "Jess": `web/tests/rules.test.ts` fails on one outside `lib/theme.ts` and the screens before sign-in. The wordmark is the name, lowercased by CSS.
