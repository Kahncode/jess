import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { leaveFor } from "@/lib/leaving";
import { renderAt } from "@/test/app";
import { type Answer, FakeEventSource, fakeEventSource, serve } from "@/test/fakes";
import { FakeItems, item } from "@/test/items";
import { trip } from "@/test/day";
import { block, calendar, event } from "@/test/week";

vi.mock("@/lib/leaving", async (original) => ({
  ...(await original<typeof import("@/lib/leaving")>()),
  leaveFor: vi.fn(),
}));

const at = (day: number, hour: number) => new Date(2026, 11, day, hour).toISOString();
// Wednesday 16/12/26, noon where the tests run
const NOW = new Date(2026, 11, 16, 12);

type Period = Schemas["CalendarPeriod"];
const CALENDARS = [
  calendar("Work"),
  calendar("Home", { color: "#0b8043" }),
  calendar("Client", { color: "#f4511e" }),
];

function week(period: Partial<Period>, more: Record<string, Answer> = {}) {
  const held: Period = { events: [], blocks: [], calendars: CALENDARS, ...period };
  const items = new FakeItems(held.blocks.map((b) => item(b.item_id, { title: b.title })));
  const get = vi.fn((url: URL) => {
    const [from, to] = ["starts_at", "ends_at"].map((n) =>
      Date.parse(url.searchParams.get(n) ?? ""),
    );
    const events = held.events.filter(
      (e) => Date.parse(e.starts_at) < (to ?? 0) && Date.parse(e.ends_at) > (from ?? 0),
    );
    return Response.json({ ...held, events });
  });
  serve(items.routes({ "GET /api/calendar/events": get, ...more }));
  return { held, items };
}

const entry = (name: RegExp) => screen.findByRole("button", { name });
const heading = (name: string) => screen.findByRole("heading", { level: 1, name });

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  vi.spyOn(navigator, "language", "get").mockReturnValue("en-GB");
  fakeEventSource();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  vi.mocked(leaveFor).mockClear();
});

function onPhone() {
  vi.stubGlobal("matchMedia", () => ({
    matches: true,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

it("shows every account's events in its color, and a change in Google without a reload", async () => {
  const { held } = week({
    events: [
      event("Standup", at(14, 9), at(14, 10)),
      event("Dinner", at(15, 19), at(15, 21), { calendar_id: "Home" }),
      event("Kickoff", at(17, 9), at(17, 10), { calendar_id: "Client" }),
      event("Turned down", at(17, 9), at(17, 10), { reply: "declined" }),
    ],
  });
  renderAt("/week");

  const colors = [];
  for (const name of [/^Standup, .*, Work$/, /^Dinner, .*, Home$/, /^Kickoff, .*, Client$/])
    colors.push((await entry(name)).style.getPropertyValue("--calendar"));
  expect(colors).toEqual(["#039be5", "#0b8043", "#f4511e"]);
  expect(screen.queryByRole("button", { name: /Turned down/ })).toBeNull();
  const thursday = screen.getByRole("group", { name: "Thursday 17/12" });
  expect(within(thursday).getAllByRole("button")).toHaveLength(1);

  held.events = [event("Moved", at(14, 11), at(14, 12))];
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: ["calendar_events"] });
  });
  expect(await entry(/^Moved/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /^Standup/ })).toBeNull();
});

it("shows other people's words as text, and links the event to Google", async () => {
  const html = '<img src=x onerror="alert(1)"><b>Bring</b> <a href="https://bad.example">this</a>';
  const link = "https://www.google.com/calendar/event?eid=abc&authuser=work%40example.org";
  week({
    events: [
      event("call", at(16, 14), at(16, 15), {
        title: "<b>Call</b>",
        description: html,
        place: "<i>Room 2</i>",
        author: "sam@example.org",
        untrusted: true,
        link,
      }),
    ],
  });
  renderAt("/week?open=call");

  const details = await screen.findByRole("region", { name: "Details" });
  expect(await within(details).findByRole("heading", { name: "<b>Call</b>" })).toBeInTheDocument();
  const quoted = within(details).getByText(html);
  expect(quoted.closest("figure")).toHaveTextContent("sam@example.org");
  expect(within(details).getByText("<i>Room 2</i>")).toBeInTheDocument();
  expect(document.querySelector("main :is(img, a[href*='bad.example'])")).toBeNull();
  const open = within(details).getByRole("link", { name: "Open in Google" });
  expect(open).toHaveAttribute("href", link);
  expect(open).toHaveAttribute("rel", expect.stringContaining("noopener"));
});

it("moves by button and key, keeps the day in the address, and comes back to today", async () => {
  week({ events: [event("Later", at(23, 9), at(23, 10))] });
  const { router } = renderAt("/week");
  const search = () => router.state.location.search;
  await heading("This week");

  fireEvent.click(screen.getByRole("button", { name: "Week after" }));
  await heading("Next week");
  expect(search()).toEqual({ day: "2026-12-23" });
  expect(await entry(/^Later/)).toBeInTheDocument();
  fireEvent.keyDown(document.body, { key: "k", code: "KeyK" });
  await heading("This week");
  expect(search()).toEqual({});
  fireEvent.keyDown(document.body, { key: "k", code: "KeyK" });
  await heading("Last week");
  fireEvent.keyDown(document.body, { key: "t", code: "KeyT" });
  await heading("This week");
});

