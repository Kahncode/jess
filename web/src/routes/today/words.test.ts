import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { Formatter } from "@/lib/format";
import { dayView } from "@/test/day";
import { event } from "@/test/week";
import { arrangeDay } from "./arrange";
import { headOf } from "./words";

const format = new Formatter("en-GB", "Europe/Brussels");

beforeEach(() => vi.useFakeTimers({ toFake: ["Date"] }));
afterEach(() => vi.useRealTimers());

const LATE = event("Late show", "2026-12-16T21:00:00Z", "2026-12-17T01:00:00Z");
const LUNCH = event("Lunch", "2026-12-17T11:30:00Z", "2026-12-17T12:30:00Z");
const CALL = event("Call", "2026-12-17T15:00:00Z", "2026-12-17T15:30:00Z");
const DINNER = event("Dinner", "2026-12-17T19:00:00Z", "2026-12-17T23:00:00Z");
const PARTY = event("Party", "2026-12-17T21:00:00Z", "2026-12-18T01:00:00Z");

it.each([
  ["before one", "11:00", [LUNCH], "Lunch is still to come, at 12:30."],
  ["during one, with another later", "12:00", [LUNCH, CALL], "Call is still to come, at 16:00."],
  ["during the last one", "12:00", [LUNCH], "Lunch lasts until 13:30."],
  ["during one from yesterday", "00:30", [LATE], "Late show lasts until 02:00."],
  ["during one that ends at midnight", "20:00", [DINNER], "Dinner lasts until 00:00."],
  ["during two", "22:00", [DINNER, PARTY], "Party lasts until tomorrow 02:00."],
  ["after the last one", "16:00", [LUNCH, CALL], "Your evening is free."],
])("says what is left of a finished day %s", (_, utc, events, line) => {
  const now = new Date(`2026-12-17T${utc}:00Z`);
  vi.setSystemTime(now);
  const head = headOf(format, {
    today: "2026-12-17",
    now,
    waiting: [],
    later: false,
    rows: arrangeDay(dayView({ events }), format),
    spare: null,
    finished: true,
    unread: false,
  });
  expect(head.note).toBe(line);
});
