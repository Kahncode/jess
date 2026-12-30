// A stand-in for what Jess knows of your schedule, for the tests of the windows editor and of Schedule rules: the
// windows, the rules and how you get around, and every write it was sent, by "METHOD /path".

import type { Schemas } from "@/api/client";
import type { Answer } from "@/test/fakes";

type Window = Schemas["WindowView"];
type Rule = Schemas["RuleView"];

/** The same hours on each of these days, 0 being Monday. */
export function window(
  id: string,
  name: string,
  days: number[],
  starts: string,
  ends: string,
): Window {
  const weekly = days.map((day) => ({ day, starts: `${starts}:00`, ends: `${ends}:00` }));
  const hours = { weekly, dates: [] };
  return { id, name, zone_mode: "follows_me", time_zone: null, hours, work: false };
}

export function rule(
  id: string,
  parameters: Rule["parameters"],
  applies_to: Rule["applies_to"] = {},
): Rule {
  return { id, parameters, strength: "when_possible", applies_to, is_on: true };
}

export interface FakeSchedule {
  windows: Window[];
  rules: Rule[];
  travel: Schemas["TravelRules"];
  writes: [string, unknown][];
  /** The refusal of the next write, if any. */
  refusal: string | null;
}

export function fakeSchedule(held: Partial<FakeSchedule> = {}): FakeSchedule {
  return {
    windows: [
      window("work", "Work", [0, 1, 2, 3, 4], "09:00", "18:00"),
      window("deep", "Deep work", [0, 2], "09:00", "11:30"),
    ],
    rules: [
      rule("day", { kind: "limit_day", minutes: 360 }),
      rule("pause", { kind: "longest_without_break", minutes: 120, break_minutes: 10 }),
      rule("break", { kind: "break_per_hour", break_minutes: 5 }),
    ],
    travel: {
      city_mode: "bike",
      city_radius_km: 10,
      city_mode_up_to_km: 8,
      away_mode: "transit",
      walking_up_to_km: 2,
      taxi_pickup_minutes: 10,
      bike_parking_minutes: 5,
    },
    writes: [],
    refusal: null,
    ...held,
  };
}

export function scheduleAnswers(jess: FakeSchedule): Record<string, Answer> {
  const write =
    (apply: (id: string, body: unknown) => unknown): Answer =>
    (url, sent) => {
      jess.writes.push([`${sent.method} ${url.pathname}`, sent.body]);
      const error = jess.refusal;
      jess.refusal = null;
      if (error) return Response.json({ error }, { status: 409 });
      const value = apply(url.pathname.split("/")[3] ?? "", sent.body);
      return Response.json({ change_set_id: "c1", summary: "Changed it", value });
    };
  const replace = <T extends { id: string }>(all: T[], id: string, changes: object) =>
    all.map((each) => (each.id === id ? { ...each, ...changes } : each));
  return {
    "GET /api/windows": () => Response.json(jess.windows),
    "POST /api/windows": write((_, body) => {
      const made = { id: "new", time_zone: null, ...(body as Schemas["NewWindow"]) };
      jess.windows = [...jess.windows, made];
      return made;
    }),
    "PUT /api/windows/*": write((id, body) => {
      jess.windows = replace(jess.windows, id, body as object);
      return jess.windows.find((each) => each.id === id);
    }),
    "DELETE /api/windows/*": write((id) => {
      jess.windows = jess.windows.filter((each) => each.id !== id);
      return null;
    }),
    "GET /api/rules": () => Response.json(jess.rules),
    "POST /api/rules": write((_, body) => {
      const made = { id: "new", is_on: true, ...(body as Schemas["NewRule"]) };
      jess.rules = [...jess.rules, made];
      return made;
    }),
    "PATCH /api/rules/*": write((id, body) => {
      jess.rules = replace(jess.rules, id, body as object);
      return jess.rules.find((each) => each.id === id);
    }),
    "DELETE /api/rules/*": write((id) => {
      jess.rules = jess.rules.filter((each) => each.id !== id);
      return null;
    }),
    "GET /api/travel-rules": () => Response.json(jess.travel),
    "PATCH /api/travel-rules": write((_, body) => {
      jess.travel = { ...jess.travel, ...(body as object) };
      return jess.travel;
    }),
  };
}