it("shows one day on a phone, moved by a swipe across, with what you open over it", async () => {
  onPhone();
  week({
    events: [event("Today's", at(16, 9), at(16, 10)), event("Tomorrow's", at(17, 9), at(17, 10))],
  });
  const { router } = renderAt("/week");
  await heading("Wednesday");
  const opener = await entry(/^Today's/);
  expect(screen.queryByRole("button", { name: /^Tomorrow's/ })).toBeNull();

  fireEvent.click(opener);
  await waitFor(() => {
    expect(screen.getByRole("heading", { name: "Today's" })).toHaveFocus();
  });
  fireEvent.keyDown(screen.getByRole("heading", { name: "Today's" }), { key: "Escape" });
  await waitFor(() => {
    expect(opener).toHaveFocus();
  });

  const swipe = (x: number, y: number) => {
    const touch = (clientX: number, clientY: number) => [{ clientX, clientY }];
    fireEvent.touchStart(opener, { touches: touch(200, 200) });
    fireEvent.touchEnd(opener, { changedTouches: touch(200 + x, 200 + y) });
  };
  // Down the page, it scrolls
  swipe(-80, 300);
  expect(router.state.location.search).toEqual({});
  swipe(-120, 10);
  await heading("Thursday");
  expect(router.state.location.search).toEqual({ day: "2026-12-17" });
  expect(await entry(/^Tomorrow's/)).toBeInTheDocument();
});

it("opens a block with its task, and says what it clashes with", async () => {
  const { items } = week({
    events: [event("Call with Marta", at(17, 9), at(17, 10))],
    blocks: [block("Slides", at(17, 9), at(17, 11))],
  });
  renderAt("/week");

  const slides = await entry(/^Slides, .* at the same time as an event$/);
  expect(await screen.findByText(/is at the same time as Call with Marta/)).toBeInTheDocument();
  fireEvent.click(slides);
  const details = screen.getByRole("region", { name: "Details" });
  expect(await within(details).findByRole("link", { name: "Open page" })).toHaveAttribute(
    "href",
    "/projects/item-Slides",
  );
  await within(details).findByText("2 h");
  const done = within(details).getByRole("button", { name: "Done" });
  await waitFor(() => {
    expect(done).toBeEnabled();
  });
  fireEvent.click(done);
  await waitFor(() => {
    expect(items.items.get("item-Slides")?.status).toBe("done");
  });
});

it("keeps Done off while a block's task can't be read, says so, and reads it again", async () => {
  let down = true;
  week(
    { blocks: [block("Slides", at(17, 9), at(17, 11))] },
    {
      "GET /api/items/item-Slides": () =>
        down
          ? new Response(null, { status: 500 })
          : Response.json({ ...item("item-Slides"), parent: null, children: [] }),
    },
  );
  renderAt("/week");

  fireEvent.click(await entry(/^Slides/));
  const details = screen.getByRole("region", { name: "Details" });
  expect(await within(details).findByText(/can't read this task/)).toBeInTheDocument();
  const done = within(details).getByRole("button", { name: "Done" });
  expect(done).toBeDisabled();

  down = false;
  fireEvent.click(within(details).getByRole("button", { name: "Try again" }));
  await waitFor(() => {
    expect(done).toBeEnabled();
  });
  expect(within(details).queryByText(/can't read this task/)).toBeNull();
});

it("names a calendar it can't read, marks its events with their time, and signs in again", async () => {
  const cut = calendar("Home", { problem: "sign_in_ended", last_read_at: at(16, 8) });
  const signIn = vi.fn(() =>
    Response.json({ address: "https://accounts.google.com/x", seconds: 9 }),
  );
  week(
    {
      calendars: [CALENDARS[0] ?? cut, cut],
      events: [
        event("Dinner", at(16, 19), at(16, 21), { calendar_id: "Home" }),
        event("Standup", at(16, 9), at(16, 10)),
      ],
    },
    { "POST /api/connections/connection-Home/sign-in": signIn },
  );
  renderAt("/week");

  expect(await screen.findByText("I can't read your Home calendar.")).toBeInTheDocument();
  expect(screen.getByText(/Its events are as of 08:00 today\./)).toBeInTheDocument();
  expect(await entry(/^Dinner, .*, as last read at 08:00 today$/)).toHaveAttribute("data-stale");
  expect(await entry(/^Standup, .*, Work$/)).not.toHaveAttribute("data-stale");

  fireEvent.click(screen.getByRole("button", { name: /^Reconnect/ }));
  await waitFor(() => {
    expect(leaveFor).toHaveBeenCalledWith("https://accounts.google.com/x", null);
  });
});

it("reads an account again when Google only didn't answer, without a new sign-in", async () => {
  const test = vi.fn(() =>
    Response.json({ change_set_id: null, summary: null, value: { connection: {}, problem: null } }),
  );
  week(
    { calendars: [calendar("Home", { problem: "unreachable" })] },
    { "POST /api/connections/connection-Home/test": test },
  );
  renderAt("/week");

  fireEvent.click(await screen.findByRole("button", { name: /^Reconnect/ }));
  expect(await screen.findByText(/I'm reading it again/)).toBeInTheDocument();
  expect(test).toHaveBeenCalledOnce();
  expect(leaveFor).not.toHaveBeenCalled();
});

it("shows where a trip goes in Google's words of now, beside your own places", async () => {
  const more = { origin: "1 Example Street", destination: "the shop", destination_place_id: "p1" };
  week(
    {},
    {
      "GET /api/travel": () => Response.json([trip("t1", at(16, 14), at(16, 15), more)]),
      "GET /api/travel/t1/ways": () => Response.json([]),
      "GET /api/places/p1/now": () => Response.json({ name: "Zephyr", address: "Quai 7" }),
    },
  );
  renderAt("/week");
  fireEvent.click(await entry(/Bike/));
  const to = await screen.findByText("To");
  await waitFor(() => {
    expect(to.nextSibling).toHaveTextContent("Zephyr, Quai 7 Google Maps");
  });
  expect(screen.getByText("From").nextSibling).toHaveTextContent(/^1 Example Street$/);
});
