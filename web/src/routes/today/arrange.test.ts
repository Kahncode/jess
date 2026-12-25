import { expect, it } from "vitest";

import { Formatter } from "@/lib/format";
import { dayTask, dayView, trip } from "@/test/day";
import { calendar, event } from "@/test/week";
import { arrangeDay, firstOf, spareOf } from "./arrange";

const format = new Formatter("en-GB", "Europe/Brussels");
const said = (view: ReturnType<typeof dayView>) =>
  arrangeDay(view, format).map((row) => {
    if (row.kind === "trip") return [row.time, row.text];
    return [row.time, row.kind === "task" ? row.task.title : row.name, row.note, row.length];
  });

it("puts whole days first, then what has a time in order, and what has none last", () => {
  const lunch = event("Lunch", "2026-12-17T11:30:00Z", "2026-12-17T12:30:00Z", { place: "Café" });
  const view = dayView({
    calendars: [calendar("Work")],
    events: [
      lunch,
      event("Holiday", "2026-12-17", "2026-12-18"),
      // Whole days of the next day, and an invitation declined: neither is on the day
      event("Fair", "2026-12-18", "2026-12-19"),
      event("Demo", "2026-12-17T09:00:00Z", "2026-12-17T10:00:00Z", { reply: "declined" }),
    ],
    trips: [
      trip("there", "2026-12-17T11:10:00Z", "2026-12-17T11:25:00Z", { event_id: "Lunch" }),
      trip("back", "2026-12-17T12:30:00Z", "2026-12-17T12:45:00Z", { way: "back" }),
      { ...trip("unknown", "", ""), starts_at: null, ends_at: null, why: "no_route" },
    ],
    tasks: [
      dayTask("Outline", "2026-12-17T08:00:00Z", "2026-12-17T09:30:00Z", { project: "Northwind" }),
      dayTask("Call the bank"),
    ],
  });
  expect(said(view)).toEqual([
    ["All day", "Holiday", "Work", undefined],
    ["09:00", "Outline", "Northwind", "1 h 30"],
    ["12:10", "Bike to Lunch, 15 min"],
    ["12:30", "Lunch", "Café", "1 h"],
    ["13:30", "Bike back, 15 min"],
    ["Later", "Call the bank", "Not planned yet", undefined],
  ]);
});

it.each([
  ["any day", "2026-12-17", "2026-12-16T21:00:00Z", "2026-12-17T01:00:00Z", "02:00", "4 h"],
  [
    "the clocks go forward",
    "2027-03-28",
    "2027-03-27T21:00:00Z",
    "2027-03-28T01:00:00Z",
    "03:00",
    "4 h",
  ],
  [
    "the clocks go back",
    "2027-10-31",
    "2027-10-30T20:00:00Z",
    "2027-10-31T01:00:00Z",
    "02:00",
    "5 h",
  ],
])(
  "says when an appointment over midnight began and ends, as long as it lasts, when %s",
  (_, day, starts, ends, until, length) => {
    const party = { events: [event("Party", starts, ends)] };
    const before = format.dayKey(starts);
    const [evening] = said(dayView({ day: before, ...party }));
    const [morning] = said(dayView({ day, ...party }));

    expect(evening).toEqual([
      "22:00",
      "Party",
      expect.stringMatching(`^Until .* ${until}$`),
      length,
    ]);
    expect(morning).toEqual(["22:00", "Party", expect.stringMatching(/^Since .* 22:00$/), length]);
    // One that ends at midnight isn't on the next day
    const midnight = `${format.dayKey(starts)}T${starts.slice(11, 13) === "20" ? "22" : "23"}:00:00Z`;
    expect(said(dayView({ day, events: [event("Party", starts, midnight)] }))).toEqual([]);
  },
);

it("counts what is left free from now, and nothing when that isn't known", () => {
  const free = [
    { starts_at: "2026-12-17T08:00:00Z", ends_at: "2026-12-17T09:00:00Z" },
    { starts_at: "2026-12-17T12:00:00Z", ends_at: "2026-12-17T12:30:00Z" },
  ];
  const now = new Date("2026-12-17T08:10:00Z");
  expect(spareOf(dayView({ free }), now)).toBe(80);
  expect(spareOf(dayView(), now)).toBeNull();
});

it("says what comes first tomorrow, not what began today and runs past midnight", () => {
  const party = event("Party", "2026-12-17T21:00:00Z", "2026-12-18T01:00:00Z");
  const slides = dayTask("Slides", "2026-12-18T08:00:00Z", "2026-12-18T10:30:00Z");
  const tomorrow = { day: "2026-12-18", events: [party] };

  expect(firstOf(dayView({ ...tomorrow, tasks: [slides] }), format)).toBe(
    "First thing tomorrow: Slides, at 09:00.",
  );
  expect(firstOf(dayView(tomorrow), format)).toBeUndefined();
});
