// When a routine starts, on its page: what isn't saved is neither lost nor shown as saved.

import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { scheduleOf, typedOf } from "@/routes/routines/schedule";
import { renderAt } from "@/test/app";
import { own, review } from "@/test/fake-routines";
import { serveRoutinesPage } from "@/test/fake-routines-page";
import { fakeEventSource } from "@/test/fakes";

beforeEach(() => {
  fakeEventSource();
  localStorage.clear();
});
afterEach(() => {
  vi.unstubAllGlobals();
});

const button = (name: string | RegExp) => screen.getByRole("button", { name });
const press = (name: string | RegExp) => {
  fireEvent.click(button(name));
};
const money = review({
  id: "money",
  runs_as: "routines.rmoney",
  name: "Money",
  shipped: null,
  is_on: false,
  schedule: { kind: "at_time", at: "10:00", days: [5], monthly: false, quarterly: false },
  parts: [own("spent", "Spending", "Go through it with me")],
});

it("saves which hours it follows on a second press, once the first was refused", async () => {
  const fake = serveRoutinesPage({ routines: [money], refusals: ["bad_path"] });
  renderAt("/automations");
  fireEvent.click(await screen.findByRole("button", { name: "Follows my hours" }));
  press("When work ends");
  await screen.findByText(/^Your core facts can't be used/);
  expect(button("When work ends")).toHaveAttribute("aria-pressed", "false");

  press("When work ends");
  await waitFor(() => {
    expect(fake.routines[0]?.schedule).toEqual({ kind: "follows_hours", follows: "work_end" });
  });
});

it("keeps what starts it while a part is written, and asks before it is lost", async () => {
  serveRoutinesPage({ routines: [money, review()] });
  renderAt("/automations?open=routine:routines.rmoney");
  fireEvent.click(await screen.findByRole("button", { name: "When something happens" }));
  press("A meeting ends");
  fireEvent.change(screen.getByLabelText("Only with"), { target: { value: "Northwind" } });
  // It would take what is typed with it
  expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();

  press("In your words");
  expect(screen.queryByLabelText("Only with")).toBeNull();
  press("Leave it");
  expect(await screen.findByLabelText("Only with")).toHaveValue("Northwind");

  press(/^Weekly review/);
  const asked = await screen.findByRole("dialog", { name: "Leave without saving?" });
  fireEvent.click(within(asked).getByRole("button", { name: "Stay here" }));
  expect(screen.getByLabelText("Only with")).toHaveValue("Northwind");
});

it.each([
  ["day:2", [2], {}],
  ["first:2", [2], { monthly: true }],
  ["first", [1, 2], { monthly: true }],
  ["quarter:2", [2], { quarterly: true }],
  ["quarter", [1, 2], { quarterly: true }],
])("keeps a time of its own as it is, on %s", (every, days, rhythm) => {
  const at = { kind: "at_time" as const, at: "10:00", days, monthly: false, quarterly: false };
  const schedule = { ...at, ...rhythm };
  expect(typedOf(schedule).every).toBe(every);
  expect(scheduleOf(typedOf(schedule))).toEqual(schedule);
});
