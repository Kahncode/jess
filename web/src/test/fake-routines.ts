// A Jess that holds routines: it changes them as the API does, and keeps every write it was sent.

import type { Schemas } from "@/api/client";
import type { Answer } from "@/test/fakes";

type MadeRoutine = Schemas["RoutineListed"];
type Part = Schemas["RoutinePartView"];
type Automation = Schemas["AutomationView"];

export const builtIn = (id: string, name: string, more: Partial<Part> = {}): Part => ({
  id,
  name,
  is_on: true,
  page_gone: false,
  part_gone: false,
  part: { type: "built_in", kind: `tests.${id}`, settings: {} },
  ...more,
});

export const own = (id: string, name: string, words: string): Part => ({
  id,
  name,
  is_on: true,
  page_gone: false,
  part_gone: false,
  part: { type: "own", name, words, kept_on: null },
});

/** The weekly review: it follows your hours, on Fridays at 16:00. */
export const review = (more: Partial<MadeRoutine> = {}): MadeRoutine => ({
  id: "review",
  runs_as: "routines.review",
  is_on: true,
  shipped: "weekly_review",
  name: "Weekly review",
  schedule: { kind: "follows_hours", follows: "work_week_end" },
  answered: true,
  asked: false,
  length_min: 30,
  waits_for_goal: false,
  usual_at: new Date(2026, 11, 18, 16).toISOString(),
  parts: [
    builtIn("last", "Last week"),
    own("mood", "Emotional check-in", "Ask me how the week felt.\nOne question at a time."),
    builtIn("plan", "Plan my week"),
  ],
  ...more,
});

export const automationOf = (routine: MadeRoutine, more: Partial<Automation> = {}): Automation => ({
  kind: "routine",
  group: routine.is_on ? "later" : "not_on_yet",
  name: routine.name,
  routine: routine.runs_as,
  condition_id: null,
  reminder_id: null,
  follow_id: null,
  item_id: null,
  space_id: null,
  next_at: routine.is_on ? (routine.usual_at ?? null) : null,
  last_result: null,
  paused: null,
  cost: 0,
  runs: [],
  uses: [],
  repairs: [],
  ...more,
});

export interface FakeRoutines {
  routines: MadeRoutine[];
  /** What the next try gives. */
  tried: Omit<Schemas["TriedPart"], "run_id">;
  /** What the next saves are refused for. */
  refusals: string[];
  writes: [string, unknown][];
}

function viewOf(spec: Schemas["RoutineSpec"], was: MadeRoutine | undefined): MadeRoutine {
  const parts = spec.parts.map(({ id, is_on, part }, i): Part => {
    const before = was?.parts.find((each) => each.id === id);
    const name = part.type === "own" ? part.name : (before?.name ?? part.type);
    return { id: id ?? `new-${String(i)}`, name, is_on, page_gone: false, part_gone: false, part };
  });
  const added = {
    id: "added",
    runs_as: "routines.radded",
    is_on: false,
    shipped: null,
    usual_at: null,
    asked: false,
    waits_for_goal: false,
  };
  const before = was ?? added;
  return { ...before, ...spec, length_min: spec.length_min ?? was?.length_min ?? null, parts };
}

export function routineAnswers(fake: FakeRoutines): Record<string, Answer> {
  const write =
    (how: (url: URL, body: unknown) => unknown): Answer =>
    (url, { method, body }) => {
      fake.writes.push([`${method} ${url.pathname}`, body]);
      const error = fake.refusals.shift();
      if (error) return Response.json({ error, detail: "" }, { status: 422 });
      const value = how(url, body);
      return Response.json({ change_set_id: "c1", summary: "Changed it", value });
    };
  const idOf = (url: URL) => decodeURIComponent(url.pathname.split("/").at(-1) ?? "");
  return {
    "GET /api/routines": () => Response.json(fake.routines),
    "GET /api/routines/parts": () =>
      Response.json([
        { kind: "tests.last", label: "Last week", about: "Your objectives", settings: {} },
      ]),
    "POST /api/routines": write((_, body) => {
      const made = viewOf(body as Schemas["RoutineSpec"], undefined);
      fake.routines = [...fake.routines, made];
      return made;
    }),
    "PUT /api/routines/*": write((url, body) => {
      const was = fake.routines.find(({ id }) => id === idOf(url));
      const now = viewOf(body as Schemas["RoutineSpec"], was);
      fake.routines = fake.routines.map((each) => (each === was ? now : each));
      return now;
    }),
    "POST /api/routines/parts/try": (_, { body }) => {
      fake.writes.push(["try", body]);
      return Response.json({ run_id: "t1", state: "working", text: null, problem: null });
    },
    "GET /api/routines/parts/tries/t1": () => Response.json({ run_id: "t1", ...fake.tried }),
  };
}
