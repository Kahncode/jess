import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { fakeEventSource } from "@/test/fakes";
import { fakeOnboarding } from "@/test/fake-onboarding";
import { leftOut, planResult, planRun } from "@/test/fake-plan";

// Wednesday 16/12/26, noon where the tests run
const NOW = new Date(2026, 11, 16, 12);

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  fakeEventSource();
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

const press = (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
};

/** A block on a day of December 2026, at an hour of this device. */
function block(title: string, day: number, hour: number): Schemas["PlannedBlock"] {
  const at = (minute: number) => new Date(2026, 11, day, hour, minute).toISOString();
  return {
    block_id: title,
    item_id: title,
    title,
    now: { starts_at: at(0), ends_at: at(45) },
    was: null,
    why: "due",
    late: false,
  };
}

const shown = (id: string, result: Partial<Schemas["PlanResult"]>) =>
  planRun({ id, kind: "preview", change_set_id: null, result: planResult(result) });

const PUT_IT = "Put it in my calendar";

it("shows the plan by day with what waits, and writes it on your yes", async () => {
  const left = [leftOut("a"), leftOut("b", { why: "no_length", minutes: null })];
  const added = [block("Review the page", 17, 11), block("Call the bank", 16, 14)];
  const jess = fakeOnboarding({
    runs: [shown("one", { added, did_not_fit: left }), planRun({ id: "two" })],
  });
  const { router } = renderAt("/setup/first-plan");

  const today = await screen.findByRole("list", { name: "Today" });
  expect(within(today).getByRole("listitem")).toHaveTextContent(/Call the bank.*due soon.*45 min/);
  const tomorrow = screen.getByRole("list", { name: "Tomorrow" });
  expect(within(tomorrow).getByText(/Review the page/)).toBeInTheDocument();
  expect(
    screen.getByText(/2 more are waiting for a time: 1 didn't fit and 1 has no length/),
  ).toHaveTextContent("Nothing is in your calendar yet.");
  expect(jess.writes).toEqual([["POST /api/plan/first", null]]);

  press(PUT_IT);
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/setup/backups");
  });
  expect(jess.writes.at(-1)).toEqual(["POST /api/plan/first/one/keep", null]);
  expect(screen.getByRole("button", { name: /^Undo/ })).toBeInTheDocument();

  // Found again, it is done, and nothing is planned a second time
  press("Back");
  expect(await screen.findByText(/It is in your calendar/)).toBeInTheDocument();
  expect(jess.writes).toHaveLength(2);
});

it("shows the new plan when something changed since, and keeps that one", async () => {
  const jess = fakeOnboarding({
    runs: [
      shown("one", { added: [block("Outline", 16, 14)] }),
      shown("two", { added: [block("Quote", 17, 9)] }),
      planRun({ id: "three" }),
    ],
  });
  const { router } = renderAt("/setup/first-plan");
  await screen.findByText(/Outline/);

  press(PUT_IT);
  expect(await screen.findByText(/Something changed since/)).toBeInTheDocument();
  expect(screen.getByText(/Quote/)).toBeInTheDocument();
  expect(screen.queryByText(/Outline/)).not.toBeInTheDocument();

  press(PUT_IT);
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/setup/backups");
  });
  expect(jess.writes.at(-1)).toEqual(["POST /api/plan/first/two/keep", null]);
});

it("goes on when nothing has a time, or when it couldn't plan", async () => {
  const unread = { why: "calendar_unread" as const, unread: [], left: [], detail: "" };
  const jess = fakeOnboarding({
    runs: [
      planRun({ id: "one", kind: "preview", status: "refused", result: null, refusal: unread }),
      shown("two", { did_not_fit: [leftOut("a", { why: "no_length", minutes: null })] }),
    ],
  });
  const { router } = renderAt("/setup/first-plan");

  expect(await screen.findByText(/I can't read a calendar/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Not yet" })).toBeInTheDocument();
  press("Try again");

  expect(await screen.findByText(/Nothing has a time yet/)).toBeInTheDocument();
  press("Continue");
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/setup/backups");
  });
  expect(jess.writes.at(-1)).toEqual(["POST /api/onboarding/skip", { key: "first-plan" }]);
});
