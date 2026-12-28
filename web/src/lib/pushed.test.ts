import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { pressed, type PushScope, showPushed } from "@/lib/pushed";
import { type Answer, serve } from "@/test/fakes";

const TOLD = {
  id: "m1",
  title: "Dentist: <b>Thursday</b>?",
  body: "They hold both until 18:00.",
  opens: "/inbox?open=c1",
  less: ["n1"],
};

interface Shown {
  title: string;
  options: NotificationOptions & { actions: { action: string }[] };
}
let shown: Shown[];
let opened: string[];
let windows: { focus: () => Promise<unknown>; postMessage: (message: unknown) => void }[];
const scope: PushScope = {
  registration: {
    showNotification: (title, options) => {
      shown.push({ title, options: options as Shown["options"] });
      return Promise.resolve();
    },
  },
  clients: {
    matchAll: () => Promise.resolve(windows),
    openWindow: (address) => {
      opened.push(address);
      return Promise.resolve(null);
    },
  },
};

const icons = [{ src: "/api/theme/live/ada.png?v=1" }];
const jess = (more: Record<string, Answer> = {}) =>
  serve({ "GET /api/manifest.webmanifest": () => Response.json({ name: "Ada", icons }), ...more });

beforeEach(() => {
  shown = [];
  opened = [];
  windows = [];
  vi.stubGlobal("caches", { match: () => Promise.resolve(undefined) });
});
afterEach(() => {
  vi.unstubAllGlobals();
});

const last = () => {
  const latest = shown.at(-1);
  if (!latest) throw new Error("Nothing was shown");
  return latest;
};
const press = (action = "") =>
  pressed(scope, { data: last().options.data as unknown, close: () => undefined }, action);
const actions = () => last().options.actions.map(({ action }) => action);

it("shows a notification under the assistant's icon, and opens its card where the app is closed", async () => {
  jess();
  await showPushed(scope, JSON.stringify(TOLD));
  expect(last().title).toBe(TOLD.title);
  expect(last().options).toMatchObject({ body: TOLD.body, tag: "m1", icon: icons[0]?.src });
  expect(actions()).toEqual(["open", "less"]);
  await press();
  expect(opened).toEqual(["/inbox?open=c1"]);
});

it("opens its card in the window already open, also when the browser won't bring it to the front", async () => {
  jess();
  const postMessage = vi.fn();
  windows = [{ focus: () => Promise.reject(new Error("Not allowed")), postMessage }];
  await showPushed(scope, JSON.stringify(TOLD));
  await press("open");
  expect(postMessage).toHaveBeenCalledWith({ type: "open-told", opens: "/inbox?open=c1" });
  expect(opened).toEqual([]);
});

it.each([
  "https://elsewhere.example/",
  "//elsewhere.example/a",
  "/\\elsewhere.example",
  "javascript:alert(1)",
  7,
])("never opens an address outside the app: %s", async (opens) => {
  jess();
  await showPushed(scope, JSON.stringify({ ...TOLD, opens }));
  await press();
  expect(opened).toEqual(["/"]);
});

it("shows one without details when it can't be read, or Jess is out of reach", async () => {
  vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
  await showPushed(scope, "not JSON");
  expect(last().options.icon).toBe("/icons/icon-192.png");
  await press();
  expect(opened).toEqual(["/inbox"]);
});

it("says Less of this without opening the app, with Undo", async () => {
  const said: [string, unknown][] = [];
  const took =
    (value: string | null): Answer =>
    (url, { body }) => {
      said.push([url.pathname, body]);
      return Response.json({ change_set_id: "cs1", summary: "", value });
    };
  jess({
    "POST /api/notifications/less": took("From now on this waits for your check-in."),
    "POST /api/activity/*/undo": took(null),
  });
  await showPushed(scope, JSON.stringify(TOLD));
  await press("less");
  expect(said).toEqual([["/api/notifications/less", { notifications: ["n1"] }]]);
  expect(last().options.body).toBe("From now on this waits for your check-in.");
  expect(actions()).toEqual(["open", "undo"]);
  await press("undo");
  expect(said.at(-1)?.[0]).toBe("/api/activity/cs1/undo");
  expect(actions()).toEqual(["open", "less"]);
  expect(opened).toEqual([]);
});

it("keeps the way to its card when Less of this is refused", async () => {
  jess({ "POST /api/notifications/less": () => new Response(null, { status: 401 }) });
  await showPushed(scope, JSON.stringify(TOLD));
  await press("less");
  expect(actions()).toEqual(["open", "less"]);
  await press("open");
  expect(opened).toEqual(["/inbox?open=c1"]);
});
