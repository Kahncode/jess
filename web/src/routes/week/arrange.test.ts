import { describe, expect, it } from "vitest";

import { Formatter } from "@/lib/format";
import { yourFormat } from "@/routes/trips/zones";
import { LISBON } from "@/test/trips";
import { block, event } from "@/test/week";
import { arrange, clashesOf, entriesOf } from "./arrange";
import { type Block, type CalendarEvent, weekOf } from "./data";

const format = new Formatter("en-GB", "Europe/Paris");
const WEEK = weekOf("2026-12-16", 1);

function arranged(events: CalendarEvent[], days = WEEK, blocks: Block[] = []) {
  return arrange(entriesOf({ events, blocks, calendars: [] }), days, format);
}

/** Each day's entries as [name, from, to, lane, lanes]. */
const columns = (events: CalendarEvent[], days = WEEK) =>
  arranged(events, days).columns.map((column) =>
    column.map(({ entry, from, to, lane, lanes }) => [entry.id, from, to, lane, lanes]),
  );

describe("the week around a day", () => {
  it.each([
    [1, "2026-12-14"],
    [7, "2026-12-13"],
    [6, "2026-12-12"],
  ])("starts on the locale's first day, %i", (firstDay, first) => {
    const days = weekOf("2026-12-16", firstDay);
    expect([days[0], days.length]).toEqual([first, 7]);
  });
});

describe("events at their times", () => {
  it("go side by side only with those at the same time, by the clock where you are", () => {
    const [monday] = columns([
      event("a", "2026-12-14T08:00:00Z", "2026-12-14T10:00:00Z"),
      event("b", "2026-12-14T08:30:00Z", "2026-12-14T09:00:00Z"),
      // Free again where b was
      event("c", "2026-12-14T09:00:00Z", "2026-12-14T09:30:00Z"),
      event("next", "2026-12-14T10:00:00Z", "2026-12-14T11:00:00Z"),
      // Too short to be drawn one under the other
      event("short", "2026-12-14T13:00:00Z", "2026-12-14T13:05:00Z"),
      event("shorter", "2026-12-14T13:05:00Z", "2026-12-14T13:05:00Z"),
    ]);
    expect(monday?.map(([id, , , lane, lanes]) => [id, lane, lanes])).toEqual([
      ["a", 0, 2],
      ["b", 1, 2],
      ["c", 1, 2],
      ["next", 0, 1],
      ["short", 0, 2],
      ["shorter", 1, 2],
    ]);
    expect(monday?.[1]?.slice(1, 3)).toEqual([9.5, 10]);
  });

  it("are cut at midnight, and are not on the day they only end at", () => {
    const days = columns([
      event("night", "2026-12-14T22:00:00Z", "2026-12-15T01:00:00Z"),
      event("evening", "2026-12-15T21:00:00Z", "2026-12-15T23:00:00Z"),
    ]);
    expect(days.slice(0, 3)).toEqual([
      [["night", 23, 24, 0, 1]],
      [
        ["night", 0, 2, 0, 1],
        ["evening", 22, 24, 0, 1],
      ],
      [],
    ]);
  });

  it.each([
    // 28/03/27, 02:00 becomes 03:00: an hour from 01:30 ends at 03:30
    ["forward", "2027-03-28", "2027-03-28T00:30:00Z", "2027-03-28T01:30:00Z", 1.5, 3.5],
    // 31/10/27, 03:00 becomes 02:00: half an hour from 02:45 ends at 02:15, and is drawn as half an hour
    ["back", "2027-10-31", "2027-10-31T00:45:00Z", "2027-10-31T01:15:00Z", 2.75, 3.25],
    ["back, after it", "2027-10-31", "2027-10-31T08:00:00Z", "2027-10-31T09:00:00Z", 9, 10],
  ])("follow the clock when it goes %s", (_, day, starts, ends, from, to) => {
    expect(columns([event("x", starts, ends)], [day])).toEqual([[["x", from, to, 0, 1]]]);
  });

  it("widen the hours drawn when they are outside them", () => {
    const hours = (starts: string, ends: string) => {
      const { start, end } = arranged([event("x", starts, ends)]);
      return [start, end];
    };
    expect(hours("2026-12-14T09:00:00Z", "2026-12-14T10:00:00Z")).toEqual([8, 20]);
    expect(hours("2026-12-14T05:30:00Z", "2026-12-14T07:00:00Z")).toEqual([6, 20]);
    expect(hours("2026-12-14T22:55:00Z", "2026-12-14T23:00:00Z")).toEqual([8, 24]);
  });
});

