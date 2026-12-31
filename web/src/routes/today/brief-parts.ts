// Which parts the brief shows over Today, and side by side in which column (daily-1-today.js, "Morning brief").

import type { RoutineRun, ShownPart } from "@/routes/routines/runs";
import { isThere } from "./routine-rows";

const COLUMNS = 3;
// What the page under it shows
const [DAY, DECIDE] = ["brief.day", "brief.decide"];
const COLUMN_OF: Record<string, number> = {
  "brief.matters": 0,
  "brief.answers": 1,
  "brief.waiting": 1,
  "brief.since": 2,
  "brief.coming": 2,
};

/** The parts it shows. Without its first lines, your day is said in rows. */
export function partsOf({ lines, parts }: RoutineRun): ShownPart[] {
  return parts.filter(
    (part) => isThere(part) && part.kind !== DECIDE && (part.kind !== DAY || !lines?.length),
  );
}

/** Side by side: each in its column, yours in the shortest. A column with nothing isn't there. */
export function columnsOf(parts: readonly ShownPart[]): ShownPart[][] {
  const columns = Array.from({ length: COLUMNS }, (): ShownPart[] => []);
  const height = (column: ShownPart[]) =>
    column.reduce((sum, { rows }) => sum + 1 + Math.max(rows.length, 1), 0);
  const [placed, others] = [true, false].map((known) =>
    parts.filter(({ kind }) => (kind ?? "") in COLUMN_OF === known),
  );
  for (const part of placed ?? []) columns[COLUMN_OF[part.kind ?? ""] ?? 0]?.push(part);
  for (const part of others ?? [])
    columns.reduce((least, each) => (height(each) < height(least) ? each : least)).push(part);
  return columns.filter((column) => column.length);
}
