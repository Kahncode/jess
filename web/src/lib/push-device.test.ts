import { afterEach, expect, it, vi } from "vitest";

import { keepHere } from "@/lib/push-device";
import { browserSays } from "@/test/fake-browser";
import { serve } from "@/test/fakes";

const NEW_KEY = "BAQE";
const OLD_KEY = "AQID";

/** The browser holds a subscription made with `held`, if any; Jess's key is the new one. Returns what each did. */
function opened(held: string | null, jess: { on: boolean; kept: boolean }) {
  const did: string[] = [];
  const made = (key: string) => ({
    endpoint: "https://fcm.googleapis.com/fcm/send/1",
    options: { applicationServerKey: Uint8Array.from(atob(key), (c) => c.charCodeAt(0)).buffer },
    getKey: () => new ArrayBuffer(1),
    unsubscribe: () => {
      did.push("unsubscribed");
      return Promise.resolve(true);
    },
  });
  const pushManager = {
    getSubscription: () => Promise.resolve(held && made(held)),
    subscribe: () => Promise.resolve(made(NEW_KEY)),
  };
  browserSays({ serviceWorker: { ready: Promise.resolve({ pushManager }) } });
  vi.stubGlobal("PushManager", vi.fn());
  vi.stubGlobal("Notification", { permission: "granted" });
  serve({
    "GET /api/push": () => Response.json({ key: NEW_KEY, on: jess.on }),
    "GET /api/session": () => Response.json({ id: "here" }),
    "GET /api/push/devices": () =>
      Response.json([
        { id: "here", on: jess.kept, hide_details: false },
        { id: "other", on: true, hide_details: false },
      ]),
    "PUT /api/push/device": (_, { body }) => {
      did.push(`added with ${(body as { key: string }).key}`);
      return Response.json({ change_set_id: null, summary: null, value: "s1" });
    },
  });
  return did;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

it.each([
  ["works: left alone", NEW_KEY, { on: true, kept: true }, []],
  [
    "has the old key: subscribes again",
    OLD_KEY,
    { on: false, kept: true },
    ["unsubscribed", `added with ${NEW_KEY}`],
  ],
  [
    "was dropped by its browser: subscribes again",
    null,
    { on: true, kept: true },
    [`added with ${NEW_KEY}`],
  ],
  [
    "was turned off elsewhere, then the key changed: stays off",
    OLD_KEY,
    { on: false, kept: false },
    ["unsubscribed"],
  ],
])("as the app opens, a device whose subscription %s", async (_, held, jess, expected) => {
  const did = opened(held, jess);
  await keepHere();
  expect(did).toEqual(expected);
});
