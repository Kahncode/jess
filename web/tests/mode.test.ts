// The mode is set before the first paint: the saved choice, else light (docs/guides/frontend-styles.md, Modes)
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { afterEach, describe, expect, it, vi } from "vitest";

const script = readFileSync(join(import.meta.dirname, "../public/mode.js"), "utf8");
const page = readFileSync(join(import.meta.dirname, "../index.html"), "utf8");

function runModeScript(): string | null {
  document.documentElement.removeAttribute("data-mode");
  // eslint-disable-next-line @typescript-eslint/no-implied-eval -- runs the file as the page does
  (new Function(script) as () => void)();
  return document.documentElement.getAttribute("data-mode");
}

afterEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});

describe("mode.js", () => {
  it.each([
    [null, "light"],
    ["dark", "dark"],
    ["light", "light"],
    ["purple", "light"],
  ])("saved %s gives %s", (saved, mode) => {
    if (saved !== null) localStorage.setItem("jess-mode", saved);
    expect(runModeScript()).toBe(mode);
  });

  it("falls back to light when storage can't be read", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(runModeScript()).toBe("light");
  });

  it("runs first in the page, blocking, before any style or module", () => {
    const head = new DOMParser().parseFromString(page, "text/html").head;
    const first = head.querySelector("script, link[rel=stylesheet], style");
    expect(first?.getAttribute("src")).toBe("/mode.js");
    expect(first?.hasAttribute("async")).toBe(false);
    expect(first?.hasAttribute("defer")).toBe(false);
    expect(first?.getAttribute("type")).toBeNull();
  });
});
