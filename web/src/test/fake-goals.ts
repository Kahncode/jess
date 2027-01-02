// Goals as the API gives them, for the tests of their screens: each with what the test says of it.

import type { Schemas } from "@/api/client";

export const ASKED: Schemas["MeasureView"] = {
  name: "Longest run",
  unit: "km",
  start: null,
  method: "asked",
  asked_every: "weekly",
  page: null,
  tool_id: null,
  arguments: null,
  every_min: null,
  cannot_read: null,
  untrusted: false,
};

/** One measured by asking, with no reading yet. */
export function goal(id: string, more: Partial<Schemas["GoalDetail"]> = {}): Schemas["GoalDetail"] {
  return {
    id,
    title: id,
    status: "not_started",
    starts_on: "2026-11-17",
    ends_on: "2027-02-15",
    measure: ASKED,
    start: null,
    target: 10,
    value: null,
    should_be: null,
    read_at: null,
    going: "unknown",
    nothing_serves: false,
    key_results: [],
    readings: [],
    ...more,
  };
}
