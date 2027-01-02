// What the brief and the wrap showed, as the API gives it, for Today's tests. All invented.

import type { Schemas } from "@/api/client";
import { review } from "@/test/fake-routines";
import type { Answer } from "@/test/fakes";

type Part = Schemas["ShownPart"];
type Run = Schemas["RoutineRunView"];
type Row = Schemas["PartRow"];

export const row = (text: string, more: Partial<Row> = {}): Row => ({
  text,
  untrusted: false,
  days: [],
  ...more,
});

export const part = (kind: string | null, name: string, more: Partial<Part> = {}): Part => ({
  id: name,
  name,
  kind,
  script: null,
  skill: null,
  state: "shown",
  rows: [],
  text: null,
  problem: null,
  chat_id: null,
  decision_id: null,
  page: null,
  ...more,
});

export const routineRun = (id: string, at: Date, parts: Part[], more: Partial<Run> = {}): Run => ({
  run_id: id,
  routine_id: id,
  name: id,
  ran_at: at.toISOString(),
  lines: null,
  parts,
  ...more,
});

/** Your brief and your wrap, each with its last run. */
export function lastRuns(runs: { brief?: Run; wrap?: Run }): Record<string, Answer> {
  const had = (["brief", "wrap"] as const).filter((shipped) => runs[shipped]);
  return {
    "GET /api/routines": () =>
      Response.json(had.map((shipped) => review({ id: shipped, shipped, parts: [] }))),
    "GET /api/routines/*/runs": (url) => {
      const run = runs[url.pathname.split("/")[3] as "brief" | "wrap"];
      return Response.json(run ? [run] : []);
    },
  };
}
