import { expect, it } from "vitest";

import { Formatter } from "@/lib/format";
import { minutesAhead } from "@/lib/time-zones";
import { OVERLAP, openTimesOf, UNFINISHED, weeklyOf, yourTimes } from "./opening";

const format = new Formatter("en-GB");
const open = (days: number[], from: string, to: string) => ({ days, times: { from, to } });

it.each([
  ["Asia/Tokyo", "09:00", "16:00", "01:00 to 08:00 your time"],
  ["America/New_York", "09:00", "17:00", "15:00 to 23:00 your time"],
  // Over your midnight, and wholly on another of your days
  ["America/New_York", "09:00", "20:00", "15:00 to 02:00 your time"],
  ["America/New_York", "19:00", "00:00", "01:00 to 06:00 your time, from the next day"],
  ["Asia/Tokyo", "06:00", "12:00", "22:00 to 04:00 your time, from the day before"],
])("gives the hours of %s, %s to %s, in Paris", (zone, from, to, expected) => {
  const winter = new Date("2027-01-11T12:00:00Z");
  const ahead = minutesAhead("Europe/Paris", zone, winter);
  expect(yourTimes(format, open([0], from, to), ahead)).toBe(expected);
});

it("keeps a week as it is, the days with the same times together", () => {
  const weekly = [
    { day: 0, starts: "09:00", ends: "12:00" },
    { day: 0, starts: "14:00", ends: "00:00" },
    { day: 1, starts: "09:00", ends: "12:00" },
  ];
  const times = openTimesOf({ weekly, dates: [] });
  expect(times).toEqual([open([0, 1], "09:00", "12:00"), open([0], "14:00", "00:00")]);
  expect(weeklyOf(times)).toEqual(weekly);
});

it.each([
  [UNFINISHED, [open([], "09:00", "12:00")]],
  [UNFINISHED, [open([0], "12:00", "09:00")]],
  [OVERLAP, [open([0, 1], "09:00", "12:00"), open([1], "11:00", "13:00")]],
])("refuses hours: %s", (why, given) => {
  expect(weeklyOf(given)).toBe(why);
});
