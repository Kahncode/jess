import { screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { fakeEventSource, serve } from "@/test/fakes";
import { calendar, event } from "@/test/week";

const at = (day: number, hour: number) => new Date(2026, 11, day, hour).toISOString();

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: new Date(2026, 11, 16, 12) });
  fakeEventSource();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it("draws time off and a public holiday once, whatever accounts have them", async () => {
  const days = { starts_at: at(17, 0), ends_at: at(18, 0) };
  const copies = ["Away", "Away too", "Christmas", "Christmas too"];
  const off = (title: string, why: string, event_id: string) => ({
    ...{ id: null, space_id: "w", space: "Work", title, why, event_ids: [event_id] },
    ...days,
  });
  const day = {
    ...{ day: "2026-12-17", spare_minutes: null, windows: [] },
    off: [
      off("Away", "time_off", "Away"),
      off("Away", "time_off", "Away too"),
      off("Christmas", "holiday", "Christmas"),
      off("Christmas", "holiday", "Christmas too"),
    ],
  };
  const events = [...copies, "Lunch"].map((id) => event(id, days.starts_at, days.ends_at));
  serve({
    "GET /api/calendar/events": () =>
      Response.json({ events, blocks: [], calendars: [calendar("Work")] }),
    "GET /api/plan/days": () => Response.json([day]),
  });
  renderAt("/week");

  expect(await screen.findByRole("button", { name: /^Time off, Away/ })).toBeInTheDocument();
  expect(
    await screen.findByRole("button", { name: /^Public holiday, Christmas/ }),
  ).toBeInTheDocument();
  expect(await screen.findByRole("button", { name: /^Lunch/ })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /^(Away|Christmas)/ })).toBeNull();
});
