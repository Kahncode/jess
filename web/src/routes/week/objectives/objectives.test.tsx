import { onlineManager } from "@tanstack/react-query";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { FakeObjectives } from "@/test/fake-objectives";
import { type Answer, fakeEventSource, serve } from "@/test/fakes";
import { FakeItems, item } from "@/test/items";

const at = (day: number, hour: number) => new Date(2026, 11, day, hour).toISOString();
// Tuesday 15/12/26, noon where the tests run
const NOW = new Date(2026, 11, 15, 12);
const THIS = "2026-12-14";
const NEXT = "2026-12-21";

function jess(more: Record<string, Answer> = {}) {
  const items = new FakeItems([
    item("quote", { title: "Contoso quote", preset: "project" }),
    item("numbers", { title: "Check the numbers", parent_id: "quote", due: "2026-12-21" }),
    item("passport", { title: "Renew the passport", due: "2027-02-28" }),
    item("bank", { title: "Call the bank", estimate_min: 20 }),
    item("invoice", { title: "Send the invoice", status: "done", done_at: at(14, 9) }),
    item("taxes", { title: "List what changed for the taxes" }),
  ]);
  const weeks = new FakeObjectives(items);
  weeks.chosen.set(THIS, ["invoice", "bank", "numbers", "passport"]);
  weeks.planned.set("bank", [
    { item_id: "bank", starts_at: at(15, 14), ends_at: at(15, 15), on_date: null },
  ]);
  const calendar = () => Response.json({ events: [], blocks: [], calendars: [] });
  const fetch = serve(
    items.routes({ ...weeks.routes(), "GET /api/calendar/events": calendar, ...more }),
  );
  return { items, weeks, fetch };
}

function onPhone() {
  vi.stubGlobal("matchMedia", () => ({
    matches: true,
    addEventListener: () => undefined,
    removeEventListener: () => undefined,
  }));
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  vi.spyOn(navigator, "language", "get").mockReturnValue("en-GB");
  fakeEventSource();
});

