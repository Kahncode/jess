import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { card, fakeJess } from "@/test/fake-jess";
import { type Answer, fakeEventSource, serve } from "@/test/fakes";
import { tap } from "@/test/inbox";
import { FakeItems, item } from "@/test/items";
import { facts, LISBON, TRIPS } from "@/test/trips";
import { calendar, event } from "@/test/week";

const NOW = new Date("2026-12-18T11:00:00Z");

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  vi.spyOn(navigator, "language", "get").mockReturnValue("en-GB");
  fakeEventSource();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function onPhone() {
  vi.stubGlobal("matchMedia", () => ({
    matches: true,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

const off = (space: string): Schemas["Off"] => ({
  event_id: "ski",
  space_id: space,
  space,
  why: "time_off",
  title: "Ski week",
  // Whole days where you are: from Tuesday in Lisbon to the end of Thursday at home
  starts_at: "2026-12-22T00:00:00Z",
  ends_at: "2026-12-24T23:00:00Z",
});

const EVENTS = [
  event("Contoso call", "2026-12-22T09:00:00Z", "2026-12-22T10:00:00Z"),
  event("ski", "2026-12-22", "2026-12-25"),
];

const page: Schemas["TripPage"] = {
  ...LISBON,
  waits: [{ item_id: "drawer", title: "Fix the kitchen drawer", where: "Home", waits: true }],
};

function away(more: Record<string, Answer> = {}) {
  const items = new FakeItems([item("p-lisbon", { title: "Lisbon", preset: "project" })]);
  const held = { page };
  const calls: [string, unknown][] = [];
  const write: Answer = (url, { method, body }) => {
    calls.push([`${method} ${url.pathname}`, body]);
    const { waits } = body as { waits?: boolean };
    if (waits !== undefined)
      held.page = { ...page, waits: page.waits.map((each) => ({ ...each, waits })) };
    return Response.json({ change_set_id: "c1", summary: "Done", value: null });
  };
  const day = { spare_minutes: 60, windows: [], off: [off("Work"), off("Personal")] };
  serve(
    items.routes({
      "GET /api/trips": () => Response.json(TRIPS),
      "GET /api/trips/lisbon": () => Response.json(held.page),
      "PATCH /api/trips/lisbon": write,
      "PUT /api/trips/lisbon/waits/drawer": write,
      "GET /api/plan/days": () => Response.json([{ day: "2026-12-22", ...day }]),
      "GET /api/calendar/events": () =>
        Response.json({ events: EVENTS, blocks: [], calendars: [calendar("Work")] }),
      ...more,
    }),
  );
  return calls;
}

describe("the week of a trip", () => {
  it("has a band for the trip and one for time off, and a meeting there and at home", async () => {
    away();
    renderAt("/week?day=2026-12-22");
    const top = within(await screen.findByRole("group", { name: "All day" }));
    await top.findByRole("button", { name: /^Lisbon trip, in Lisbon time/ });
    const bands = top.getAllByRole("button");
    expect(bands.map((band) => [band.textContent, band.style.gridColumn])).toEqual([
      ["Lisbon trip, in Lisbon time", "2 / span 3"],
      ["Time off, Ski week", "3 / span 3"],
    ]);
    expect(bands[0]?.style.gridRow).not.toBe(bands[1]?.style.gridRow);

    fireEvent.click(screen.getByRole("button", { name: /^Contoso call, .*09:00 to 10:00/ }));
    const details = within(screen.getByRole("region", { name: "Details" }));
    expect((await details.findByText("At home")).nextSibling).toHaveTextContent("10:00 to 11:00");
  });

  it("marks its days on a phone, and opens the trip from the day", async () => {
    onPhone();
    away();
    const { router } = renderAt("/week?day=2026-12-22");
    await screen.findByRole("button", { name: "Monday 21/12, on a trip" });
    expect(screen.getByRole("button", { name: "Thursday 24/12, time off" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Lisbon trip, in Lisbon time" }));
    fireEvent.click(await screen.findByRole("link", { name: "Open the trip" }));
    await screen.findByRole("heading", { level: 1, name: "Lisbon trip" });
    expect(router.state.location.pathname).toBe("/trips/lisbon");
  });
});

it("says what a trip changes, and plans there the task you untick", async () => {
  const calls = away();
  renderAt("/trips/lisbon");
  await screen.findByRole("heading", { level: 1, name: "Lisbon trip" });
  expect(
    screen.getByText(/Mon 21\/12 to Wed 23\/12\. It is 1 h behind home\./),
  ).toBeInTheDocument();
  expect(screen.getByText("Mon 21 and Wed 23")).toBeInTheDocument();
  const preview = within(screen.getByRole("heading", { name: "In Lisbon time" }).parentElement!);
  expect(
    await preview.findByRole("button", { name: /^Contoso call, .*09:00 to 10:00/ }),
  ).toBeInTheDocument();

  const drawer = screen.getByRole("checkbox", { name: "Fix the kitchen drawer" });
  fireEvent.click(drawer);
  await waitFor(() => {
    expect(calls).toEqual([["PUT /api/trips/lisbon/waits/drawer", { waits: false }]]);
  });
  expect(drawer).not.toBeChecked();
});

it("changes the trip on its project's page, only what you changed", async () => {
  const calls = away();
  renderAt("/projects/p-lisbon");
  const trip = await screen.findByRole("region", { name: "The trip" });
  expect(trip).toHaveTextContent("Mon 21/12 to Wed 23/12");
  fireEvent.click(within(trip).getByRole("button", { name: "Edit the trip" }));
  const type = (label: string, value: string) =>
    fireEvent.change(within(trip).getByLabelText(label), { target: { value } });
  type("You are back on", "2026-12-24");
  type("Where you stay", "Rua do Exemplo 1");
  fireEvent.click(within(trip).getByRole("button", { name: "Save" }));
  await waitFor(() => {
    const body = { last_day: "2026-12-24", base_address: "Rua do Exemplo 1" };
    expect(calls).toEqual([["PATCH /api/trips/lisbon", body]]);
  });
});

describe("the cards about trips", () => {
  it("say what the trip would change before your yes", async () => {
    const options = [
      { key: "there", label: "Plan in Lisbon time", suggested: false },
      { key: "not_going", label: "I'm not going", suggested: false },
    ];
    const title = "You're in Lisbon: plan in its time?";
    fakeJess([
      card(
        "found",
        { template: "choose", title, line: null, options },
        {
          kind: "trips.found",
          beside: { kind: "trip", ...facts(), project: null },
        },
      ),
    ]);
    renderAt("/inbox");
    const aside = within(await screen.findByRole("complementary"));
    expect(aside.getByText("It is 1 h behind home.")).toBeInTheDocument();
    expect(aside.getByText("A new one, Lisbon")).toBeInTheDocument();
    expect(aside.getByRole("heading", { name: "In Lisbon time" })).toBeInTheDocument();
  });

  it("leave out of a yes the tasks you untick", async () => {
    const waits = (id: string) => ({ item_id: id, title: id, where: "Home" });
    const { state } = fakeJess([
      card(
        "waits",
        {
          template: "confirm",
          title: "2 tasks wait",
          line: null,
          yes_label: "Good",
          no_label: "Plan them there",
        },
        {
          kind: "trips.waits",
          beside: { kind: "trip_waits", trip_id: "lisbon", items: [waits("Drawer"), waits("Run")] },
        },
      ),
    ]);
    renderAt("/inbox");
    fireEvent.click(await screen.findByRole("checkbox", { name: /^Run/ }));
    tap(/^Good/);
    await waitFor(() => {
      expect(state.posted.map(({ body }) => body.answer)).toEqual([
        { template: "confirm", confirmed: true, left_out: ["Run"] },
      ]);
    });
  });
});
