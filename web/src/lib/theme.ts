// The user's theme in this tab (tech §1.19): one <link> to its theme.css, after Jess's styles and in no layer, so any
// of its rules wins over Jess's. Only the frame starts it: the sign-in screen never loads a theme.
//
// - The live theme shows while it is on. The device remembers it, its version included, so it shows offline too; the
//   service worker keeps its files (vite.config.ts).
// - A preview shows the draft in this tab alone, and goes back after 15 seconds unless kept. Its timer is a plain
//   timeout of this module, which a stylesheet can't reach; a reload forgets the preview.
// - `?theme=off` leaves the theme out in this tab until it is closed: the tab's sessionStorage keeps it.

import { useSyncExternalStore } from "react";

export const PREVIEW_MS = 15_000;
export const LIVE_KEY = "jess-theme";
const OFF_KEY = "jess-theme-off";
const LINK_ID = "jess-theme";
export const THEME_CACHE = "jess-theme";

export interface ThemeState {
  /** The live theme's version while it is on, else null. */
  live: string | null;
  /** When the preview goes back, while there is one. */
  previewUntil: number | null;
  /** `?theme=off` in this tab. */
  off: boolean;
}

let state: ThemeState = { live: null, previewUntil: null, off: false };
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

function render() {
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
    off: stored(() => sessionStorage, OFF_KEY) === "1",
  });
  return () => {
    started = false;
    endPreview();
    render();
  };
}

/** The live theme's version while it is on, null while it is off or none was kept: what Jess says now. */
export function setLiveTheme(version: string | null) {
  store(() => localStorage, LIVE_KEY, version);
  if (version !== state.live) set({ live: version });
}

/** Show the draft in this tab, and go back to before after 15 seconds. */
export function previewTheme(now: number = Date.now()) {
  clearTimeout(timer);
  previewNonce = String(now);
  timer = setTimeout(endPreview, PREVIEW_MS);
  set({ previewUntil: now + PREVIEW_MS });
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
  set({ live: null, previewUntil: null });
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
