import { describe, expect, it } from "vitest";

import { arrange, moved, type Range, resized, roomFor, shownHours, withRange } from "@/lib/hours";

const h = (from: number, to: number): Range => ({ from: from * 60, to: to * 60 });
const DAY = h(8, 22);

describe("moving and resizing", () => {
  it.each([
    ["to the nearest half hour", h(9, 11), 40, h(9.5, 11.5)],
    ["onto the half hour when it started off it", h(9.25, 11.25), 30, h(10, 12)],
    ["no earlier than the hours shown", h(9, 11), -600, h(8, 10)],
    ["no later than the hours shown", h(18, 21), 600, h(19, 22)],
    ["not at all when it stays put, off the half hour too", h(9.25, 11.25), 0, h(9.25, 11.25)],
  ])("moves %s", (_, range, by, expected) => {
    expect(moved(range, by, DAY)).toEqual(expected);
  });

  it.each([
    ["to the nearest half hour", h(9, 11), 40, h(9, 11.5)],
    ["no shorter than an hour", h(9, 11), -600, h(9, 10)],
    ["never longer when it was shorter than an hour", h(9, 9.5), -30, h(9, 9.5)],
    ["no later than the hours shown", h(18, 21), 600, h(18, 22)],
  ])("resizes %s", (_, range, by, expected) => {
    expect(resized(range, by, DAY)).toEqual(expected);
  });

  it("never meets another range of its window", () => {
    const room = roomFor(h(12, 14), [h(9, 11), h(16, 18)], DAY);
    expect(room).toEqual(h(11, 16));
    expect(moved(h(12, 14), 600, room)).toEqual(h(14, 16));
    expect(resized(h(12, 14), 600, room)).toEqual(h(12, 16));
  });
});

it("puts a range on a day in place of those it meets", () => {
  expect(withRange([h(8, 10), h(11, 13), h(18, 20)], h(9, 12))).toEqual([h(9, 12), h(18, 20)]);
});

describe("ranges at the same time", () => {
  const places = (ranges: Range[]) => arrange(ranges).map(({ place }) => place);
  const one = { lane: 0, lanes: 1 };

  it("draws a short one over a long one, whose name goes to its foot", () => {
    expect(places([h(9, 18), h(9, 11.5), h(18.5, 21.5)])).toEqual([
      { ...one, depth: 0, low: true },
      { ...one, depth: 1, low: false },
      { ...one, depth: 0, low: false },
    ]);
  });

  it("keeps to two lanes when a third fits over one of them", () => {
    expect(places([h(9, 18), h(9, 18), h(9, 11.5)])).toEqual([
      { depth: 0, low: true, lane: 0, lanes: 2 },
      { depth: 0, low: false, lane: 1, lanes: 2 },
      { depth: 1, low: false, lane: 0, lanes: 2 },
    ]);
  });

  it("puts them side by side when one over the other would hide a name", () => {
    expect(places([h(9, 18), h(9, 18), h(18, 20)])).toEqual([
      { depth: 0, low: false, lane: 0, lanes: 2 },
      { depth: 0, low: false, lane: 1, lanes: 2 },
      { ...one, depth: 0, low: false },
    ]);
  });
});

it("shows more hours when a range is outside the usual ones", () => {
  expect(shownHours([h(9, 18)])).toEqual(h(8, 22));
  expect(shownHours([h(5, 7), h(20, 24)])).toEqual(h(4, 24));
});
