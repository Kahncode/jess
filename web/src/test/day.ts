// A day as the API gives it, for Today's tests.

import type { Schemas } from "@/api/client";

type DayView = Schemas["DayView"];

export function dayView(more: Partial<DayView> = {}): DayView {
  return {
    day: "2026-12-17",
    events: [],
    calendars: [],
    trips: [],
    tasks: [],
    free: null,
    off: [],
    ...more,
  };
}

/** `starts` and `ends`: left out, it is on the day alone. */
export function dayTask(
  id: string,
  starts: string | null = null,
  ends: string | null = null,
  more: Partial<Schemas["DayTask"]> = {},
): Schemas["DayTask"] {
  return {
    id,
    item_id: `item-${id}`,
    title: id,
    preset: "task",
    project: null,
    starts_at: starts,
    ends_at: ends,
    done: false,
    finished_by: null,
    occurrence: null,
    ...more,
  };
}

export function trip(
  id: string,
  starts: string,
  ends: string,
  more: Partial<Schemas["TripView"]> = {},
): Schemas["TripView"] {
  return {
    id,
    way: "there",
    event_id: null,
    block_id: null,
    at: ends,
    origin: null,
    destination: null,
    origin_place_id: null,
    destination_place_id: null,
    mode: "bike",
    reason: null,
    instead_of: null,
    asked_mode: null,
    starts_at: starts,
    ends_at: ends,
    why: null,
    in_time: true,
    yours: false,
    ...more,
  };
}