describe("what is across the top", () => {
  it("is what takes whole days, or a day and more, on the days shown", () => {
    const events = [
      event("one day", "2026-12-16", "2026-12-17"),
      event("from last week", "2026-12-10", "2026-12-16"),
      event("into the next", "2026-12-19", "2026-12-28"),
      event("over", "2026-12-10", "2026-12-14"),
      event("two days", "2026-12-17T09:00:00Z", "2026-12-18T17:00:00Z"),
    ];
    const { across, columns: none } = arranged(events);
    expect(across.map(({ entry, first, days, row }) => [entry.id, first, days, row])).toEqual([
      ["from last week", 0, 2, 0],
      ["one day", 2, 1, 0],
      ["two days", 3, 2, 0],
      ["into the next", 5, 2, 0],
    ]);
    expect(none.flat()).toEqual([]);
  });

  it("takes a row more where its days are taken, and a block planned on a day alone", () => {
    const { across } = arranged(
      [event("trip", "2026-12-14", "2026-12-19"), event("feast", "2026-12-16", "2026-12-17")],
      WEEK,
      [block("task", "", "", { starts_at: null, ends_at: null, on_date: "2026-12-19" })],
    );
    expect(across.map(({ entry, first, row }) => [entry.id, first, row])).toEqual([
      ["trip", 0, 0],
      ["feast", 2, 1],
      ["task", 5, 0],
    ]);
  });
});

it("a block clashes with what keeps you busy at its time, unless it is done or over", () => {
  const nine = ["2026-12-16T08:00:00Z", "2026-12-16T09:00:00Z"] as const;
  const clashes = (events: CalendarEvent[], one: Block, now = "2026-12-16T07:00:00Z") =>
    clashesOf(entriesOf({ events, blocks: [one], calendars: [] }), new Date(now)).map((clash) =>
      clash.events.map((each) => each.id),
    );
  const task = block("task", ...nine);
  expect(
    clashes(
      [
        event("call", "2026-12-16T08:30:00Z", "2026-12-16T10:00:00Z"),
        event("day off", "2026-12-16", "2026-12-17"),
        event("free", ...nine, { busy: false }),
        event("declined", ...nine, { reply: "declined" }),
        event("after", "2026-12-16T09:00:00Z", "2026-12-16T10:00:00Z"),
      ],
      task,
    ),
  ).toEqual([["call", "day off"]]);
  expect(clashes([event("call", ...nine)], { ...task, done: true })).toEqual([]);
  expect(clashes([event("call", ...nine)], task, "2026-12-16T09:00:00Z")).toEqual([]);
});

describe("a day on which the time zone changes", () => {
  /** From home to a trip and back, as the Week has it. */
  const going = (home: string, zone: string, from: string, to: string) =>
    yourFormat(new Formatter("en-GB"), {
      home_zone: home,
      zones: [
        { starts_at: from, time_zone: zone },
        { starts_at: to, time_zone: home },
      ],
      trips: [{ ...LISBON, starts_at: from, ends_at: to }],
    });

  const days = (events: CalendarEvent[], there: Formatter) =>
    arrange(entriesOf({ events, blocks: [], calendars: [] }), WEEK, there).columns.map((column) =>
      column.map(({ entry, from, to, lane, lanes }) => [entry.id, from, to, lane, lanes]),
    );

  it("has each event by the clock where you are, a flight from the one you leave to the one you reach", () => {
    const there = going(
      "Europe/Paris",
      "Europe/Lisbon",
      "2026-12-14T08:00:00Z",
      "2026-12-16T17:45:00Z",
    );
    const week = days(
      [
        event("breakfast", "2026-12-14T06:30:00Z", "2026-12-14T07:00:00Z"),
        event("out", "2026-12-14T08:00:00Z", "2026-12-14T10:45:00Z"),
        event("call", "2026-12-15T09:00:00Z", "2026-12-15T10:00:00Z"),
        event("back", "2026-12-16T15:00:00Z", "2026-12-16T17:45:00Z"),
        event("dinner", "2026-12-16T19:00:00Z", "2026-12-16T20:00:00Z"),
        // Half past midnight at home, where it is still Wednesday in Lisbon
        event("night", "2026-12-16T23:30:00Z", "2026-12-16T23:45:00Z"),
      ],
      there,
    );
    expect(week.slice(0, 4)).toEqual([
      [
        ["breakfast", 7.5, 8, 0, 1],
        ["out", 9, 10.75, 0, 1],
      ],
      [["call", 9, 10, 0, 1]],
      [
        ["back", 15, 18.75, 0, 1],
        ["dinner", 20, 21, 0, 1],
      ],
      [["night", 0.5, 0.75, 0, 1]],
    ]);
  });

  it("puts hours that come again beside the first ones, in order", () => {
    // Tokyo on Monday evening, Los Angeles on Monday morning
    const there = going(
      "Asia/Tokyo",
      "America/Los_Angeles",
      "2026-12-14T08:00:00Z",
      "2026-12-20T00:00:00Z",
    );
    const [monday] = days(
      [
        event("lunch", "2026-12-14T03:00:00Z", "2026-12-14T04:00:00Z"),
        event("out", "2026-12-14T08:00:00Z", "2026-12-14T18:00:00Z"),
        event("meeting", "2026-12-14T20:00:00Z", "2026-12-14T21:00:00Z"),
      ],
      there,
    );
    expect(monday).toEqual([
      ["lunch", 12, 13, 0, 2],
      ["out", 17, 24, 0, 2],
      ["meeting", 12, 13, 1, 2],
    ]);
  });
});
