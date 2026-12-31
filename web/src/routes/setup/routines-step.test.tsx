import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { pushBrowser } from "@/test/fake-browser";
import { fakeOnboarding } from "@/test/fake-onboarding";
import { automationOf, own, review } from "@/test/fake-routines";
import { fakeEventSource } from "@/test/fakes";

beforeEach(() => {
  fakeEventSource();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const press = (name: string) => {
  fireEvent.click(screen.getByRole("button", { name }));
};

it("shows the routines this release has, with their times, and keeps them", async () => {
  const mine = review({
    id: "mine",
    shipped: null,
    name: "Money",
    parts: [own("a", "Spending", "Look")],
  });
  const jess = fakeOnboarding({
    settings: { shortcuts: {}, region_override: "GB" },
    routines: [review(), mine],
    automations: [automationOf(review())],
  });
  const { router } = renderAt("/setup/routines");

  expect(await screen.findByRole("heading", { name: "A moment together" })).toBeInTheDocument();
  expect(screen.getByText("10 of 13")).toBeInTheDocument();
  expect(screen.queryByText("Money")).toBeNull();
  expect(await screen.findByRole("switch", { name: "Weekly review" })).toBeChecked();
  press("Weekly review: Fri 16:00");
  expect(screen.getByRole("button", { name: "Follows my hours" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  press("Keep these");
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/setup/trust");
  });
  expect(jess.writes).toEqual([["POST /api/routines/keep-shipped", { off: [] }]]);
});

it("shows those that never were on as on, and keeps them but for the ones turned off", async () => {
  const brief = review({ id: "brief", name: "Morning brief", shipped: "brief", is_on: false });
  const wrap = review({ id: "wrap", name: "Evening wrap", shipped: "wrap", is_on: false });
  const jess = fakeOnboarding({
    routines: [brief, wrap],
    automations: [automationOf(brief), automationOf(wrap)],
  });
  renderAt("/setup/routines");

  expect(await screen.findByRole("switch", { name: "Morning brief" })).toBeChecked();
  fireEvent.click(screen.getByRole("switch", { name: "Evening wrap" }));
  expect(screen.getByRole("switch", { name: "Evening wrap" })).not.toBeChecked();
  press("Keep these");
  await waitFor(() => {
    expect(jess.writes).toEqual([["POST /api/routines/keep-shipped", { off: ["wrap"] }]]);
  });
});

it("asks the browser for this device's notifications from the button alone", async () => {
  const { asked } = pushBrowser("default");
  const jess = fakeOnboarding({ routines: [review()], automations: [automationOf(review())] });
  renderAt("/setup/routines");

  const allow = await screen.findByRole("button", { name: "Allow notifications" });
  expect(asked).not.toHaveBeenCalled();
  fireEvent.click(allow);
  await screen.findByText("Notifications are on here.");
  expect(screen.queryByRole("button", { name: "Allow notifications" })).toBeNull();
  expect([asked.mock.calls.length, jess.writes]).toEqual([1, [["PUT /api/push/device", null]]]);
});

it("says how to allow them once the browser refused, and the step still goes on", async () => {
  pushBrowser("default", "denied");
  const jess = fakeOnboarding({ routines: [review()], automations: [automationOf(review())] });
  const { router } = renderAt("/setup/routines");

  fireEvent.click(await screen.findByRole("button", { name: "Allow notifications" }));
  await screen.findByText(/This browser blocks them/);
  press("Keep these");
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/setup/trust");
  });
  expect(jess.writes).toEqual([["POST /api/routines/keep-shipped", { off: [] }]]);
});
