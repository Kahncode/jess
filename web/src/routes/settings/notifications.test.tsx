import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { Formatter } from "@/lib/format";
import { quietLines } from "@/routes/settings/notifications-data";
import { renderAt } from "@/test/app";
import { browserSays } from "@/test/fake-browser";
import { fakeConnections } from "@/test/fake-connections";
import { device, fakeSettings, type Held } from "@/test/fake-settings";
import { type Answer, fakeEventSource } from "@/test/fakes";

const KEY = "BA".padEnd(87, "A");
const SETTINGS: Held["settings"] = {
  shortcuts: {},
  keys_shown: true,
  locale: navigator.language,
  notify_decisions: true,
  notify_failures: true,
  notify_asked: true,
  notify_check_ins: true,
  notify_sessions: true,
  notify_limit: null,
};

/** A browser with a push service, as the page sees it. `answers`: what you say when it asks. */
function browser(permission: NotificationPermission, answers: NotificationPermission = "granted") {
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

function open(more: Record<string, Answer> = {}) {
  const pushed: Schemas["DevicePush"][] = [
    { id: "here", on: false, hide_details: false },
    { id: "phone", on: true, hide_details: true },
  ];
  const writes: string[] = [];
  const took = () => Response.json({ change_set_id: null, summary: null, value: null });
  const held = fakeSettings(
    { settings: SETTINGS, devices: [device("here", "p", true), device("phone", "p")] },
    fakeConnections(),
    {
      "GET /api/push": () => Response.json({ key: KEY, on: pushed[0]?.on }),
      "GET /api/push/devices": () => Response.json(pushed),
      "PUT /api/push/device": () => {
        writes.push("on");
        pushed.splice(0, 1, { id: "here", on: true, hide_details: false });
        return took();
      },
      "DELETE /api/push/devices/*": (url) => {
        writes.push(`off ${url.pathname.split("/").at(-1) ?? ""}`);
        for (const each of pushed) if (url.pathname.endsWith(`/${each.id}`)) each.on = false;
        return took();
      },
      "PUT /api/push/devices/*/details": (url, { body }) => {
        writes.push(`${url.pathname.split("/")[4] ?? ""} ${JSON.stringify(body)}`);
        return took();
      },
      "GET /api/notifications/quiet": () => Response.json([]),
      "GET /api/rituals": () => Response.json([]),
      "GET /api/automations": () => Response.json([]),
      "GET /api/notifications/less": () => Response.json([]),
      ...more,
    },
  );
  renderAt("/settings/notifications");
  return { held, writes };
}

const onHere = () => screen.findByRole("switch", { name: "Notifications on this computer" });

beforeEach(fakeEventSource);
afterEach(() => {
  vi.unstubAllGlobals();
});

it("asks the browser only from a tap, then has them sent here, and turns them off", async () => {
  const { asked, state } = browser("default");
  const { writes } = open();
  const here = await onHere();
  expect(asked).not.toHaveBeenCalled();

  fireEvent.click(here);
  await waitFor(() => {
    expect(here).toBeChecked();
  });
  expect([asked.mock.calls.length, writes]).toEqual([1, ["on"]]);

  fireEvent.click(here);
  await waitFor(() => {
    expect(here).not.toBeChecked();
  });
  expect(writes.at(-1)).toBe("off here");
  await waitFor(() => {
    expect(state.subscription).toBeNull();
  });
});

it("says how to change it once the browser refused", async () => {
  browser("default", "denied");
  const { writes } = open();
  fireEvent.click(await onHere());
  await screen.findByText(/This browser blocks them/);
  expect(screen.queryByRole("switch", { name: "Notifications on this computer" })).toBeNull();
  expect(writes).toEqual([]);
});

it("gives the steps on an iPhone, where the app has to be on the home screen first", async () => {
  const userAgent = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/604.1";
  browserSays({ userAgent });
  open();
  await screen.findByText(/Add to Home Screen/);
});

it("changes another device from here, but can't turn it on", async () => {
  browser("granted");
  const { writes } = open();
  const phone = "Safari on iPhone";
  const hide = await screen.findByRole("switch", { name: `Hide the details on ${phone}` });
  expect(hide).toBeChecked();
  fireEvent.click(hide);
  await waitFor(() => {
    expect(writes).toHaveLength(1);
  });
  fireEvent.click(screen.getByRole("switch", { name: `Notifications on ${phone}` }));
  await screen.findByText("Turn them on from there, on this page");
  expect(writes).toEqual(['phone {"hidden":false}', "off phone"]);
});

it("turns a kind off, and takes a limit or none", async () => {
  browser("granted");
  const { held } = open();
  fireEvent.click(await screen.findByRole("switch", { name: "Your check-ins" }));
  const limit = screen.getByRole("textbox", { name: "Notifications a day" });
  const type = (value: string) => {
    fireEvent.change(limit, { target: { value } });
    fireEvent.blur(limit);
  };
  type("0");
  await screen.findByText("Type a number from 1 to 100, or nothing.");
  type("5");
  await waitFor(() => {
    expect(held.settings.notify_limit).toBe(5);
  });
  type("");
  await waitFor(() => {
    expect(held.settings.notify_limit).toBeNull();
  });
  expect(held.settings.notify_check_ins).toBe(false);
});

it("lists what it watches for and what you want less of, and adds one through a chat", async () => {
  browser("granted");
  const said: unknown[] = [];
  const again: string[] = [];
  open({
    "GET /api/automations": () =>
      Response.json([
        {
          kind: "reminder",
          group: "later",
          name: "Pay the hall",
          reminder_id: "r1",
          waits: { said: "Book the hall is done", unread: false },
          next_at: null,
          paused: null,
        },
        { kind: "routine", group: "later", name: "Morning brief", routine: "b", paused: null },
      ]),
    "GET /api/notifications/less": () =>
      Response.json([{ id: "l1", sort: "x", name: "New labels", created_at: "2026-12-02T08:00Z" }]),
    "DELETE /api/notifications/less/*": (url) => {
      again.push(url.pathname);
      return Response.json({ change_set_id: "c", summary: "I tell you again", value: null });
    },
    "POST /api/chats": (_, { body }) => {
      said.push((body as { text: string }).text);
      return Response.json({ chat_id: "chat1", message_id: "m1", keys: [] });
    },
  });
  const when = await screen.findByRole("region", { name: "Tell me when" });
  await within(when).findByText("When Book the hall is done");
  expect(within(when).queryByText("Morning brief")).toBeNull();
  fireEvent.click(await screen.findByRole("button", { name: "Tell me again: New labels" }));
  await waitFor(() => {
    expect(again).toEqual(["/api/notifications/less/l1"]);
  });
  const field = within(when).getByRole("textbox", { name: "Tell me when" });
  fireEvent.change(field, { target: { value: "the review ends" } });
  fireEvent.click(within(when).getByRole("button", { name: "Add" }));
  await waitFor(() => {
    expect(said).toEqual(["Tell me when the review ends"]);
  });
});

it("says the quiet hours by the days that have the same ones", () => {
  const at = (day: number, hour: number) => new Date(2026, 11, day, hour).toISOString();
  // Monday 14/12 to Friday 18/12 at 22, and the weekend from Friday
  const nights = [14, 15, 16, 17].map((day) => ({
    starts_at: at(day, 22),
    ends_at: at(day + 1, 7),
  }));
  const times = [...nights, { starts_at: at(18, 18), ends_at: at(21, 7) }];
  const format = new Formatter("en-GB");
  expect(quietLines(format, times, new Date(2026, 11, 14, 12))).toEqual([
    { days: "Mon to Thu", times: "22:00 to 07:00", note: "Today from 22:00" },
    { days: "Fri", times: "18:00 to Mon 07:00", note: null },
  ]);
  expect(quietLines(format, times, new Date(2026, 11, 14, 23))[0]?.note).toBe("Now, until 07:00");
  // On Friday evening they end on Monday
  expect(quietLines(format, times, new Date(2026, 11, 18, 20)).at(-1)?.note).toBe(
    "Now, until Mon 07:00",
  );
  // From Saturday 12:00 to Sunday 14:00, more than a day; then until the Monday of the week after next
  const long = [
    { starts_at: at(19, 12), ends_at: at(20, 14) },
    { starts_at: at(20, 18), ends_at: at(28, 7) },
  ];
  expect(quietLines(format, long, new Date(2026, 11, 19, 15))).toEqual([
    { days: "Sat", times: "12:00 to Sun 14:00", note: "Now, until Sun 14:00" },
    { days: "Sun", times: "18:00 to Mon 28/12 07:00", note: null },
  ]);
});

it("says there are no quiet hours without a window, and that windows may leave none", async () => {
  browser("granted");
  const windows: object[] = [];
  open({ "GET /api/windows": () => Response.json(windows) });
  await screen.findByText(/^None until you have a window/);
  cleanup();
  windows.push({ id: "w1", name: "Always" });
  open({ "GET /api/windows": () => Response.json(windows) });
  await screen.findByText(/^None: your windows leave no time/);
});
