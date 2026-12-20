import { afterEach, beforeEach, expect, it, vi } from "vitest";

import {
  endPreview,
  LIVE_KEY,
  noteThemeOff,
  PREVIEW_MS,
  previewTheme,
  setLiveTheme,
  startTheme,
} from "@/lib/theme";

const themeHref = () => document.getElementById("jess-theme")?.getAttribute("href") ?? null;
let stop: () => void = () => undefined;

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  vi.useFakeTimers();
});

afterEach(() => {
  stop();
  vi.useRealTimers();
});

it("loads the live theme last in the head, and the device remembers it for offline", () => {
  document.head.append(document.createElement("style"));
  stop = startTheme();
  setLiveTheme("2026-12-12T10:00:00Z");

  expect(document.head.lastElementChild?.id).toBe("jess-theme");
  expect(themeHref()).toBe("/api/theme/live/theme.css?v=2026-12-12T10%3A00%3A00Z");
  stop();
  expect(themeHref()).toBeNull();
  stop = startTheme();
  expect(themeHref()).toBe("/api/theme/live/theme.css?v=2026-12-12T10%3A00%3A00Z");
});

it("previews the draft in this tab alone, and goes back by itself after 15 seconds", () => {
  stop = startTheme();
  setLiveTheme("v1");
  const saved = localStorage.getItem(LIVE_KEY);

  previewTheme();
  expect(themeHref()).toMatch(/^\/api\/theme\/draft\/theme\.css/);
  expect(localStorage.getItem(LIVE_KEY)).toBe(saved);
  vi.advanceTimersByTime(PREVIEW_MS - 1);
  expect(themeHref()).toMatch(/draft/);
  vi.advanceTimersByTime(1);

  expect(themeHref()).toBe("/api/theme/live/theme.css?v=v1");
});

it("goes back to Jess's own look after a preview when no theme is on", () => {
  stop = startTheme();
  previewTheme();
  endPreview();
  expect(themeHref()).toBeNull();
});

it("leaves the theme out with ?theme=off, for as long as the tab is open", () => {
  noteThemeOff("?theme=off");
  stop = startTheme();
  setLiveTheme("v1");
  previewTheme();
  expect(themeHref()).toBeNull();

  stop();
  noteThemeOff("");
  stop = startTheme();
  expect(themeHref()).toBeNull();
});
