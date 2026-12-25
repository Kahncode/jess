// The week planned on the calendar: moving a block three ways, a move that is refused, and a replan of another device.

import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { Schemas } from "@/api/client";
import { renderAt } from "@/test/app";
import { planResult, planRun, planView, runningRun } from "@/test/fake-plan";
import { type Answer, FakeEventSource, fakeEventSource, serve, type Sent } from "@/test/fakes";
import { FakeItems, item } from "@/test/items";
import { block, calendar } from "@/test/week";

const at = (day: number, hour: number, minute = 0) =>
  new Date(2026, 11, day, hour, minute).toISOString();
// Wednesday 16/12/26, noon where the tests run
const NOW = new Date(2026, 11, 16, 12);
const DAY_PX = 100;

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"], now: NOW });
  vi.spyOn(navigator, "language", "get").mockReturnValue("en-GB");
  fakeEventSource();
  // jsdom has no layout: the days' columns are side by side…
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    const day = [...document.querySelectorAll(".p-col")].indexOf(this);
    return day === -1 ? new DOMRect() : new DOMRect(day * DAY_PX, 0, DAY_PX, 540);
  });
  // …nor holding a pointer
  HTMLElement.prototype.setPointerCapture = () => undefined;
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

/** A week with Slides on Thursday at 09:00 and Quote after it. `held` changes as Jess's data would. */
async function openWeek(move: Answer = () => new Response(null, { status: 500 })) {
  const blocks = [block("Slides", at(17, 9), at(17, 10)), block("Quote", at(17, 11), at(17, 12))];
  const held = { blocks, plan: planView({ last: planRun({ id: "run-0" }) }) };
  const items = new FakeItems(blocks.map((b) => item(b.item_id, { title: b.title })));
  const moves: unknown[] = [];
  serve(
    items.routes({
      "GET /api/calendar/events": () =>
        Response.json({ events: [], blocks: held.blocks, calendars: [calendar("Work")] }),
      "GET /api/plan": () => Response.json(held.plan),
      "POST /api/blocks/Slides/move": (url: URL, sent: Sent) => {
        moves.push(sent.body);
        return move(url, sent);
      },
    }),
  );
  renderAt("/week?open=Quote");
  await screen.findByRole("button", { name: /^Slides, Thursday/ });
  return { held, moves };
}

const slides = () => screen.getByRole("button", { name: /^Slides, / });
const tell = (table: string) => {
  act(() => {
    FakeEventSource.latest().emit("changed", { tables: [table] });
  });
};

// Thursday 09:00 to Friday 10:30: a day across, an hour and a half down
const START = { clientX: 3 * DAY_PX + 20, clientY: 60 };
const downBy = (box: HTMLElement) =>
  1.5 *
  Number.parseFloat(box.closest<HTMLElement>(".p-col")?.style.getPropertyValue("--hour") ?? "");

async function drag(pointerType: "mouse" | "touch") {
  const box = slides();
  const pointer = { pointerId: 1, pointerType, button: 0 };
  const END = { clientX: START.clientX + DAY_PX, clientY: START.clientY + downBy(box) };
  fireEvent.pointerDown(box, { ...pointer, ...START });
  // A finger holds it first
  if (pointerType === "touch")
    await waitFor(
      () => {
        expect(box).toHaveAttribute("data-moving");
      },
      { timeout: 3000 },
    );
  fireEvent.pointerMove(box, { ...pointer, ...END });
  fireEvent.pointerUp(box, { ...pointer, ...END });
  fireEvent.click(box);
}

async function arrows() {
  slides().focus();
  for (const key of ["ArrowRight", ...Array<string>(6).fill("ArrowDown")])
    fireEvent.keyDown(slides(), { key });
  fireEvent.blur(slides());
  await waitFor(() => {
    expect(slides()).not.toHaveAttribute("data-moving");
  });
}

async function typed() {
  fireEvent.click(slides());
  await screen.findByRole("heading", { name: "Slides" });
  fireEvent.click(screen.getByRole("button", { name: "Another time" }));
  fireEvent.change(screen.getByLabelText("Day"), { target: { value: "2026-12-18" } });
  fireEvent.change(screen.getByLabelText("Time"), { target: { value: "10:30" } });
  fireEvent.click(screen.getByRole("button", { name: "Move it" }));
}

