import { describe, expect, it } from "vitest";

import { Formatter } from "@/lib/format";
import { occurrence, series } from "@/test/fake-times";
import { addUnits, datesFrom, everyOf, lateBy, repeatLine, ruleFor, type Unit } from "./repeats";

// Thursday 17/12/26, noon
const NOW = new Date("2026-12-17T12:00:00");
const format = new Formatter("en-GB");

describe("the date math of a repeat", () => {
  it.each<[string, number, Unit, string]>([
    ["2026-01-31", 1, "months", "2026-02-28"],
    ["2024-02-29", 1, "years", "2025-02-28"],
    ["2026-12-14", 2, "weeks", "2026-12-28"],
    ["2026-12-31", 1, "days", "2027-01-01"],
  ])("moves %s by %i %s to %s", (day, count, unit, moved) => {
    expect(addUnits(day, count, unit)).toBe(moved);
  });

  it.each<[string, number, Unit, string, string[]]>([
    ["2024-12-14", 2, "years", "2026-12-17", ["2028-12-14", "2030-12-14"]],
    ["2026-01-31", 1, "months", "2026-02-01", ["2026-02-28", "2026-03-31", "2026-04-30"]],
    ["2026-12-06", 1, "weeks", "2026-12-17", ["2026-12-20", "2026-12-27"]],
    ["2026-12-17", 3, "days", "2026-12-17", ["2026-12-17", "2026-12-20"]],
    ["2027-03-01", 1, "months", "2026-12-17", ["2027-03-01"]],
  ])("from %s every %i %s, the next after %s are %j", (start, every, unit, from, next) => {
    expect(datesFrom(start, every, unit, from, next.length)).toEqual(next);
  });

  it.each<[string, string, string | null]>([
    ["2026-07-05", "2026-10-05", "3 months"],
    ["2026-01-31", "2026-02-28", "a month"],
    ["2026-07-05", "2026-10-04", "2 months"],
    ["2026-12-01", "2026-12-15", "2 weeks"],
    ["2026-12-14", "2026-12-15", "a day"],
    ["2025-10-05", "2026-11-05", "a year"],
    ["2026-12-14", "2026-12-14", null],
    ["2026-12-14", "2026-12-10", null],
  ])("due %s and done %s is %j late", (due, day, late) => {
    expect(lateBy(due, day)).toBe(late);
  });

  it("reads back only the rules it writes", () => {
    expect(everyOf(ruleFor(2, "years"))).toEqual({ every: 2, unit: "years" });
    expect(everyOf(ruleFor(1, "weeks"))).toEqual({ every: 1, unit: "weeks" });
    expect(everyOf("FREQ=WEEKLY;BYDAY=SU,WE")).toBeNull();
  });
});

describe("what a repeat says back", () => {
  it.each([
    [
      "on a schedule, still needed",
      {
        series: series("car", { rule: "FREQ=YEARLY;INTERVAL=2", starts_on: "2024-12-14" }),
        occurrences: [occurrence("late", "2026-12-14"), occurrence("next", "2028-12-14")],
      },
      "Every 2 years, from 14/12/24. Next: 14/12/28. If it's missed, it stays until done.",
    ],
    [
      "every Sunday, skipped if missed",
      {
        series: series("plants", { at: "10:00:00", if_missed: "skip" }),
        occurrences: [occurrence("next", "2026-12-20", { due_time: "10:00:00" })],
      },
      "Every Sunday at 10:00. Next: Sun 20/12. A missed one is skipped.",
    ],
    [
      "after it was last done",
      {
        series: series("oil", {
          kind: "after_done",
          rule: null,
          every: 12,
          unit: "months",
          if_missed: null,
        }),
        occurrences: [occurrence("next", "2027-10-05")],
      },
      "12 months after you last did it. Next: about 05/10/27.",
    ],
  ])("%s", (_case, repeat, said) => {
    expect(repeatLine(format, repeat, NOW)).toBe(said);
  });
});
