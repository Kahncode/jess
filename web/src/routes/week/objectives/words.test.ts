import { expect, it } from "vitest";

import type { Schemas } from "@/api/client";
import { Formatter } from "@/lib/format";
import { item } from "@/test/items";
import { ordinal } from "@/routes/projects/words";
import type { Objective } from "./data";
import { isPressing, takesOf, whenOf } from "./words";

const NOW = new Date("2026-12-15T12:00:00Z");
const format = new Formatter("en-GB", "UTC");

const objective = (
  more: Parameters<typeof item>[1],
  planned: Schemas["PlannedTime"][] = [],
): Objective => ({
  item: item("a", more),
  parent: null,
  weeks_chosen: 1,
  state: planned.length ? "to_do" : "not_planned",
  planned,
});

const block = (day: number, hour: number) => {
  const time = (h: number) => `2026-12-${String(day)}T${String(h).padStart(2, "0")}:00:00Z`;
  return { item_id: "a", starts_at: time(hour), ends_at: time(hour + 1), on_date: null };
};

it.each([
  ["nothing", [], "Not planned yet"],
  [
    "what comes next, not what passed",
    [block(14, 9), block(16, 9), block(17, 9)],
    "Tomorrow 09:00",
  ],
  ["the last that passed, when none is left", [block(14, 9), block(15, 10)], "Today 10:00"],
  [
    "a day without a time",
    [{ item_id: "a", starts_at: null, ends_at: null, on_date: "2026-12-15" }],
    "Today",
  ],
])("says when an objective is planned: %s", (_, planned, words) => {
  expect(whenOf(format, objective({}, planned), NOW)).toBe(words);
});

it("marks a due date within days or passed, only while nothing is planned", () => {
  const pressing = (due: string | null, planned = [] as Schemas["PlannedTime"][]) =>
    isPressing(objective({ due }, planned), "2026-12-15");
  expect(["2026-12-14", "2026-12-21", "2026-12-22", null].map((due) => pressing(due))).toEqual([
    true,
    true,
    false,
    false,
  ]);
  expect(pressing("2026-12-21", [block(16, 9)])).toBe(false);
});

it("counts the length of the tasks under it, done of the whole", () => {
  const progress = (done: number, total: number) => ({
    done: 1,
    total: 2,
    open: 1,
    estimate_done_min: done,
    estimate_total_min: total,
    share_done: 0.5,
    done_last_7_days: 0,
    done_last_30_days: 0,
    grew_min: 0,
  });
  const takes = (more: Parameters<typeof item>[1]) => takesOf(item("a", more));
  expect(takes({ estimate_min: 90 })).toBe("1 h 30");
  expect(takes({ progress: progress(240, 480) })).toBe("4 h of 8 h");
  expect(takes({ progress: progress(0, 480) })).toBe("8 h");
  // No task has a length: its own
  expect(takes({ estimate_min: 90, progress: progress(0, 0) })).toBe("1 h 30");
});

it("numbers weeks", () => {
  expect([2, 3, 4, 11, 12, 13, 21, 22].map(ordinal).join(" ")).toBe(
    "2nd 3rd 4th 11th 12th 13th 21st 22nd",
  );
});
