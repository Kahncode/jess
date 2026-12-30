import { describe, expect, it } from "vitest";

import { Formatter } from "@/lib/format";
import { occurrence, series } from "@/test/fake-times";
import { readRule, writeRule } from "./repeat-rule";
import { addUnits, lateBy, repeatLine, repeatsFact, type Unit } from "./repeats";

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
});

describe("the rule of a schedule", () => {
  it.each<[string, string[], string]>([
    ["FREQ=DAILY", [], "Every day"],
    ["FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR", ["18:00:00"], "Every weekday at 18:00"],
    ["FREQ=DAILY;COUNT=3", ["08:00:00", "20:00:00"], "Every day at 08:00 and 20:00, 3 times"],
    [
      "FREQ=DAILY",
      ["09:00:00", "12:00:00", "15:00:00", "18:00:00"],
      "Every day, every 3 hours from 09:00 to 18:00",
    ],
    [
      "FREQ=DAILY",
      ["09:00:00", "12:00:00", "15:00:00", "19:00:00"],
      "Every day at 09:00, 12:00, 15:00 and 19:00",
    ],
    ["FREQ=WEEKLY;BYDAY=TU,SA,SU", [], "Every Tuesday, Saturday and Sunday"],
    [
      "FREQ=WEEKLY;INTERVAL=2;BYDAY=TU,TH;COUNT=10",
      [],
      "Every 2 weeks on Tuesday and Thursday, 10 times",
    ],
    ["FREQ=MONTHLY;BYMONTHDAY=-1", [], "The last day of each month"],
    ["FREQ=MONTHLY;BYMONTHDAY=1,31,-1", [], "The 1st, 31st and last day of each month"],
    ["FREQ=MONTHLY;INTERVAL=3;BYDAY=-1FR", [], "Every 3 months on the last Friday"],
    ["FREQ=YEARLY;BYMONTH=3,9;BYDAY=1MO", [], "The first Monday of March and September"],
    [
      "FREQ=YEARLY;INTERVAL=2;BYMONTH=6;BYMONTHDAY=15",
      ["09:00:00"],
      "Every 2 years on the 15th of June at 09:00",
    ],
    ["FREQ=MONTHLY;INTERVAL=2;UNTIL=20271231", [], "Every 2 months, from 14/12/24, until 31/12/27"],
  ])("%s is read, said and written back as it was", (text, times, said) => {
    const rule = readRule(text);
    expect(rule && writeRule(rule, "2024-12-14")).toBe(text);
    const repeats = series("one", { rule: text, times, starts_on: "2024-12-14" });
    expect(repeatsFact(format, repeats, NOW)).toBe(said);
  });

  it("falls on the day it starts on where nothing is pressed", () => {
    const day = { by: "dates" as const, dates: [] };
    const written = (unit: Unit) =>
      writeRule({ every: 1, unit, days: [], months: [], day, end: { by: "never" } }, "2024-12-14");
    expect(written("weeks")).toBe("FREQ=WEEKLY");
    expect(written("months")).toBe("FREQ=MONTHLY;BYMONTHDAY=14");
    expect(written("years")).toBe("FREQ=YEARLY;BYMONTH=12;BYMONTHDAY=14");
  });

  it.each([
    "FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1",
    "FREQ=MONTHLY;BYDAY=MO",
    "FREQ=MONTHLY;BYDAY=1MO,3MO",
    "FREQ=MONTHLY;BYMONTHDAY=-2",
    "FREQ=YEARLY;BYDAY=1MO",
    "FREQ=YEARLY;BYMONTH=3,9",
    "FREQ=DAILY;BYDAY=MO",
    "FREQ=WEEKLY;INTERVAL=2;WKST=SU",
  ])("%s says more than the form can", (text) => {
    expect(readRule(text)).toBeNull();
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
        series: series("plants", { times: ["10:00:00"], if_missed: "skip" }),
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
