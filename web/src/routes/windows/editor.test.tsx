import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { renderAt } from "@/test/app";
import { type FakeSchedule, fakeSchedule, scheduleAnswers, window } from "@/test/fake-schedule";
import { fakeSettings } from "@/test/fake-settings";
import { fakeEventSource } from "@/test/fakes";

const HOUR_PX = 26;

beforeEach(() => {
  fakeEventSource();
  // jsdom has no layout: a window is where its style puts it
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    const top = Number.parseFloat(this.style.top) || 0;
    return new DOMRect(0, top, 100, Number.parseFloat(this.style.height) || 0);
  });
  // …nor holding a pointer
  HTMLElement.prototype.setPointerCapture = () => undefined;
});

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const settings = { shortcuts: {}, keys_shown: true, region_override: "GB" };

async function open(held: Partial<FakeSchedule> = {}, phone = false) {
  if (phone)
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: query.includes("760px"),
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }));
  const jess = fakeSchedule(held);
  fakeSettings({ settings }, undefined, scheduleAnswers(jess));
  renderAt("/settings/schedule-rules");
  await screen.findByRole("button", { name: "Work, Monday, 09:00 to 18:00" });
  return jess;
}

const block = (name: string) => screen.getByRole("button", { name });
const monday = (jess: FakeSchedule) =>
  jess.windows[0]?.hours.weekly.filter((each) => each.day === 0);

function drag(pointerType: string, name: string, at: number, by: number) {
  const box = block(name);
  const pointer = { pointerId: 1, pointerType, button: 0 };
  fireEvent.pointerDown(box, { ...pointer, clientY: at });
  fireEvent.pointerMove(box, { ...pointer, clientY: at + by / 2 });
  fireEvent.pointerMove(box, { ...pointer, clientY: at + by });
  fireEvent.pointerUp(box, { ...pointer, clientY: at + by });
  fireEvent.click(box);
}

function keys(name: string, key: string, times: number, shiftKey = false) {
  const box = block(name);
  for (let i = 0; i < times; i++) fireEvent.keyDown(box, { key, shiftKey });
  fireEvent.blur(box);
}

// Work on Monday, 09:00 to 18:00: from 26 px to 260 px on a week that starts at 08:00
const BODY = 100;
const EDGE = 255;
const WAYS: [string, boolean, (name: string, what: "move" | "end", hours: number) => void][] = [
  [
    "the mouse",
    false,
    (name, what, h) => {
      drag("mouse", name, what === "move" ? BODY : EDGE, h * HOUR_PX);
    },
  ],
  [
    "a finger, on a phone",
    true,
    (name, what, h) => {
      drag("touch", name, what === "move" ? BODY : EDGE, h * HOUR_PX);
    },
  ],
  [
    "the keyboard",
    false,
    (name, what, h) => {
      keys(name, h < 0 ? "ArrowUp" : "ArrowDown", Math.abs(h) * 2, what === "end");
    },
  ],
];

it.each(WAYS)("draws the same week with %s", async (_, phone, change) => {
  const jess = await open({}, phone);

  change("Work, Monday, 09:00 to 18:00", "end", -1.5);
  await screen.findByRole("button", { name: "Work, Monday, 09:00 to 16:30" });
  expect(await screen.findByRole("button", { name: /Undo/ })).toBeInTheDocument();
  // Down to the end of the hours shown, however far it goes
  change("Work, Monday, 09:00 to 16:30", "end", 0.5);
  change("Work, Monday, 09:00 to 17:00", "move", 20);
  await screen.findByRole("button", { name: "Work, Monday, 14:00 to 22:00" });

  await waitFor(() => {
    // One change each, and the other days as they were
    expect(jess.writes.map(([key]) => key)).toEqual(Array(3).fill("PUT /api/windows/work"));
  });
  expect(monday(jess)).toEqual([{ day: 0, starts: "14:00", ends: "22:00" }]);
  expect(jess.windows[0]?.hours.weekly).toHaveLength(5);
});

it("saves the keys pressed one after the other as one change, once they stop", async () => {
  const jess = await open();
  vi.useFakeTimers({ shouldAdvanceTime: true });
  const box = block("Work, Monday, 09:00 to 18:00");
  fireEvent.keyDown(box, { key: "ArrowDown" });
  fireEvent.keyDown(box, { key: "ArrowDown" });
  expect(jess.writes).toEqual([]);
  await act(() => vi.advanceTimersByTimeAsync(1000));

  expect(jess.writes).toHaveLength(1);
  expect(monday(jess)).toEqual([{ day: 0, starts: "10:00", ends: "19:00" }]);
});

it("opens a window to type its name and times, copy them to a day, and take a date apart", async () => {
  vi.setSystemTime(new Date("2026-12-24T10:00:00Z"));
  const jess = await open();
  fireEvent.click(block("Work, Monday, 09:00 to 18:00"));
  const card = within(await screen.findByRole("region", { name: "Work, Monday" }));

  fireEvent.change(card.getByLabelText("To"), { target: { value: "08:00" } });
  fireEvent.blur(card.getByLabelText("To"));
  expect(card.getByRole("alert")).toHaveTextContent("It ends before it starts");
  fireEvent.change(card.getByLabelText("To"), { target: { value: "17:15" } });
  fireEvent.blur(card.getByLabelText("To"));
  await screen.findByRole("button", { name: "Work, Monday, 09:00 to 17:15" });
  fireEvent.click(card.getByRole("button", { name: "Saturday" }));
  await screen.findByRole("button", { name: "Work, Saturday, 09:00 to 17:15" });

  fireEvent.change(card.getByLabelText("Date"), { target: { value: "2026-12-31" } });
  fireEvent.click(card.getByRole("button", { name: "Add an exception" }));
  expect(await card.findByRole("button", { name: /^Remove the exception/ })).toBeInTheDocument();
  fireEvent.change(card.getByLabelText("Name"), { target: { value: "Office" } });
  fireEvent.blur(card.getByLabelText("Name"));

  await screen.findByRole("region", { name: "Office, Monday" });
  await waitFor(() => {
    expect(jess.writes).toHaveLength(4);
  });
  expect(jess.windows[0]).toMatchObject({
    name: "Office",
    hours: { dates: [{ on: "2026-12-31", ranges: [] }] },
  });
  expect(jess.windows[0]?.hours.weekly.at(-1)).toEqual({ day: 5, starts: "09:00", ends: "17:15" });
});

