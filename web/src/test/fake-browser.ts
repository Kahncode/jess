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

/** A browser with a push service, as the page sees it. `answers`: what you say when it asks. */
export function pushBrowser(
  permission: NotificationPermission,
  answers: NotificationPermission = "granted",
) {
  const state = { subscription: null as object | null };
  const asked = vi.fn(() => {
    vi.stubGlobal("Notification", { permission: answers, requestPermission: asked });
    return Promise.resolve(answers);
  });
  const subscription = {
    endpoint: "https://fcm.googleapis.com/fcm/send/1",
    options: { applicationServerKey: new ArrayBuffer(1) },
    getKey: () => new Uint8Array([1, 2]).buffer,
    unsubscribe: () => {
      state.subscription = null;
      return Promise.resolve(true);
    },
  };
  const pushManager = {
    getSubscription: () => Promise.resolve(state.subscription),
    subscribe: () => {
      state.subscription = subscription;
      return Promise.resolve(subscription);
    },
  };
  const worker = Object.assign(new EventTarget(), { ready: Promise.resolve({ pushManager }) });
  browserSays({ serviceWorker: worker });
  vi.stubGlobal("PushManager", vi.fn());
  vi.stubGlobal("Notification", { permission, requestPermission: asked });
  return { asked, state };
}
