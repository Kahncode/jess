// What a browser tells the page of itself, for the tests of a device's name.

import { vi } from "vitest";

/** The browser, as the page sees it: its hints over jsdom's own navigator. */
export function browserSays(hints: Record<string, unknown>) {
  const own = navigator;
  vi.stubGlobal(
    "navigator",
    new Proxy(own, {
      has: (_, name) => name in hints || name in own,
      get: (_, name) => {
        if (typeof name === "string" && name in hints) return hints[name];
        const value: unknown = Reflect.get(own, name, own);
        return typeof value === "function" ? (value.bind(own) as unknown) : value;
      },
    }),
  );
}

export function openedInstalled(installed: boolean) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: installed && query === "(display-mode: standalone)",
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

/** Chromium's hints, its model answered so. */
export const modelGiven = (answer: () => Promise<{ model?: string }>) => ({
  brands: [{ brand: "Google Chrome" }],
  getHighEntropyValues: answer,
});