it("keeps the focus where it went when a time or the name is saved, and shows a later move", async () => {
  await open();
  fireEvent.click(block("Work, Monday, 09:00 to 18:00"));
  const card = within(await screen.findByRole("region", { name: "Work, Monday" }));
  const to = card.getByLabelText("To");

  act(() => {
    card.getByLabelText("From").focus();
  });
  fireEvent.change(card.getByLabelText("From"), { target: { value: "10:00" } });
  act(() => {
    to.focus();
  });
  await screen.findByRole("button", { name: "Work, Monday, 10:00 to 18:00" });
  expect(to).toHaveFocus();

  fireEvent.change(to, { target: { value: "17:00" } });
  fireEvent.keyDown(to, { key: "Enter" });
  await screen.findByRole("button", { name: "Work, Monday, 10:00 to 17:00" });
  expect(to).toHaveFocus();

  keys("Work, Monday, 10:00 to 17:00", "ArrowDown", 2);
  await waitFor(() => {
    expect(to).toHaveValue("18:00");
  });
  expect(card.getByLabelText("From")).toHaveValue("11:00");

  const name = card.getByLabelText("Name");
  act(() => {
    name.focus();
  });
  fireEvent.change(name, { target: { value: "Office" } });
  const form = name.closest("form");
  if (form) fireEvent.submit(form);
  await screen.findByRole("region", { name: "Office, Monday" });
  expect(name).toHaveFocus();
});

it("adds a window, and says why one can't be removed", async () => {
  const jess = await open();
  fireEvent.click(screen.getByRole("button", { name: "Add a window" }));
  const form = within(screen.getByRole("form", { name: "A new window" }));
  fireEvent.change(form.getByLabelText("Name"), { target: { value: "Mornings" } });
  fireEvent.change(form.getByLabelText("From"), { target: { value: "06:00" } });
  fireEvent.change(form.getByLabelText("To"), { target: { value: "08:00" } });
  fireEvent.click(form.getByRole("button", { name: "Add it" }));

  // The week shows its hours, though they are before the usual ones
  await screen.findByRole("button", { name: "Mornings, Friday, 06:00 to 08:00" });
  const card = within(await screen.findByRole("region", { name: "Mornings, Monday" }));
  jess.refusal = "window_in_use";
  fireEvent.click(card.getByRole("button", { name: "Remove the window" }));

  expect(await screen.findByRole("alert")).toHaveTextContent("One of your rules uses this window");
  expect(await screen.findByRole("button", { name: /^Mornings, Monday/ })).toBeInTheDocument();
});

it("says which windows are for work, and keeps it through a move and a new name", async () => {
  const jess = await open();
  const before = jess.windows[0];
  fireEvent.click(block("Work, Monday, 09:00 to 18:00"));
  const card = within(await screen.findByRole("region", { name: "Work, Monday" }));
  fireEvent.click(card.getByRole("switch", { name: "This is work", checked: false }));
  expect(await card.findByRole("switch", { checked: true })).toBeInTheDocument();
  await waitFor(() => {
    expect(jess.windows[0]).toEqual({ ...before, work: true });
  });
  expect(await screen.findByRole("button", { name: /Undo/ })).toBeInTheDocument();

  keys("Work, Monday, 09:00 to 18:00", "ArrowDown", 2);
  await screen.findByRole("button", { name: "Work, Monday, 10:00 to 19:00" });
  fireEvent.change(card.getByLabelText("Name"), { target: { value: "Office" } });
  fireEvent.blur(card.getByLabelText("Name"));
  await waitFor(() => {
    expect(jess.windows[0]?.name).toBe("Office");
  });
  expect(jess.windows[0]?.work).toBe(true);
});

it.each([true, false])("adds a window that is for work only when you say so: %s", async (work) => {
  const jess = await open();
  fireEvent.click(screen.getByRole("button", { name: "Add a window" }));
  const form = within(screen.getByRole("form", { name: "A new window" }));
  fireEvent.change(form.getByLabelText("Name"), { target: { value: "Mornings" } });
  if (work) fireEvent.click(form.getByRole("switch", { name: "This is work" }));
  fireEvent.click(form.getByRole("button", { name: "Add it" }));
  await waitFor(() => {
    expect(jess.windows.at(-1)).toMatchObject({ name: "Mornings", work });
  });
});

it("removes one of its times with a key, and the window with its last", async () => {
  const jess = await open({
    windows: [
      window("work", "Work", [0], "09:00", "18:00"),
      window("late", "Late", [0, 1], "19:00", "21:00"),
    ],
  });
  fireEvent.keyDown(block("Late, Tuesday, 19:00 to 21:00"), { key: "Delete" });
  await waitFor(() => {
    expect(jess.windows[1]?.hours.weekly).toHaveLength(1);
  });
  fireEvent.keyDown(block("Late, Monday, 19:00 to 21:00"), { key: "Delete" });
  await waitFor(() => {
    expect(jess.windows.map(({ id }) => id)).toEqual(["work"]);
  });
});
