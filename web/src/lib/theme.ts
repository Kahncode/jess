// The user's theme in this tab (tech §1.19): one <link> to its theme.css, after Jess's styles and in no layer, so any
// of its rules wins over Jess's. Only the frame starts it: the sign-in screen never loads a theme.
//
// - The live theme shows while it is on. The device remembers it, its version included, so it shows offline too; the
//   service worker keeps its files (vite.config.ts).
// - A preview shows the draft in this tab alone, and goes back after 15 seconds unless kept. Its timer is a plain
//   timeout of this module, which a stylesheet can't reach; a reload forgets the preview.
// - `?theme=off` leaves the theme out in this tab until it is closed: the tab's sessionStorage keeps it.
// - The assistant's name, logo and app icon come with the theme, from its theme.json (D60): the live one's while it
//   shows, the draft's name and logo during a preview, Jess's own otherwise. The page's title and icons follow them.

import { useSyncExternalStore } from "react";

export const PREVIEW_MS = 15_000;
export const LIVE_KEY = "jess-theme";
const JSON_KEY = "jess-theme-json";
const OFF_KEY = "jess-theme-off";
const LINK_ID = "jess-theme";
export const THEME_CACHE = "jess-theme";

/** What a theme's theme.json says of the assistant, as the API gives it: each one left out is Jess's own. */
export interface ThemeJson {
  name?: string | null;
  logo?: string | null;
  icon?: string | null;
}

/** The assistant as this tab shows it: its name, and the addresses of its logo and icon, null for Jess's own. */
export interface Assistant {
  name: string;
  logo: string | null;
  icon: string | null;
}

// Jess's own name: the one place the app spells it, for the sign-in screen and whenever no theme names the assistant
export const JESS: Assistant = { name: "Jess", logo: null, icon: null };

export interface ThemeState {
  /** The live theme's version while it is on, else null. */
  live: string | null;
  /** When the preview goes back, while there is one. */
  previewUntil: number | null;
  /** `?theme=off` in this tab. */
  off: boolean;
  /** The live theme's theme.json, and the draft's for a preview. */
  liveJson: ThemeJson | null;
  draftJson: ThemeJson;
  /** Who the assistant is in this tab, from the above. */
  assistant: Assistant;
}

let state: ThemeState = {
  live: null,
  previewUntil: null,
  off: false,
  liveJson: null,
  draftJson: {},
  assistant: JESS,
};
let previewNonce = "";
let timer: ReturnType<typeof setTimeout> | undefined;
let started = false;
const listeners = new Set<() => void>();

function stored(storage: () => Storage, key: string): string | null {
  try {
    return storage().getItem(key);
  } catch {
    return null;
  }
}

function store(storage: () => Storage, key: string, value: string | null) {
  try {
    if (value === null) storage().removeItem(key);
    else storage().setItem(key, value);
  } catch {
    // Private browsing without storage: the theme still shows in this tab
  }
}

function href(): string | null {
  if (!started || state.off) return null;
  if (state.previewUntil !== null) return `/api/theme/draft/theme.css?preview=${previewNonce}`;
  return state.live === null
    ? null
    : `/api/theme/live/theme.css?v=${encodeURIComponent(state.live)}`;
}

function file(folder: "draft" | "live", name: string | null | undefined, query: string) {
  return name ? `/api/theme/${folder}/${encodeURIComponent(name)}?${query}` : null;
}

function assistantOf(): Assistant {
  if (!started || state.off) return JESS;
  const live = state.live === null ? null : (state.liveJson ?? {});
  const version = `v=${encodeURIComponent(state.live ?? "")}`;
  // The icon is the installed app's: a preview leaves it as it is
  const icon = file("live", live?.icon, version);
  if (state.previewUntil !== null) {
    const draft = state.draftJson;
    const logo = file("draft", draft.logo, `preview=${previewNonce}`);
    return { name: draft.name ?? JESS.name, logo, icon };
  }
  if (live === null) return JESS;
  return { name: live.name ?? JESS.name, logo: file("live", live.logo, version), icon };
}