afterEach(() => {
  onlineManager.setOnline(true);
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const group = (name: string) => screen.findByRole("list", { name });
const names = (list: HTMLElement) =>
  within(list)
    .getAllByRole("listitem")
    .map((row) => row.querySelector(".name")?.textContent);
const press = (key: string) => {
  fireEvent.keyDown(document.activeElement ?? document.body, { key });
};
const details = () => screen.getByRole("region", { name: "Details" });

it("shows the week's objectives by what is planned and done, moved and ticked by key", async () => {
  const { items } = jess();
  const { router } = renderAt("/week");
  await screen.findByRole("heading", { level: 1, name: "This week" });
  fireEvent.click(await screen.findByRole("button", { name: "Objectives 1 of 4" }));

  expect(names(await group("Not planned yet"))).toEqual([
    "Check the numbers",
    "Renew the passport",
  ]);
  const [bank] = within(await group("To do")).getAllByRole("listitem");
  expect(bank).toHaveTextContent(/Planned: Today 14:00.*Takes: 20 min/);
  expect(await group("Done")).toHaveTextContent(/Send the invoice.*Yesterday/);

  press("j");
  await within(details()).findByRole("heading", { name: "Renew the passport" });
  press("j");
  expect(await within(details()).findByRole("heading", { name: "Call the bank" })).toBeVisible();
  expect(router.state.location.search).toEqual({ tab: "objectives", open: "bank" });
  press("d");
  await screen.findByRole("button", { name: "Objectives 2 of 4" });
  expect(items.items.get("bank")?.status).toBe("done");
  // It stays where it was ticked
  expect(names(await group("To do"))).toEqual(["Call the bank"]);
  expect(screen.getByRole("button", { name: "Call the bank" })).toHaveFocus();
  press("Enter");
  await waitFor(() => {
    expect(router.state.location.pathname).toBe("/projects/bank");
  });
});

it("keeps some of what wasn't done last week, and not the others", async () => {
  const { weeks } = jess();
  weeks.chosen.clear();
  weeks.suggested.set("bank", 1).set("numbers", 3).set("passport", 1);
  renderAt("/week?tab=objectives");

  const card = await group("Not done last week");
  expect(card).toHaveTextContent(/Check the numbers.*Contoso quote, due Monday.*4th week/);
  const boxes = within(card).getAllByRole("button", { name: /^Keep/, pressed: true });
  expect(boxes).toHaveLength(3);
  fireEvent.click(within(card).getByRole("button", { name: "Keep Check the numbers" }));
  expect(weeks.chosen.size).toBe(0);
  fireEvent.click(screen.getByRole("button", { name: "Keep the ticked ones" }));

  await waitFor(() => {
    expect(screen.queryByRole("list", { name: "Not done last week" })).toBeNull();
  });
  expect(weeks.chosen.get(THIS)).toEqual(["bank", "passport"]);
  expect(weeks.suggested.size).toBe(0);
});

it("fills in next week's list: an open task that matches first, then a new one", async () => {
  const { items, weeks } = jess();
  // This week's may still be done: they aren't suggested for the next
  weeks.suggested.set("passport", 1);
  renderAt("/week?tab=objectives");
  fireEvent.click(await screen.findByRole("button", { name: "Week after" }));
  await screen.findByRole("heading", { level: 1, name: "Next week" });
  expect(await screen.findByRole("heading", { name: "No objectives yet" })).toBeInTheDocument();
  expect(screen.queryByText("Not done last week")).toBeNull();

  const field = screen.getByRole("combobox", { name: "Add an objective" });
  fireEvent.change(field, { target: { value: "taxes" } });
  await screen.findByRole("option", { name: /List what changed/ });
  expect(screen.getAllByRole("option").at(-1)).toHaveTextContent('New task: "taxes"');
  fireEvent.keyDown(field, { key: "ArrowDown" });
  expect(screen.getByRole("option", { selected: true })).toHaveTextContent("List what changed");
  fireEvent.submit(field);
  await group("For next week");
  expect(weeks.chosen.get(NEXT)).toEqual(["taxes"]);

  fireEvent.change(field, { target: { value: "Book the installer" } });
  fireEvent.submit(field);
  await waitFor(async () => {
    expect(names(await group("For next week"))).toEqual([
      "List what changed for the taxes",
      "Book the installer",
    ]);
  });
  expect(items.items.size).toBe(7);
  expect(field).toHaveValue("");
});

it("opens an objective in place of the list on a phone, takes a task under it, and leaves the week", async () => {
  onPhone();
  const { items, weeks } = jess();
  renderAt("/week?tab=objectives");
  fireEvent.click(await screen.findByRole("button", { name: "Renew the passport" }));
  const title = await screen.findByRole("heading", { name: "Renew the passport" });
  expect(title).toHaveFocus();
  expect(screen.queryByRole("list", { name: "Not planned yet" })).toBeNull();

  fireEvent.click(await screen.findByRole("button", { name: "Add a task" }));
  const field = screen.getByRole("textbox", { name: "Add a task" });
  fireEvent.change(field, { target: { value: "Take the photos" } });
  fireEvent.submit(field);
  expect(await screen.findByRole("button", { name: "Take the photos" })).toBeInTheDocument();
  expect([...items.items.values()].at(-1)?.parent_id).toBe("passport");

  fireEvent.click(screen.getByRole("button", { name: "Objectives" }));
  await waitFor(() => {
    expect(screen.getByRole("button", { name: "Renew the passport" })).toHaveFocus();
  });
  fireEvent.click(screen.getByRole("button", { name: "Renew the passport" }));
  fireEvent.click(await screen.findByRole("button", { name: "Not this week" }));
  expect(names(await group("Not planned yet"))).toEqual(["Check the numbers"]);
  expect(weeks.chosen.get(THIS)).not.toContain("passport");
  expect(items.items.get("passport")?.status).toBe("not_started");
});

it("says in a phone's list that ticking one didn't go through", async () => {
  onPhone();
  jess({ "POST /api/items/passport/complete": () => new Response(null, { status: 500 }) });
  renderAt("/week?tab=objectives");
  const box = await screen.findByRole("button", { name: "Done: Renew the passport" });
  fireEvent.click(box);
  expect(await screen.findByRole("alert")).toHaveTextContent("That didn't go through");
  await waitFor(() => {
    expect(box).toHaveAttribute("aria-pressed", "false");
  });
});

it("asks in the pane before finishing a task with open ones under it", async () => {
  const { items, weeks } = jess();
  items.make({ title: "Ask for the rates", parent_id: "numbers" });
  weeks.chosen.set(THIS, ["quote"]);
  const { router } = renderAt("/week?tab=objectives");
  fireEvent.click(await screen.findByRole("button", { name: "Done: Check the numbers" }));
  const question = await within(details()).findByRole("group", { name: "Finishing" });
  expect(question).toHaveTextContent("1 task is still open");
  expect(router.state.location.pathname).toBe("/week");
  fireEvent.click(within(question).getByRole("button", { name: "Drop them" }));
  await waitFor(() => {
    expect(items.items.get("numbers")?.status).toBe("done");
  });
});

it("says offline that the objectives can't be read", async () => {
  jess();
  const { router } = renderAt("/activity");
  await screen.findByRole("heading", { level: 1 });
  vi.spyOn(navigator, "onLine", "get").mockReturnValue(false);
  onlineManager.setOnline(false);
  await router.navigate({ to: "/week", search: { tab: "objectives" } });
  expect(await screen.findByText(/You're offline, so I can't read your objectives/)).toBeVisible();
  expect(screen.queryByText("No objectives yet")).toBeNull();
});

it("chooses a task for this week from its page, and takes it out again", async () => {
  const { weeks } = jess();
  renderAt("/projects/taxes");
  const choose = async (name: string) => {
    fireEvent.click(await screen.findByRole("button", { name: "More" }));
    fireEvent.click(await screen.findByRole("menuitem", { name }));
  };
  await choose("Do it this week");
  await waitFor(() => {
    expect(weeks.chosen.get(THIS)).toContain("taxes");
  });
  await screen.findByText(/is an objective for this week/);
  await choose("Not this week");
  await waitFor(() => {
    expect(weeks.chosen.get(THIS)).not.toContain("taxes");
  });
});
