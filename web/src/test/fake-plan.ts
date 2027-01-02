// The plan as the API gives it, for the Week's tests: a view and a run, each with what the test says of it.

import type { Schemas } from "@/api/client";

export function planResult(more: Partial<Schemas["PlanResult"]> = {}): Schemas["PlanResult"] {
  return {
    period: { starts_at: "2026-12-14T00:00:00Z", ends_at: "2026-12-21T00:00:00Z" },
    moved: [],
    added: [],
    removed: [],
    changed_in_google: [],
    did_not_fit: [],
    relaxed: [],
    over_limit: [],
    collisions: [],
    due_at_risk: [],
    ...more,
  };
}

export function planRun(more: Partial<Schemas["PlanRunView"]> = {}): Schemas["PlanRunView"] {
  return {
    id: "run-1",
    kind: "replan",
    status: "planned",
    item_id: null,
    rule_id: null,
    place_at: null,
    keeps: null,
    change_set_id: "plan-1",
    result: planResult(),
    refusal: null,
    undone: false,
    week: null,
    keep_day: null,
    created_at: "2026-12-16T09:00:00Z",
    finished_at: "2026-12-16T09:00:05Z",
    ...more,
  };
}

/** One under way: it has ended with nothing yet. */
export const runningRun = (more: Partial<Schemas["PlanRunView"]> = {}) =>
  planRun({ status: "running", result: null, change_set_id: null, finished_at: null, ...more });

export function planView(more: Partial<Schemas["PlanView"]> = {}): Schemas["PlanView"] {
  return {
    running: null,
    last: null,
    did_not_fit: [],
    over_limit: [],
    displaced: [],
    to_plan: 0,
    titles: {},
    ...more,
  };
}

export function leftOut(
  id: string,
  more: Partial<Schemas["DidNotFit"]> = {},
): Schemas["DidNotFit"] {
  return {
    item_id: id,
    title: id,
    due: null,
    minutes: 60,
    why: "full",
    waits_for: [],
    rules: [],
    ways_out: ["next_week", "drop"],
    ...more,
  };
}