it.each([
  ["dragged by the mouse", () => drag("mouse")],
  ["pressed and dragged by a finger", () => drag("touch")],
  ["moved by the arrows", arrows],
  ["given another time", typed],
])("a block %s goes to the same time, at once, and nothing else moves", async (_, gesture) => {
  let answer: (response: Response) => void = () => undefined;
  const { held, moves } = await openWeek(
    () =>
      new Promise((resolve) => {
        answer = resolve;
      }),
  );

  await gesture();

  // Before Jess has answered
  await waitFor(() => {
    expect(slides()).toHaveAccessibleName(/^Slides, Friday.* 10:30 to 11:30/);
  });
  await waitFor(() => {
    expect(moves).toEqual([{ starts_at: at(18, 10, 30), ends_at: at(18, 11, 30) }]);
  });
  held.blocks = held.blocks.map((b) =>
    b.id === "Slides"
      ? { ...b, starts_at: at(18, 10, 30), ends_at: at(18, 11, 30), pinned: true }
      : b,
  );
  act(() => {
    answer(Response.json({ change_set_id: "moved", summary: "", value: held.blocks[0] }));
  });
  expect(await screen.findByText(/^Moved "Slides" to Friday/)).toBeInTheDocument();
  expect(slides()).toHaveAccessibleName(/^Slides, Friday.* 10:30 to 11:30.*you put it there/);
  expect(screen.getByRole("button", { name: /^Quote, / })).toHaveAccessibleName(
    /^Quote, Thursday.* 11:00 to 12:00/,
  );
  expect(moves).toHaveLength(1);
});

it("a finger that moves before it has held a block scrolls, and Escape gives up a move", async () => {
  const { moves } = await openWeek();
  const finger = { pointerId: 1, pointerType: "touch", button: 0 };
  fireEvent.pointerDown(slides(), { ...finger, ...START });
  fireEvent.pointerMove(slides(), { ...finger, clientX: START.clientX, clientY: 200 });
  fireEvent.pointerUp(slides(), { ...finger, clientX: START.clientX, clientY: 200 });

  slides().focus();
  fireEvent.keyDown(slides(), { key: "ArrowDown" });
  expect(slides()).toHaveAttribute("data-moving");
  fireEvent.keyDown(slides(), { key: "Escape" });
  expect(slides()).not.toHaveAttribute("data-moving");
  fireEvent.blur(slides());

  expect(moves).toEqual([]);
  expect(slides()).toHaveAccessibleName(/^Slides, Thursday.* 09:00 to 10:00/);
});

it("a move Google refuses puts the block back and says why", async () => {
  await openWeek(() =>
    Response.json(
      { error: "calendar_write_failed", reason: "changed", problem: null },
      { status: 409 },
    ),
  );
  await drag("mouse");
  expect(
    await screen.findByText(/It was changed in Google meanwhile\. It's back on Thursday/),
  ).toBeInTheDocument();
  expect(slides()).toHaveAccessibleName(/^Slides, Thursday.* 09:00 to 10:00/);
});

it("a replan started on another device shows here, and never blocks the week", async () => {
  const { held } = await openWeek();
  const { block_id, item_id, title } = {
    block_id: "Slides",
    item_id: "item-Slides",
    title: "Slides",
  };
  held.plan = planView({ running: runningRun() });
  tell("plan_runs");
  expect(await screen.findByRole("button", { name: "Planning…" })).toBeDisabled();
  fireEvent.click(slides());
  const pane = screen.getByRole("region", { name: "Details" });
  expect(await within(pane).findByRole("heading", { name: "Slides" })).toBeInTheDocument();

  const now = { starts_at: at(18, 14), ends_at: at(18, 15) };
  const was = { starts_at: at(17, 9), ends_at: at(17, 10) };
  const moved: Schemas["PlanResult"]["moved"] = [
    { block_id, item_id, title, why: "priority", late: false, was, now },
  ];
  held.blocks = [block("Slides", now.starts_at, now.ends_at)];
  held.plan = planView({ last: planRun({ result: planResult({ moved }) }) });
  tell("plan_runs");
  tell("blocks");
  // What you had open stays open
  expect(await screen.findByText("Your week is planned")).toBeInTheDocument();
  await waitFor(() => {
    expect(slides()).toHaveAccessibleName(/^Slides, Friday.* 14:00 to 15:00/);
  });
  expect(within(pane).getByRole("heading", { name: "Slides" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Replan" })).toBeEnabled();
});
