import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { pushBrowser } from "@/test/fake-browser";
import { fakeOnboarding } from "@/test/fake-onboarding";
import { automationOf, own, review } from "@/test/fake-rituals";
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

it("shows the rituals this release has, with their times, and keeps them", async () => {
  const mine = review({
    id: "mine",
    shipped: null,
    name: "Money",
    parts: [own("a", "Spending", "Look")],
  });
  const jess = fakeOnboarding({
    settings: { shortcuts: {}, region_override: "GB" },
    rituals: [review(), mine],
    automations: [automationOf(review())],
  });
  const { router } = renderAt("/setup/routines");

  expect(await screen.findByRole("heading", { name: "A moment together" })).toBeInTheDocument();
  expect(screen.getByText("10 of 12")).toBeInTheDocument();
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
  expect(jess.writes).toEqual([["POST /api/onboarding/confirm", { key: "routines", without: [] }]]);
});

it("turns on one that never ran once you keep the card, unless you turned it off there", async () => {
  const [on, off] = ["Weekly review", "Morning brief"].map((name) =>
    review({ id: name, name, is_on: false, routine: `rituals.${name}` }),
  );
  if (!on || !off) return;
  const jess = fakeOnboarding({
    rituals: [on, off],
    automations: [on, off].map((each) => automationOf(each)),
  });
  const { router } = renderAt("/setup/routines");

  const brief = await screen.findByRole("switch", { name: "Morning brief" });
  expect(brief).toBeChecked();
  fireEvent.click(brief);
  expect(brief).not.toBeChecked();
  expect(jess.writes).toEqual([]);
  press("Keep these");
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/setup/trust");
  });
  expect(jess.writes).toEqual([
    ["POST /api/onboarding/confirm", { key: "routines", without: ["Morning brief"] }],
  ]);
});

it("asks the browser for this device's notifications from the button alone", async () => {
  const { asked } = pushBrowser("default");
  const jess = fakeOnboarding({ rituals: [review()], automations: [automationOf(review())] });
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
  const jess = fakeOnboarding({ rituals: [review()], automations: [automationOf(review())] });
  const { router } = renderAt("/setup/routines");

  fireEvent.click(await screen.findByRole("button", { name: "Allow notifications" }));
  await screen.findByText(/This browser blocks them/);
  press("Keep these");
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/setup/trust");
  });
  expect(jess.writes).toEqual([["POST /api/onboarding/confirm", { key: "routines", without: [] }]]);
});
