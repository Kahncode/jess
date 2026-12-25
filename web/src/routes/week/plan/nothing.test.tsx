// A week with nothing planned, on a phone: the day stays in sight, with Plan my week above it.

import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { planRun, planView, runningRun } from "@/test/fake-plan";
import { FakeEventSource, fakeEventSource, serve } from "@/test/fakes";
import { block, calendar, event } from "@/test/week";

const at = (day: number, hour: number) => new Date(2026, 11, day, hour).toISOString();
// Wednesday 16/12/26, noon where the tests run
const NOW = new Date(2026, 11, 16, 12);

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  vi.spyOn(navigator, "language", "get").mockReturnValue("en-GB");
  fakeEventSource();
  vi.stubGlobal("matchMedia", () => ({
    matches: true,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/** A week with an appointment today and one tomorrow, no block, and tasks that wait. */
function unplanned(calendars = [calendar("Work")]) {
  const held = {
    blocks: [] as Schemas["BlockView"][],
    plan: planView({ to_plan: 14 }),
  };
  const events = [
    event("Dentist", at(16, 14), at(16, 15)),
    event("Kickoff", at(17, 9), at(17, 10)),
  ];
  serve({
    "GET /api/calendar/events": () => Response.json({ events, blocks: held.blocks, calendars }),
    "GET /api/plan": () => Response.json(held.plan),
    "POST /api/plan/replan": () => {
      held.plan = { ...held.plan, running: runningRun() };
      return Response.json(held.plan.running, { status: 202 });
    },
  });
  return held;
}

const tell = (tables: string[]) => {
  act(() => {
    FakeEventSource.latest().emit("changed", { tables });
  });
};
const planIt = () => screen.findByRole("button", { name: "Plan my week" });
const appointment = (name: RegExp) => screen.findByRole("button", { name });

it("shows each day's appointments under Plan my week, until a plan is made", async () => {
  const held = unplanned();
  renderAt("/week");

  const dentist = await appointment(/^Dentist/);
  const above = (await planIt()).compareDocumentPosition(dentist);
  expect(above & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(screen.getByText(/^14 tasks/)).toBeInTheDocument();
  // What you open is over the day, which still offers it once
  fireEvent.click(dentist);
  await screen.findByRole("heading", { name: "Dentist" });
  expect(await planIt()).toBeEnabled();
  expect(screen.queryByRole("button", { name: "Replan" })).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Day after" }));
  expect(await appointment(/^Kickoff/)).toBeInTheDocument();
  fireEvent.click(await planIt());
  expect(await screen.findByRole("button", { name: "Planning…" })).toBeDisabled();
  expect(await appointment(/^Kickoff/)).toBeInTheDocument();

  held.blocks = [block("Slides", at(17, 14), at(17, 15))];
  held.plan = planView({ last: planRun() });
  tell(["plan_runs", "blocks"]);
  await screen.findByRole("heading", { name: "Your week is planned" });
  fireEvent.click(screen.getByRole("button", { name: "This week" }));
  expect(await screen.findByRole("button", { name: "Replan" })).toBeEnabled();
  expect(screen.queryByText("Nothing is planned yet")).toBeNull();
});

it("keeps Plan my week off while a calendar can't be read, and says why", async () => {
  unplanned([calendar("Work", { problem: "unreachable" })]);
  renderAt("/week");

  const plan = await planIt();
  await waitFor(() => {
    expect(plan).toBeDisabled();
  });
  expect(plan).toHaveAccessibleDescription(/can't read your Work calendar/);
  expect(await appointment(/^Dentist/)).toBeInTheDocument();
});

it("says above the day why planning went wrong, once", async () => {
  const held = unplanned();
  renderAt("/week");
  fireEvent.click(await planIt());
  await screen.findByRole("button", { name: "Planning…" });

  const refusal = { why: "failed" as const, unread: [], left: [], detail: "" };
  const refused = planRun({ status: "refused", result: null, change_set_id: null, refusal });
  held.plan = planView({ last: refused, to_plan: 14 });
  tell(["plan_runs"]);
  expect(await screen.findByRole("alert")).toHaveTextContent("Something went wrong");
  expect(screen.getAllByText(/^Something went wrong/)).toHaveLength(1);
  expect(await planIt()).toBeEnabled();
});