/** The page's title and icons: the assistant's, or back to the page's own. */
function renderPage(assistant: Assistant) {
  document.title = assistant.name;
  for (const icon of document.querySelectorAll<HTMLLinkElement>(
    'link[rel="icon"], link[rel="apple-touch-icon"]',
  )) {
    icon.dataset.own ??= icon.getAttribute("href") ?? "";
    icon.setAttribute("href", assistant.icon ?? icon.dataset.own);
  }
}

function render() {
  renderPage(state.assistant);
  const wanted = href();
  let link = document.getElementById(LINK_ID) as HTMLLinkElement | null;
  if (wanted === null) {
    link?.remove();
    return;
  }
  if (!link) {
    link = document.createElement("link");
    link.id = LINK_ID;
    link.rel = "stylesheet";
  }
  if (link.getAttribute("href") !== wanted) link.setAttribute("href", wanted);
  // Last in the head, after Jess's own styles
  if (link !== document.head.lastElementChild) document.head.append(link);
}

function set(next: Partial<ThemeState>) {
  state = { ...state, ...next };
  state.assistant = assistantOf();
  render();
  for (const listener of listeners) listener();
}

/** At the app's start, before the router can change the address: `?theme=off` holds in this tab until it is closed. */
export function noteThemeOff(search: string = location.search) {
  if (new URLSearchParams(search).get("theme") === "off") store(() => sessionStorage, OFF_KEY, "1");
}

/** The frame is shown: the theme of this device, unless `?theme=off` was in this tab's address. Returns the stop. */
export function startTheme(): () => void {
  started = true;
  set({
    live: stored(() => localStorage, LIVE_KEY),
    liveJson: parsed(stored(() => localStorage, JSON_KEY)),
    off: stored(() => sessionStorage, OFF_KEY) === "1",
  });
  return () => {
    started = false;
    endPreview();
    set({});
  };
}

function parsed(json: string | null): ThemeJson | null {
  try {
    return json === null ? null : (JSON.parse(json) as ThemeJson);
  } catch {
    return null;
  }
}

/**
 * The live theme's version and theme.json while it is on, null while it is off or none was kept: what Jess says now.
 */
export function setLiveTheme(version: string | null, json: ThemeJson | null = null) {
  const kept = version === null ? null : JSON.stringify(json ?? {});
  store(() => localStorage, LIVE_KEY, version);
  store(() => localStorage, JSON_KEY, kept);
  if (version !== state.live || kept !== JSON.stringify(state.liveJson))
    set({ live: version, liveJson: parsed(kept) });
}

/** Show the draft, and its theme.json's name and logo, in this tab, and go back to before after 15 seconds. */
export function previewTheme(draft: ThemeJson = {}, now: number = Date.now()) {
  clearTimeout(timer);
  previewNonce = String(now);
  timer = setTimeout(endPreview, PREVIEW_MS);
  set({ previewUntil: now + PREVIEW_MS, draftJson: draft });
}

/** Back to before: the live theme if it is on, or Jess's own look. */
export function endPreview() {
  clearTimeout(timer);
  timer = undefined;
  if (state.previewUntil !== null) set({ previewUntil: null });
}

/** Signed out: the device forgets the theme and its files. */
export async function forgetTheme() {
  store(() => localStorage, LIVE_KEY, null);
  store(() => localStorage, JSON_KEY, null);
  set({ live: null, liveJson: null, previewUntil: null });
  // Not in every browser context, nor in tests
  if ("caches" in globalThis) await caches.delete(THEME_CACHE);
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useThemeState(): ThemeState {
  return useSyncExternalStore(subscribe, () => state);
}

/** Who the assistant is in this tab: Jess, unless the theme shown names it otherwise. */
export function useAssistant(): Assistant {
  return useThemeState().assistant;
}
