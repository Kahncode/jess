import { act, renderHook } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import {
  type Assistant,
  endPreview,
  JESS,
  LIVE_KEY,
  noteThemeOff,
  PREVIEW_MS,
  previewTheme,
  setLiveTheme,
  startTheme,
  useAssistant,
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

const JARVIS = { name: "Jarvis", logo: "jarvis.svg", icon: "icon.png" };

function assistant(): { current: Assistant } {
  return renderHook(() => useAssistant()).result;
}

it("names the assistant, and shows its logo, title and icon, from the live theme.json", () => {
  stop = startTheme();
  const shown = assistant();
  act(() => {
    setLiveTheme("v1", JARVIS);
  });

  expect(shown.current).toEqual({
    name: "Jarvis",
    logo: "/api/theme/live/jarvis.svg?v=v1",
    icon: "/api/theme/live/icon.png?v=v1",
  });
  expect(document.title).toBe("Jarvis");
  act(() => {
    setLiveTheme(null);
  });
  expect(shown.current).toEqual(JESS);
  expect(document.title).toBe("Jess");
});

it("previews the draft's name and logo, keeping the installed app's icon, and goes back", () => {
  stop = startTheme();
  setLiveTheme("v1", { icon: "icon.png" });
  const shown = assistant();

  act(() => {
    previewTheme({ name: "Friday", logo: "friday.png" }, 7);
  });
  expect(shown.current).toEqual({
    name: "Friday",
    logo: "/api/theme/draft/friday.png?preview=7",
    icon: "/api/theme/live/icon.png?v=v1",
  });
  act(() => {
    vi.advanceTimersByTime(PREVIEW_MS);
  });
  expect(shown.current.name).toBe("Jess");
  expect(shown.current.logo).toBeNull();
});

it("is Jess with ?theme=off, and once the frame is gone, as on the sign-in screen", () => {
  stop = startTheme();
  setLiveTheme("v1", JARVIS);
  stop();
  expect(assistant().current).toEqual(JESS);

  noteThemeOff("?theme=off");
  stop = startTheme();
  expect(assistant().current).toEqual(JESS);
});
